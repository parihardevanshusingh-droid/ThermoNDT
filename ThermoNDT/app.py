"""
ThermoNDT: AI-Powered Infrared Thermography Inspection & Defect Characterization Platform
Complete Interactive Application:
  - Multi-Format Ingestion (.MAT, .SEQ, TIFF Stack, Video, CSV/Image)
  - FLIR-Style IR Viewer (Auto-AGC Level/Span, Ironbow Palette, °C/K, Rotate/Flip)
  - Preprocessing Comparison (Denoising, Background Correction, Enhancement)
  - Thermography Signal Processing (TSR, PPT, PCT, PLSR, HOS)
  - Automated Defect Localization, Segmentation, Geometric Sizing (mm) & Depth Estimation (TSR/PPT/PINN)
  - Downloadable PDF, Excel, and CSV Inspection Reports
"""

import os
import sys
import io
import time
import tempfile
import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from PIL import Image

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from ingestion.mat_reader import MatReader, ThermalSequence, MatDimensionAnalyzer
from ingestion.image_reader import ImageSequenceReader
from ingestion.video_reader import VideoSequenceReader
from ingestion.seq_reader import SeqReader
from ingestion.metadata_extractor import InspectionMetadata, STANDARD_MATERIALS
from data.generate_demo_data import generate_synthetic_pulsed_thermography_dataset

from preprocessing.denoising import ThermalDenoiser
from preprocessing.normalisation import ThermalNormalizer
from preprocessing.background_correction import BackgroundCorrector
from preprocessing.enhancement import ContrastEnhancer

from thermography.tsr import TSRProcessor
from thermography.ppt import PPTProcessor
from thermography.pct import PCTProcessor
from thermography.plsr import PLSRProcessor
from thermography.thermal_features import ThermalFeatureExtractor
from thermography.pixel_analysis import PixelThermalAnalyzer

from computer_vision.segmentation import DefectSegmenter
from computer_vision.contour_detection import ContourDetector
from computer_vision.defect_localisation import DefectLocalizer
from computer_vision.measurement import DefectGeometryMeasurer
from computer_vision.defect_pipeline import PixelLevelDefectDetector, DetectionPipelineConfig

from machine_learning.anomaly_detection import UnsupervisedAnomalyDetector
from machine_learning.classification import DefectClassifier
from machine_learning.feature_extraction import DefectFeatureBuilder
from deep_learning.unet import ConvAutoencoder

from physics_informed.pinn_model import ThermalPINN
from physics_informed.depth_estimation import PhysicsDepthEstimator, DEPTH_UNAVAILABLE_MSG
from analytics import compute_sequence_statistics
from reporting import (
    measurements_to_dataframe,
    rejected_candidates_to_dataframe,
    export_csv_bytes,
    export_excel_bytes,
    export_pdf_bytes,
    save_intermediate_results,
)

# FLIR-inspired Ironbow custom Plotly colorscale
FLIR_IRONBOW_SCALE = [
    [0.00, "#000014"],
    [0.15, "#260066"],
    [0.35, "#780088"],
    [0.55, "#CC2833"],
    [0.75, "#FA7800"],
    [0.90, "#FFD826"],
    [1.00, "#FFFFFF"],
]

st.set_page_config(
    page_title="ThermoNDT - Thermal NDT Defect Characterization",
    page_icon="🔥",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    .main-header { font-size: 25px; font-weight: 700; color: #00DCFF; margin-bottom: 2px; }
    .sub-header { font-size: 13.5px; color: #91AFD2; margin-bottom: 16px; }
    .metric-card {
        background-color: #121E3A;
        border: 1px solid #23345A;
        border-radius: 8px;
        padding: 10px;
        text-align: center;
    }
    .metric-val { font-size: 20px; font-weight: 700; color: #00DCFF; }
    .metric-lbl { font-size: 10.5px; color: #D7E1F0; text-transform: uppercase; }
</style>
""", unsafe_allow_html=True)


def init_session_state():
    defaults = {
        "thermal_sequence": None,
        "current_file_name": "None",
        "analysis_results": None,
        "pinn_results": None,
        "inspections_count": 0,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


init_session_state()


def apply_display_orientation(cube: np.ndarray, rot_deg: int, flip_h: bool, flip_v: bool) -> np.ndarray:
    """Apply non-destructive rotation/flip to (N, H, W) cube for visualization & analysis."""
    out = cube
    k = (rot_deg // 90) % 4
    if k != 0:
        out = np.rot90(out, k=-k, axes=(1, 2))
    if flip_h:
        out = np.flip(out, axis=2)
    if flip_v:
        out = np.flip(out, axis=1)
    return np.ascontiguousarray(out)


def to_display_unit(arr: np.ndarray, unit: str) -> np.ndarray:
    """Convert Kelvin cube/frame to Celsius when valid Kelvin range, preserving raw sensor counts."""
    mean_v = float(np.mean(arr))
    if unit == "Native / Raw":
        return arr
    if unit == "Celsius (°C)" and (200.0 <= mean_v <= 600.0):
        return arr - 273.15
    if unit == "Kelvin (K)" and (-50.0 <= mean_v < 150.0):
        return arr + 273.15
    return arr


def normalize_01(img: np.ndarray) -> np.ndarray:
    lo, hi = float(np.percentile(img, 2.0)), float(np.percentile(img, 98.0))
    return np.clip((img - lo) / max(hi - lo, 1e-6), 0.0, 1.0).astype(np.float32)


def run_full_analysis_pipeline(
    cube_k: np.ndarray,
    time_vec: np.ndarray,
    fps: float,
    flash_idx: int,
    alpha_m2_s: float,
    pixel_pitch_mm: float,
    use_cal: bool,
    use_depth_cal: bool,
    detection_source: str,
    z_thresh: float,
    min_area_px: int,
    poly_order: int,
    use_bg_corr: bool,
    use_savgol: bool,
    auto_flash: bool = False,
):
    t0 = time.perf_counter()
    # 1. Preprocessing (keep raw cube_k untouched; repair bad/isolated spikes)
    clean_cube = ThermalDenoiser.handle_missing_and_outliers(cube_k)
    clean_cube = ThermalDenoiser.spatial_median(clean_cube, ksize=3)
    if use_savgol and clean_cube.shape[0] >= 7:
        denoised_cube = ThermalDenoiser.temporal_savgol(clean_cube, window_length=9, polyorder=3)
    else:
        denoised_cube = ThermalDenoiser.spatial_gaussian(clean_cube, ksize=3, sigma=0.7)

    # 2. Full Pixel-Level Temporal Thermal Analysis
    pix_res = PixelThermalAnalyzer.analyze(
        denoised_cube,
        time_vec,
        flash_frame_idx=None if auto_flash else flash_idx,
        poly_bg_order=2,
    )
    eff_flash = pix_res.flash_frame_idx
    delta_cube = pix_res.delta_t_cube
    baseline_2d = pix_res.baseline_temp_map

    if use_bg_corr:
        # Use robust polynomial background removal (no Gaussian border ringing halos)
        bg_det, _ = BackgroundCorrector.polynomial_surface_detrend_cube(delta_cube, order=2)
        bg_corr_cube = bg_det
    else:
        bg_corr_cube = delta_cube.copy()

    # 3. Thermography Signal Processing (fixed TSR, PPT, PCT + PLSR, HOS)
    tsr_res = TSRProcessor.compute(delta_cube, time_vec, flash_frame_idx=eff_flash, poly_order=poly_order)
    ppt_res = PPTProcessor.compute(bg_corr_cube, fps=fps, flash_frame_idx=eff_flash)
    pct_res = PCTProcessor.compute(bg_corr_cube, flash_frame_idx=eff_flash, n_components=5)
    plsr_res = PLSRProcessor.compute(bg_corr_cube, time_vec, flash_frame_idx=eff_flash, n_components=3)
    hos_maps = ThermalFeatureExtractor.compute_hos_maps(delta_cube, flash_frame_idx=eff_flash)

    # Noise-calibrated detection map (no arbitrary [p2, p98] -> [0, 1] noise amplification)
    custom_map_lookup = {
        "Verified Spatiotemporal Fusion (Recommended)": None,
        "TSR 2nd Derivative Deviation": tsr_res.peak_second_deriv_map,
        "PPT Phase Contrast (SNR-Gated)": ppt_res.max_phase_contrast_map,
        "PCT (Best Defect EOF)": pct_res.best_defect_eof,
        "PLSR Contrast": plsr_res.defect_contrast_map,
        "Unsupervised Autoencoder (DL)": None,
        "Isolation Forest (ML Anomaly)": None,
    }

    custom_map = None
    if detection_source == "Unsupervised Autoencoder (DL)":
        stack = np.stack([
            pix_res.contrast_energy_z_map,
            tsr_res.peak_second_deriv_map,
            ppt_res.max_phase_contrast_map,
        ], axis=-1)
        custom_map, _ = ConvAutoencoder.fit_and_score_anomaly(stack, epochs=25)
    elif detection_source == "Isolation Forest (ML Anomaly)":
        feat_mat = ThermalFeatureExtractor.extract_pixel_feature_matrix(
            delta_cube, tsr_res.coefficients, ppt_res.max_phase_contrast_map, pct_res.best_defect_eof, flash_frame_idx=eff_flash
        )
        _, custom_map = UnsupervisedAnomalyDetector.detect_isolation_forest(feat_mat, delta_cube.shape[1:])
    else:
        custom_map = custom_map_lookup.get(detection_source)

    # 4. Multi-Stage False-Positive-Resistant Defect Detection
    det_cfg = DetectionPipelineConfig(
        z_threshold=float(z_thresh),
        min_area_px=int(min_area_px),
    )
    det_res = PixelLevelDefectDetector.detect(
        pixel_analysis=pix_res,
        tsr_result=tsr_res,
        ppt_result=ppt_res,
        pct_result=pct_res,
        config=det_cfg,
        custom_anomaly_map=custom_map,
    )

    instances = det_res.instances
    binary_mask = det_res.binary_mask
    labeled_mask = det_res.labeled_mask
    anomaly_map = det_res.anomaly_probability_map
    fused_map = det_res.anomaly_score_map

    # 5. Geometric Sizing (strictly gate mm output on actual spatial calibration)
    effective_pitch = pixel_pitch_mm if use_cal else None
    measurements = DefectGeometryMeasurer.measure_all(
        instances,
        image_shape=delta_cube.shape[1:],
        pixel_pitch_mm=effective_pitch,
        anomaly_map=fused_map,
    )

    # 6. Defect Classification (untrained -> strictly Unknown Thermal Anomaly)
    clf = DefectClassifier()
    if instances:
        inst_feats = DefectFeatureBuilder.extract_for_instances(
            instances, delta_cube, time_vec, tsr_res.peak_second_deriv_map, tsr_res.peak_time_map, ppt_res.max_phase_contrast_map, eff_flash
        )
        cls_preds = clf.predict(inst_feats)
        for m, cp in zip(measurements, cls_preds):
            m.category = cp["predicted_class"]

    # 7. Separate Depth Estimation Module (strictly gated on calibration/material properties)
    obs_time = float(max(time_vec[-1] - time_vec[min(eff_flash, len(time_vec) - 1)], 0.1))
    pinn_diff_map = st.session_state.pinn_results.effective_diffusivity_map if st.session_state.pinn_results else None
    depth_estimates = PhysicsDepthEstimator.estimate_for_defects(
        instances=instances,
        measurements=measurements,
        tsr_peak_time_map=tsr_res.peak_time_map,
        ppt_dom_freq_map=ppt_res.dominant_freq_map,
        alpha_m2_s=alpha_m2_s if use_depth_cal else None,
        observation_time_s=obs_time,
        pinn_diffusivity_map=pinn_diff_map,
        ppt_phase_map=ppt_res.max_phase_contrast_map,
        ppt_phase_slope_map=ppt_res.phase_slope_map,
        decay_ratio_map=pix_res.decay_ratio_map,
        is_calibrated=bool(use_depth_cal),
    )

    # 8. All 6 Required Visual Outputs (1:1 exact original pixel coordinates)
    diag_idx = min(eff_flash + max(2, (delta_cube.shape[0] - eff_flash) // 5), cube_k.shape[0] - 1)
    diagnostic_images = DefectLocalizer.render_diagnostic_suite(
        original_frame=cube_k[diag_idx],
        max_contrast_map=pix_res.max_local_contrast_map,
        anomaly_prob_map=det_res.anomaly_probability_map,
        labeled_mask=labeled_mask,
        instances=instances,
        measurements=measurements,
    )
    overlay_rgb = diagnostic_images["numbered_boxes"]

    elapsed_s = time.perf_counter() - t0
    return {
        "pixel_analysis": pix_res,
        "detection_result": det_res,
        "denoised_cube": denoised_cube,
        "delta_cube": delta_cube,
        "bg_corr_cube": bg_corr_cube,
        "baseline_2d": baseline_2d,
        "tsr": tsr_res,
        "ppt": ppt_res,
        "pct": pct_res,
        "plsr": plsr_res,
        "hos": hos_maps,
        "fused_map": fused_map,
        "anomaly_map": anomaly_map,
        "binary_mask": binary_mask,
        "labeled_mask": labeled_mask,
        "instances": instances,
        "measurements": measurements,
        "depth_estimates": depth_estimates,
        "diagnostic_images": diagnostic_images,
        "overlay_rgb": overlay_rgb,
        "elapsed_s": elapsed_s,
        "diag_idx": diag_idx,
        "effective_flash_idx": eff_flash,
    }


# =============================================================
# SIDEBAR: DATA INGESTION & PIPELINE CONFIGURATION
# =============================================================
st.sidebar.markdown("### 🔥 ThermoNDT Control Panel")

input_source = st.sidebar.radio(
    "Input Data Source",
    ["Preloaded Synthetic Demo (.mat)", "Upload File (.MAT, .SEQ, .TIF, Video, CSV)"],
    index=0
)

sample_path = os.path.join(APP_DIR, "data", "raw", "synthetic_cfrp_pulsed_thermography.mat")

if input_source == "Preloaded Synthetic Demo (.mat)":
    if not os.path.exists(sample_path):
        generate_synthetic_pulsed_thermography_dataset(
            output_dir=os.path.join(APP_DIR, "data", "raw"),
            annotations_dir=os.path.join(APP_DIR, "data", "annotations")
        )
    if st.sidebar.button("⚡ Load Demo CFRP Dataset", use_container_width=True):
        reader = MatReader(sample_path)
        seq = reader.read_sequence()
        st.session_state.thermal_sequence = seq
        st.session_state.current_file_name = "synthetic_cfrp_pulsed_thermography.mat"
        st.session_state.analysis_results = None
        st.session_state.pinn_results = None
        st.sidebar.success("Demo dataset loaded!")
else:
    uploaded_file = st.sidebar.file_uploader(
        "Upload Thermal File (Max 1 GB)",
        type=["mat", "tif", "tiff", "seq", "avi", "mp4", "csv", "xlsx", "png", "jpg"],
        help="Supports MATLAB .mat, FLIR/Norpix .seq, 16-bit TIFF stacks, AVI/MP4, CSV/Excel (up to 1 GB)."
    )
    if uploaded_file is not None:
        file_ext = os.path.splitext(uploaded_file.name)[1].lower()
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_ext) as tmp_file:
            tmp_file.write(uploaded_file.read())
            tmp_path = tmp_file.name

        try:
            if file_ext == ".mat":
                reader = MatReader(tmp_path)
                vars_dict = reader.list_variables()
                var_names = list(vars_dict.keys())
                auto_var = reader.autodetect_thermal_matrix()
                selected_var = st.sidebar.selectbox(
                    "MAT Variable",
                    var_names,
                    index=var_names.index(auto_var) if auto_var in var_names else 0
                )

                var_info = vars_dict.get(selected_var, {})
                raw_shape = var_info.get("shape") or ()
                st.sidebar.markdown("**MAT File Information**")
                st.sidebar.caption(f"Detected array shape: `{raw_shape}` | dtype: `{var_info.get('dtype')}`")

                with st.sidebar.expander("Inspect All MAT Variables"):
                    v_rows = [
                        {"Name": k, "Shape": str(v.get("shape")), "Dtype": v.get("dtype"), "Ndim": v.get("ndim")}
                        for k, v in vars_dict.items()
                    ]
                    st.dataframe(pd.DataFrame(v_rows), use_container_width=True, hide_index=True)

                squeezed_shape = tuple(d for d in raw_shape if d > 1)
                t_ax_sel, h_ax_sel, w_ax_sel = None, 0, 1
                slice_4d = 0
                axes_valid = True

                if len(squeezed_shape) >= 3:
                    try:
                        sugg = reader.suggest_dimensions(selected_var)
                        st.sidebar.caption(f"Auto-Suggestion ({sugg.confidence}): {sugg.reason}")
                        if sugg.requires_user_confirmation:
                            st.sidebar.warning("Confirm axis assignment below if frame resolution looks swapped.")
                        def_t = sugg.temporal_axis if sugg.temporal_axis is not None else 2
                        def_h = sugg.height_axis
                        def_w = sugg.width_axis
                    except Exception:
                        def_t, def_h, def_w = 2, 1, 0

                    if len(squeezed_shape) > 3:
                        slice_4d = int(st.sidebar.number_input("4D Slice Index (Axis 0)", 0, squeezed_shape[0] - 1, 0))
                        squeezed_shape = squeezed_shape[1:4]

                    ax_opts = [0, 1, 2]
                    c_ax1, c_ax2, c_ax3 = st.sidebar.columns(3)
                    t_ax_sel = c_ax1.selectbox("Temporal Axis", ax_opts, index=def_t, help="Axis representing frame count")
                    h_ax_sel = c_ax2.selectbox("Height Axis (Rows)", ax_opts, index=def_h, help="Spatial Y rows")
                    w_ax_sel = c_ax3.selectbox("Width Axis (Cols)", ax_opts, index=def_w, help="Spatial X columns")

                    if len({t_ax_sel, h_ax_sel, w_ax_sel}) != 3:
                        st.sidebar.error("Temporal, Height, and Width axes must be 3 distinct axes!")
                        axes_valid = False
                    else:
                        nf_prev = squeezed_shape[t_ax_sel]
                        nh_prev = squeezed_shape[h_ax_sel]
                        nw_prev = squeezed_shape[w_ax_sel]
                        st.sidebar.info(
                            f"**Number of frames:** {nf_prev}  \n"
                            f"**Frame resolution (W × H):** {nw_prev} × {nh_prev}  \n"
                            f"**Standard shape:** `({nf_prev}, {nh_prev}, {nw_prev})`"
                        )
                elif len(squeezed_shape) == 2:
                    t_ax_sel = None
                    orient_2d = st.sidebar.radio("2D Orientation", ["(Height, Width)", "(Width, Height)"], index=0)
                    h_ax_sel, w_ax_sel = (0, 1) if orient_2d == "(Height, Width)" else (1, 0)
                    st.sidebar.info(f"2D Single Frame -> `({squeezed_shape[h_ax_sel]}, {squeezed_shape[w_ax_sel]})`")
                else:
                    st.sidebar.error(f"Selected variable shape {raw_shape} is not a 2D/3D/4D thermal array.")
                    axes_valid = False

                fps_input = st.sidebar.number_input("Frame Rate (Hz)", min_value=1.0, max_value=1000.0, value=50.0)
                if st.sidebar.button("Load & Reconstruct .MAT", use_container_width=True, disabled=not axes_valid):
                    seq = reader.read_sequence(
                        variable_name=selected_var,
                        default_fps=fps_input,
                        temporal_axis=t_ax_sel,
                        height_axis=h_ax_sel,
                        width_axis=w_ax_sel,
                        slice_index_4d=slice_4d,
                    )
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.session_state.analysis_results = None
                    st.session_state.pinn_results = None
                    st.sidebar.success(f"Loaded '{selected_var}': {seq.num_frames} frames ({seq.width}×{seq.height})")

            elif file_ext == ".seq":
                fps_input = st.sidebar.number_input("Frame Rate (Hz)", min_value=1.0, max_value=1000.0, value=50.0)
                custom_dim = st.sidebar.checkbox("Override Resolution (headerless .seq)", value=False)
                c_w, c_h = None, None
                if custom_dim:
                    c1, c2 = st.sidebar.columns(2)
                    c_w = c1.number_input("Width", 16, 4096, 640)
                    c_h = c2.number_input("Height", 16, 4096, 512)
                if st.sidebar.button("Load & Decode .SEQ", use_container_width=True):
                    seq = SeqReader.read_seq(tmp_path, fps=fps_input, width=c_w, height=c_h)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.session_state.analysis_results = None
                    st.session_state.pinn_results = None
                    st.sidebar.success(f"Decoded {seq.num_frames} frames ({seq.height}×{seq.width})")

            elif file_ext in [".tif", ".tiff"]:
                fps_input = st.sidebar.number_input("Frame Rate (Hz)", 1.0, 1000.0, 50.0)
                if st.sidebar.button("Load TIFF Stack", use_container_width=True):
                    seq = ImageSequenceReader.read_tiff_stack(tmp_path, fps=fps_input)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.session_state.analysis_results = None
                    st.session_state.pinn_results = None

            elif file_ext in [".avi", ".mp4"]:
                if st.sidebar.button("Decode Thermal Video", use_container_width=True):
                    seq = VideoSequenceReader.read_video(tmp_path)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.session_state.analysis_results = None
                    st.session_state.pinn_results = None

            elif file_ext in [".csv", ".xlsx"]:
                if st.sidebar.button("Load Tabular Matrix", use_container_width=True):
                    seq = ImageSequenceReader.read_csv_or_excel(tmp_path)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.session_state.analysis_results = None
                    st.session_state.pinn_results = None
            else:
                if st.sidebar.button("Load Thermal Image", use_container_width=True):
                    seq = ImageSequenceReader.read_image(tmp_path)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.session_state.analysis_results = None
                    st.session_state.pinn_results = None
        except Exception as e:
            st.sidebar.error(f"Error reading file: {e}")

# Orientation & Display Calibration Sidebar
st.sidebar.markdown("---")
st.sidebar.markdown("### 📐 Calibration & Material")
_seq_cur = st.session_state.thermal_sequence
_emb = _seq_cur.metadata.get("embedded", {}) if _seq_cur is not None else {}
_has_emb_pitch = "pixel_pitch_mm" in _emb
_has_emb_mat = "specimen_material" in _emb and _emb["specimen_material"] in STANDARD_MATERIALS

mat_choice = st.sidebar.selectbox("Material", list(STANDARD_MATERIALS.keys()), index=0)
sel_mat = STANDARD_MATERIALS[mat_choice]
use_depth_calib = st.sidebar.checkbox(
    "Material / Depth Calibration Available",
    value=bool(_has_emb_mat),
    help="When unchecked, depth estimation reports: 'Depth estimation unavailable: calibration data required.'"
)
alpha_custom = st.sidebar.number_input(
    "Thermal Diffusivity α (m²/s)",
    min_value=1e-8,
    max_value=5e-4,
    value=float(sel_mat.diffusivity_alpha),
    format="%.2e",
    disabled=not use_depth_calib,
)
use_spatial_calib = st.sidebar.checkbox(
    "Spatial Calibration Known (mm/px)",
    value=bool(_has_emb_pitch),
    help="Never assumes 1 px = 1 mm. Enable only when actual spatial calibration is known."
)
spatial_pitch = st.sidebar.number_input(
    "Pixel Pitch (mm/pixel)",
    0.01,
    20.0,
    float(_emb.get("pixel_pitch_mm", 0.5)),
    0.05,
    disabled=not use_spatial_calib,
)
auto_flash_mode = st.sidebar.checkbox("Auto-Detect Flash Trigger Frame", value=True)
flash_trigger = st.sidebar.number_input(
    "Flash Trigger Frame (Manual)",
    0,
    1000,
    int(_emb.get("flash_frame_index", 5)),
    disabled=auto_flash_mode,
)

with st.sidebar.expander("🔄 Image Orientation (Rotate / Flip)"):
    rot_deg = st.selectbox("Rotate Frame", [0, 90, 180, 270], index=0)
    flip_h = st.checkbox("Flip Horizontal", value=False)
    flip_v = st.checkbox("Flip Vertical", value=False)

with st.sidebar.expander("⚙️ Detection & Processing Settings"):
    det_method = st.selectbox(
        "Defect Detection Engine",
        [
            "Verified Spatiotemporal Fusion (Recommended)",
            "TSR 2nd Derivative Deviation",
            "PPT Phase Contrast (SNR-Gated)",
            "PCT (Best Defect EOF)",
            "PLSR Contrast",
            "Unsupervised Autoencoder (DL)",
            "Isolation Forest (ML Anomaly)",
        ],
        index=0
    )
    z_thresh = st.slider("Sensitivity Threshold (Noise σ)", 2.0, 8.0, 3.5, 0.25)
    min_area_px = st.number_input("Minimum Defect Area (px)", 4, 2000, 15, 5)
    tsr_order = st.slider("TSR Polynomial Order", 3, 7, 5)
    use_bg_corr = st.checkbox("Robust Polynomial Background Correction", value=True)
    use_savgol = st.checkbox("Savitzky-Golay Temporal Smoothing", value=True)

# =============================================================
# MAIN DASHBOARD HEADER & KPIs
# =============================================================
st.markdown('<div class="main-header">ThermoNDT – Automated Thermography Inspection & Defect Characterization</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">FLIR-Style Thermal Viewer | TSR / PPT / PCT / PLSR | Defect Size & Physics-Informed Depth Estimation</div>', unsafe_allow_html=True)

seq: ThermalSequence = st.session_state.thermal_sequence

if seq is None:
    st.info("👈 Load the **Preloaded Synthetic Demo (.mat)** or upload your **.mat / .seq / .tif** file in the sidebar to begin.")
else:
    oriented_cube = apply_display_orientation(seq.data, rot_deg, flip_h, flip_v)
    n_frames, cur_h, cur_w = oriented_cube.shape
    flash_idx_safe = int(np.clip(flash_trigger, 0, max(0, n_frames - 5)))

    # Prominent Run Analysis Action Bar
    act_col1, act_col2 = st.columns([2, 3])
    with act_col1:
        if st.button("🚀 Run Automated Defect Detection, Size & Depth Analysis", type="primary", use_container_width=True):
            if n_frames < 6:
                st.error("Sequence requires at least 6 temporal frames for pulsed thermography TSR/PPT depth analysis.")
            else:
                with st.spinner("Running Pixel-Level Temporal Analysis -> TSR/PPT/PCT -> False-Positive Rejection -> Sizing -> Depth..."):
                    res = run_full_analysis_pipeline(
                        cube_k=oriented_cube,
                        time_vec=seq.time,
                        fps=seq.fps,
                        flash_idx=flash_idx_safe,
                        alpha_m2_s=alpha_custom,
                        pixel_pitch_mm=spatial_pitch,
                        use_cal=use_spatial_calib,
                        use_depth_cal=use_depth_calib,
                        detection_source=det_method,
                        z_thresh=z_thresh,
                        min_area_px=int(min_area_px),
                        poly_order=int(tsr_order),
                        use_bg_corr=use_bg_corr,
                        use_savgol=use_savgol,
                        auto_flash=auto_flash_mode,
                    )
                    st.session_state.analysis_results = res
                    st.session_state.inspections_count += 1
    with act_col2:
        res_cur = st.session_state.analysis_results
        if res_cur:
            ds = res_cur["detection_result"].summary
            st.success(
                f"Analysis Complete in {res_cur['elapsed_s']:.2f}s — "
                f"**{ds['confirmed_count']} Confirmed**, **{ds['potential_count']} Potential**, "
                f"**{ds['rejected_count']} Rejected** (flash frame #{res_cur['effective_flash_idx']})."
            )
        else:
            st.info("Click **Run Automated Defect Detection, Size & Depth Analysis** to analyse every pixel across all frames.")

    # KPI Row
    n_defects = len(res_cur["measurements"]) if res_cur else 0
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.markdown(f'<div class="metric-card"><div class="metric-val">{n_frames}</div><div class="metric-lbl">Frames</div></div>', unsafe_allow_html=True)
    k2.markdown(f'<div class="metric-card"><div class="metric-val">{cur_h} × {cur_w}</div><div class="metric-lbl">Resolution</div></div>', unsafe_allow_html=True)
    k3.markdown(f'<div class="metric-card"><div class="metric-val">{seq.fps:.1f} Hz</div><div class="metric-lbl">Frame Rate</div></div>', unsafe_allow_html=True)
    k4.markdown(f'<div class="metric-card"><div class="metric-val" style="color:#FFC300;">{n_defects}</div><div class="metric-lbl">Defects Found</div></div>', unsafe_allow_html=True)
    k5.markdown(f'<div class="metric-card"><div class="metric-val">{sel_mat.name.split("(")[0].strip()}</div><div class="metric-lbl">Material</div></div>', unsafe_allow_html=True)
    st.markdown("<br>", unsafe_allow_html=True)

    # Tabs
    t_viewer, t_results, t_pre, t_sig, t_pinn, t_export = st.tabs([
        "🖼️ IR Viewer (FLIR-Style)",
        "🎯 Defect Size & Depth Results",
        "🧪 Preprocessing Comparison",
        "📊 TSR / PPT / PCT / PLSR",
        "🧠 PINN & AI Analysis",
        "📥 Download Reports",
    ])

    # ---------------------------------------------------------
    # TAB 1: FLIR-STYLE IR VIEWER
    # ---------------------------------------------------------
    with t_viewer:
        val_note = seq.metadata.get("value_interpretation", "")
        if "Raw Digital" in val_note:
            st.warning(f"ℹ️ {val_note}. Values are preserved unmodified; apply radiometric calibration constants before reporting absolute °C/K.")
        cons = seq.metadata.get("consistency", {})
        bad_cnt = seq.metadata.get("bad_value_count", 0)
        st.caption(
            f"MAT Validation -> Raw Shape: `{seq.metadata.get('raw_shape')}` | Standard: `({n_frames}, {cur_h}, {cur_w})` | "
            f"NaN/Inf Repaired: {bad_cnt} | Bad Pixels: {seq.metadata.get('bad_pixel_count', 0)} | "
            f"Temporal Uniform: {cons.get('uniform_time_step', True)} | Est. Noise σ: {cons.get('estimated_temporal_noise_sigma', 0.0):.4f}"
        )

        c_ctrl1, c_ctrl2, c_ctrl3, c_ctrl4 = st.columns([2.2, 1.3, 1.2, 1.3])
        with c_ctrl1:
            if n_frames > 1:
                frame_idx = st.slider("Frame Index", 0, n_frames - 1, int(min(flash_idx_safe + 8, n_frames - 1)))
            else:
                frame_idx = 0
                st.caption("Single 2D Thermal Frame (1 frame)")
        with c_ctrl2:
            palette_choice = st.selectbox("IR Palette", ["FLIR Ironbow", "inferno", "plasma", "jet", "gray"], index=0)
        with c_ctrl3:
            temp_unit = st.selectbox("Display Unit", ["Celsius (°C)", "Kelvin (K)", "Native / Raw"], index=0)
        with c_ctrl4:
            agc_mode = st.selectbox("Contrast Mode", ["Auto AGC (FLIR-Style)", "Manual Level/Span", "Full Min-Max"], index=0)

        disp_frame = to_display_unit(oriented_cube[frame_idx], temp_unit)
        f_min, f_max = float(np.min(disp_frame)), float(np.max(disp_frame))

        if agc_mode == "Auto AGC (FLIR-Style)":
            _, zmin, zmax = ContrastEnhancer.apply_level_span(disp_frame, low_pct=2.0, high_pct=98.0)
        elif agc_mode == "Manual Level/Span":
            s_c1, s_c2 = st.columns(2)
            p2, p98 = float(np.percentile(disp_frame, 2.0)), float(np.percentile(disp_frame, 98.0))
            if f_max > f_min:
                zmin = s_c1.slider("Level Min", f_min, f_max, p2, step=max((f_max - f_min) / 100.0, 0.01))
                zmax = s_c2.slider("Level Max", f_min, f_max, max(p98, min(f_max, zmin + 0.05)), step=max((f_max - f_min) / 100.0, 0.01))
            else:
                zmin, zmax = f_min, f_max + 1e-4
        else:
            zmin, zmax = f_min, f_max if f_max > f_min else f_min + 1e-4

        scale_arg = FLIR_IRONBOW_SCALE if palette_choice == "FLIR Ironbow" else palette_choice
        curr_t = seq.time[frame_idx] if len(seq.time) > frame_idx else frame_idx / seq.fps
        if temp_unit == "Native / Raw":
            unit_sym = "Value"
        elif "Celsius" in temp_unit and (200.0 <= float(np.mean(oriented_cube[frame_idx])) <= 600.0 or float(np.mean(oriented_cube[frame_idx])) < 150.0):
            unit_sym = "°C"
        else:
            unit_sym = "K"

        ir_col, hist_col = st.columns([2.2, 1.0])
        with ir_col:
            fig_ir = px.imshow(
                disp_frame,
                zmin=zmin,
                zmax=zmax,
                color_continuous_scale=scale_arg,
                labels={"x": "X (px)", "y": "Y (px)", "color": f"{unit_sym}"},
                title=f"IR Frame #{frame_idx} ({cur_w}×{cur_h}) | t = {curr_t:.3f} s | Span: [{zmin:.2f}, {zmax:.2f}] {unit_sym}"
            )
            fig_ir.update_layout(height=490, margin=dict(l=15, r=15, t=45, b=15))
            st.plotly_chart(fig_ir, use_container_width=True)
        with hist_col:
            fig_hist = px.histogram(
                disp_frame.ravel(),
                nbins=40,
                title="Frame Value Distribution",
                labels={"value": unit_sym}
            )
            fig_hist.update_layout(height=490, showlegend=False, margin=dict(l=10, r=10, t=45, b=15))
            st.plotly_chart(fig_hist, use_container_width=True)

        st.caption(f"Frame Stats -> Min: {f_min:.2f} {unit_sym} | Max: {f_max:.2f} {unit_sym} | Mean: {float(np.mean(disp_frame)):.2f} {unit_sym} | Shape: ({n_frames}, {cur_h}, {cur_w})")

        if n_frames > 1:
            with st.expander("🎬 Animate Complete Thermal Sequence"):
                max_anim = st.slider("Max Animation Frames (Subsampled for smooth browser playback)", 10, min(60, n_frames), min(25, n_frames))
                anim_idxs = np.linspace(0, n_frames - 1, max_anim, dtype=int)
                anim_cube = to_display_unit(oriented_cube[anim_idxs], temp_unit)
                _, az_min, az_max = ContrastEnhancer.apply_level_span(anim_cube, low_pct=2.0, high_pct=98.0)
                fig_anim = px.imshow(
                    anim_cube,
                    animation_frame=0,
                    zmin=az_min,
                    zmax=az_max,
                    color_continuous_scale=scale_arg,
                    labels={"animation_frame": "Sample", "x": "X (px)", "y": "Y (px)"},
                    title="Thermal Cooling Sequence Animation"
                )
                fig_anim.update_layout(height=480, margin=dict(l=10, r=10, t=45, b=10))
                st.plotly_chart(fig_anim, use_container_width=True)

    # ---------------------------------------------------------
    # TAB 2: DEFECT DETECTION, SIZE & DEPTH RESULTS
    # ---------------------------------------------------------
    with t_results:
        res = st.session_state.analysis_results
        if res is None:
            st.warning("Run **🚀 Automated Defect Detection, Size & Depth Analysis** above to see defect boundaries, dimensions, and depth estimates.")
        else:
            # All 6 required visual outputs in a clean 3x2 grid
            d_imgs = res["diagnostic_images"]
            st.markdown("#### Six-Panel Diagnostic Visualization Suite (Exact 1:1 Image Coordinates)")
            g1, g2, g3 = st.columns(3)
            with g1:
                st.plotly_chart(px.imshow(d_imgs["original_ir"], title=f"1. Original IR Frame (#{res['diag_idx']})").update_layout(height=280, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
                st.plotly_chart(px.imshow(d_imgs["segmentation_mask"], title="4. Defect Segmentation Mask (ID Colors)").update_layout(height=280, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
            with g2:
                st.plotly_chart(px.imshow(d_imgs["max_contrast"], title="2. Maximum Local Thermal Contrast").update_layout(height=280, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
                st.plotly_chart(px.imshow(d_imgs["annotated_ir"], title="5. Final IR Image with Marked Defects").update_layout(height=280, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
            with g3:
                st.plotly_chart(px.imshow(d_imgs["anomaly_map"], title="3. Pixel-Level Anomaly Probability Map").update_layout(height=280, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
                st.plotly_chart(px.imshow(d_imgs["numbered_boxes"], title="6. Numbered Circles & Measurements").update_layout(height=280, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)

            st.markdown("#### Quantitative Defect Size, Contrast & Depth Table")
            df_meas = measurements_to_dataframe(res["measurements"])
            if df_meas.empty:
                st.info("No regions passed spatiotemporal defect verification criteria (good news for sound panels!).")
            else:
                st.dataframe(df_meas, use_container_width=True, height=300)
                if not use_spatial_calib:
                    st.caption("⚠️ Physical mm dimensions are marked Uncalibrated because Spatial Calibration is disabled.")
                if not use_depth_calib:
                    st.caption(f"ℹ️ {DEPTH_UNAVAILABLE_MSG}")
                else:
                    st.caption("ℹ️ Depth estimates use transient heat diffusion physics (TSR/PPT/PINN) and require reference step-wedge validation.")

            rej_df = rejected_candidates_to_dataframe(res["detection_result"].rejected_candidates)
            if not rej_df.empty:
                with st.expander(f"🛡️ Rejected False-Positive Candidates ({len(rej_df)})"):
                    st.dataframe(rej_df, use_container_width=True, hide_index=True)

            # Detailed Pixel Cooling Probe below results
            st.markdown("---")
            st.markdown("#### Thermal Response Curve Verification (Defect vs. Local Sound-Material Ring)")
            p_col1, p_col2 = st.columns([1, 2.2])
            with p_col1:
                if res["measurements"]:
                    sel_did = st.selectbox("Inspect Detected Defect ID", [m.defect_id for m in res["measurements"]])
                    m_sel = next(m for m in res["measurements"] if m.defect_id == sel_did)
                    inst_sel = next(inst for inst in res["instances"] if inst["defect_id"] == sel_did)
                    def_x, def_y = int(round(m_sel.centroid_x_px)), int(round(m_sel.centroid_y_px))
                else:
                    inst_sel = None
                    def_x, def_y = cur_w // 2, cur_h // 2
                show_loglog = st.checkbox("Double-Logarithmic Scale ln(ΔT) vs ln(t)", value=False)

            with p_col2:
                eff_f = res["effective_flash_idx"]
                t_vec = seq.time[eff_f:] - seq.time[eff_f]
                if inst_sel is not None:
                    d_curve = inst_sel["excess_delta_curve"]
                    s_curve = inst_sel["sound_ring_curve"]
                    c_curve = inst_sel["local_contrast_curve"]
                else:
                    d_curve = res["delta_cube"][eff_f:, def_y, def_x]
                    s_curve = np.median(res["delta_cube"][eff_f:], axis=(1, 2))
                    c_curve = d_curve - s_curve
                fig_c = go.Figure()
                if not show_loglog:
                    fig_c.add_trace(go.Scatter(x=t_vec, y=d_curve, name=f"Defect ({def_x},{def_y}) ΔT", line=dict(color="#00DCFF", width=2.5)))
                    fig_c.add_trace(go.Scatter(x=t_vec, y=s_curve, name="Local Sound Ring ΔT", line=dict(color="#FFC300", dash="dash")))
                    fig_c.add_trace(go.Scatter(x=t_vec, y=c_curve, name="Local Contrast (Defect - Ring)", line=dict(color="#32FF64", width=1.8)))
                    fig_c.update_layout(title="Excess Temperature & Local Contrast Evolution", xaxis_title="Time post-flash (s)", yaxis_title="ΔT", height=320)
                else:
                    valid = t_vec > 0
                    fig_c.add_trace(go.Scatter(x=np.log(t_vec[valid]), y=np.log(np.maximum(d_curve[valid], 1e-4)), name="ln ΔT Defect", line=dict(color="#00DCFF", width=2.5)))
                    fig_c.add_trace(go.Scatter(x=np.log(t_vec[valid]), y=np.log(np.maximum(s_curve[valid], 1e-4)), name="ln ΔT Sound Ring", line=dict(color="#FFC300", dash="dash")))
                    fig_c.update_layout(title="Double-Log Cooling Curve", xaxis_title="ln(t)", yaxis_title="ln(ΔT)", height=320)
                st.plotly_chart(fig_c, use_container_width=True)

    # ---------------------------------------------------------
    # TAB 3: PREPROCESSING COMPARISON
    # ---------------------------------------------------------
    with t_pre:
        res = st.session_state.analysis_results
        if res is None:
            st.info("Run the automated analysis pipeline first to inspect preprocessing stages.")
        else:
            f_view = st.slider("Comparison Frame Index", flash_idx_safe, n_frames - 1, res["diag_idx"], key="pre_slider")
            raw_f = oriented_cube[f_view]
            den_f = res["denoised_cube"][f_view]
            bg_f = res["bg_corr_cube"][f_view]
            enh_f = ContrastEnhancer.clahe_enhance(bg_f)

            c1, c2, c3, c4 = st.columns(4)
            for col, title_s, img_s in [
                (c1, "1. Original Raw", raw_f),
                (c2, "2. Denoised (Median+SG)", den_f),
                (c3, "3. Bg Corrected (Flat)", bg_f),
                (c4, "4. Enhanced (CLAHE)", enh_f),
            ]:
                with col:
                    fig_s = px.imshow(img_s, color_continuous_scale=FLIR_IRONBOW_SCALE, title=title_s)
                    fig_s.update_layout(height=320, coloraxis_showscale=False, margin=dict(l=5, r=5, t=35, b=5))
                    st.plotly_chart(fig_s, use_container_width=True)
                    iqa = ContrastEnhancer.assess_image_quality(img_s)
                    st.caption(f"SNR: {iqa['snr_db']:.1f} dB | Sharpness: {iqa['sharpness_laplacian']:.3f}")

    # ---------------------------------------------------------
    # TAB 4: THERMOGRAPHY SIGNAL PROCESSING (TSR, PPT, PCT, PLSR)
    # ---------------------------------------------------------
    with t_sig:
        res = st.session_state.analysis_results
        if res is None:
            st.info("Run the automated analysis pipeline first to compare TSR, PPT, PCT, PLSR, and HOS.")
        else:
            s1, s2, s3 = st.columns(3)
            with s1:
                st.plotly_chart(px.imshow(res["tsr"].peak_second_deriv_map, color_continuous_scale="inferno", title="TSR Peak |2nd Derivative|").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
                st.plotly_chart(px.imshow(res["pct"].best_defect_eof, color_continuous_scale="viridis", title="PCT (EOF-2 Anomaly)").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
            with s2:
                st.plotly_chart(px.imshow(res["ppt"].max_phase_contrast_map, color_continuous_scale="plasma", title="PPT Max Phase Contrast (rad)").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
                st.plotly_chart(px.imshow(res["plsr"].defect_contrast_map, color_continuous_scale="magma", title="PLSR Component 2 (Zero-Ref)").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
            with s3:
                st.plotly_chart(px.imshow(res["hos"]["skewness_deviation"], color_continuous_scale="cividis", title="HOS Skewness Deviation").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
                st.plotly_chart(px.imshow(res["fused_map"], color_continuous_scale=FLIR_IRONBOW_SCALE, title="Multi-Modal Fused Anomaly Map").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)

            # Interactive PPT frequency explorer
            ppt_freqs = res["ppt"].frequencies_hz
            if len(ppt_freqs) > 1:
                f_idx = st.slider("Inspect Specific PPT Frequency Bin (Hz)", 0, len(ppt_freqs) - 1, 0)
                st.plotly_chart(
                    px.imshow(res["ppt"].phase_cube[f_idx], color_continuous_scale="twilight", title=f"PPT Phase Image at f = {ppt_freqs[f_idx]:.3f} Hz").update_layout(height=350),
                    use_container_width=True
                )

    # ---------------------------------------------------------
    # TAB 5: PHYSICS-INFORMED NEURAL NETWORK (PINN) & AI
    # ---------------------------------------------------------
    with t_pinn:
        st.markdown("#### Physics-Informed Neural Network (Heat Conduction PDE Inversion)")
        st.markdown("Solves $\\frac{\\partial T}{\\partial t} - \\alpha(x,y)\\nabla^2 T = S$ directly on the uploaded IR sequence using PyTorch Autograd without needing external labeled training data.")
        pinn_epochs = st.slider("PINN Optimization Epochs", 40, 200, 80, 20)
        if st.button("🧠 Train Physics-Informed Neural Network (PINN) on Current Sequence", use_container_width=True):
            if n_frames < 6:
                st.error("Sequence needs at least 6 frames for PINN temporal PDE training.")
            else:
                with st.spinner("Optimizing PINN against experimental thermal frames + heat PDE residual..."):
                    delta_tmp, _ = ThermalNormalizer.subtract_baseline(oriented_cube, flash_frame_idx=flash_idx_safe)
                    pinn_res = ThermalPINN.fit_sequence(
                        delta_cube=delta_tmp,
                        time_vec=seq.time,
                        flash_frame_idx=flash_idx_safe,
                        alpha_physical=alpha_custom,
                        pixel_pitch_mm=spatial_pitch if use_spatial_calib else 0.5,
                        epochs=int(pinn_epochs),
                    )
                    st.session_state.pinn_results = pinn_res
                    # Refresh depth estimates if analysis already ran
                    if st.session_state.analysis_results is not None:
                        eff_f = st.session_state.analysis_results.get("effective_flash_idx", flash_idx_safe)
                        obs_t = float(max(seq.time[-1] - seq.time[eff_f], 0.1))
                        st.session_state.analysis_results["depth_estimates"] = PhysicsDepthEstimator.estimate_for_defects(
                            instances=st.session_state.analysis_results["instances"],
                            measurements=st.session_state.analysis_results["measurements"],
                            tsr_peak_time_map=st.session_state.analysis_results["tsr"].peak_time_map,
                            ppt_dom_freq_map=st.session_state.analysis_results["ppt"].dominant_freq_map,
                            alpha_m2_s=alpha_custom if use_depth_calib else None,
                            observation_time_s=obs_t,
                            pinn_diffusivity_map=pinn_res.effective_diffusivity_map,
                            is_calibrated=bool(use_depth_calib),
                        )
                    st.success("PINN physics inversion complete! Depth estimates in Tab 2 updated with PINN diffusivity.")

        if st.session_state.pinn_results is not None:
            pr = st.session_state.pinn_results
            pc1, pc2, pc3 = st.columns(3)
            with pc1:
                st.plotly_chart(px.imshow(pr.reconstructed_temp_map, color_continuous_scale=FLIR_IRONBOW_SCALE, title="PINN Reconstructed Temp").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
            with pc2:
                st.plotly_chart(px.imshow(pr.pde_residual_map, color_continuous_scale="inferno", title="PDE Residual Anomaly |dT/dt - α∇²T|").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)
            with pc3:
                st.plotly_chart(px.imshow(pr.effective_diffusivity_map, color_continuous_scale="viridis", title="Inverted Relative Diffusivity α/α₀").update_layout(height=320, margin=dict(l=5, r=5, t=35, b=5)), use_container_width=True)

            loss_df = pd.DataFrame(pr.loss_history)
            fig_loss = px.line(loss_df, x="epoch", y=["data_loss", "pde_loss", "ic_loss", "bc_loss"], log_y=True, title="PINN Multi-Component Loss Convergence")
            st.plotly_chart(fig_loss, use_container_width=True)

    # ---------------------------------------------------------
    # TAB 6: EXPORT REPORTS & METADATA
    # ---------------------------------------------------------
    with t_export:
        meta_summary = {
            "Source File": st.session_state.current_file_name,
            "Reconstructed Variable": seq.variable_name,
            "Frames x H x W": f"{n_frames} x {cur_h} x {cur_w}",
            "Frame Rate (Hz)": f"{seq.fps:.2f}",
            "Material": sel_mat.name,
            "Thermal Diffusivity (m²/s)": f"{alpha_custom:.3e}",
            "Spatial Pitch (mm/px)": f"{spatial_pitch:.3f}" if use_spatial_calib else "Uncalibrated",
            "Flash Trigger Frame": flash_idx_safe,
            "Detection Method": det_method,
        }
        st.markdown("#### Inspection Summary")
        st.table(pd.DataFrame(list(meta_summary.items()), columns=["Parameter", "Value"]))

        res = st.session_state.analysis_results
        if res is None:
            st.info("Run automated defect detection first to unlock PDF, Excel, CSV, and Annotated Image exports.")
        else:
            df_export = measurements_to_dataframe(res["measurements"])
            e1, e2, e3, e4 = st.columns(4)
            with e1:
                st.download_button(
                    "📄 Download PDF Report",
                    data=export_pdf_bytes(df_export, meta_summary, overlay_rgb=res["overlay_rgb"]),
                    file_name="ThermoNDT_Inspection_Report.pdf",
                    mime="application/pdf",
                    use_container_width=True
                )
            with e2:
                rej_df_exp = rejected_candidates_to_dataframe(res["detection_result"].rejected_candidates)
                st.download_button(
                    "📊 Download Excel Summary",
                    data=export_excel_bytes(df_export, meta_summary, rejected_df=rej_df_exp),
                    file_name="ThermoNDT_Measurements.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )
            with e3:
                st.download_button(
                    "📋 Download CSV Table",
                    data=export_csv_bytes(df_export),
                    file_name="ThermoNDT_Defects.csv",
                    mime="text/csv",
                    use_container_width=True
                )
            with e4:
                img_buf = io.BytesIO()
                Image.fromarray(res["overlay_rgb"]).save(img_buf, format="PNG")
                st.download_button(
                    "🖼️ Download Annotated PNG",
                    data=img_buf.getvalue(),
                    file_name="ThermoNDT_Annotated_Defects.png",
                    mime="image/png",
                    use_container_width=True
                )

            if st.button("💾 Save Full Intermediate Audit Folder (data/results/)", use_container_width=True):
                out_dir = os.path.join(APP_DIR, "data", "results", os.path.splitext(st.session_state.current_file_name)[0])
                saved = save_intermediate_results(
                    output_dir=out_dir,
                    measurements=res["measurements"],
                    metadata_dict=meta_summary,
                    diagnostic_images=res["diagnostic_images"],
                    detection_result=res["detection_result"],
                    pixel_analysis=res["pixel_analysis"],
                )
                st.success(f"Saved {len(saved)} intermediate outputs, 6 PNG visualizations, curves, and reports to `{out_dir}`")
