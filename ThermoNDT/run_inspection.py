"""
ThermoNDT Headless CLI Inspection Pipeline
Executes the complete pixel-level pulse thermography workflow on any MAT file:
  MAT FILE -> Validate dimensions -> Extract temperature data -> Pixel-level temporal analysis
  -> Thermal anomaly detection -> Spatial & temporal consistency checking -> Defect segmentation
  -> Individual defect measurement -> Depth estimation (if calibrated)
  -> 6 diagnostic visual outputs -> CSV / Excel / PDF + intermediate NPZ & JSON audit trail.
"""

import argparse
import os
import sys
from typing import Optional

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from ingestion.mat_reader import MatReader
from ingestion.metadata_extractor import STANDARD_MATERIALS
from preprocessing.denoising import ThermalDenoiser
from preprocessing.background_correction import BackgroundCorrector
from thermography.pixel_analysis import PixelThermalAnalyzer
from thermography.tsr import TSRProcessor
from thermography.ppt import PPTProcessor
from thermography.pct import PCTProcessor
from computer_vision.defect_pipeline import PixelLevelDefectDetector, DetectionPipelineConfig
from computer_vision.measurement import DefectGeometryMeasurer
from computer_vision.defect_localisation import DefectLocalizer
from physics_informed.depth_estimation import PhysicsDepthEstimator, DEPTH_UNAVAILABLE_MSG
from reporting import save_intermediate_results, measurements_to_dataframe


def run_mat_inspection(
    mat_path: str,
    output_dir: str,
    variable_name: Optional[str] = None,
    default_fps: float = 50.0,
    pixel_pitch_mm: Optional[float] = None,
    alpha_m2_s: Optional[float] = None,
    material_name: Optional[str] = None,
    flash_frame_idx: Optional[int] = None,
    z_threshold: float = 3.5,
    min_area_px: int = 15,
    poly_order: int = 5,
    temporal_axis: Optional[int] = None,
    height_axis: Optional[int] = None,
    width_axis: Optional[int] = None,
):
    reader = MatReader(mat_path)
    seq = reader.read_sequence(
        variable_name=variable_name,
        default_fps=default_fps,
        spatial_pitch_mm=pixel_pitch_mm,
        temporal_axis=temporal_axis,
        height_axis=height_axis,
        width_axis=width_axis,
    )

    # Resolve optional calibration from CLI or embedded MAT metadata (never fabricate!)
    emb = seq.metadata.get("embedded", {})
    eff_pitch = pixel_pitch_mm if pixel_pitch_mm is not None else seq.spatial_pitch_mm
    eff_alpha = alpha_m2_s
    eff_mat_label = material_name or emb.get("specimen_material") or "Unspecified"
    if eff_alpha is None and material_name in STANDARD_MATERIALS:
        eff_alpha = STANDARD_MATERIALS[material_name].diffusivity_alpha
    elif eff_alpha is None and emb.get("specimen_material") in STANDARD_MATERIALS:
        eff_alpha = STANDARD_MATERIALS[emb["specimen_material"]].diffusivity_alpha
    eff_flash = flash_frame_idx if flash_frame_idx is not None else emb.get("flash_frame_index")

    # Preprocessing (preserves float32 temperatures; suppresses isolated hot/dead pixels)
    clean = ThermalDenoiser.handle_missing_and_outliers(seq.data)
    clean = ThermalDenoiser.spatial_median(clean, ksize=3)
    if clean.shape[0] >= 7:
        denoised = ThermalDenoiser.temporal_savgol(clean, window_length=9, polyorder=3)
    else:
        denoised = clean

    # Full pixel-level temporal analysis
    pix_res = PixelThermalAnalyzer.analyze(
        denoised, seq.time, flash_frame_idx=eff_flash, poly_bg_order=2
    )

    # Robust illumination-detrended cooling cube for PPT/PCT
    bg_corr_cube, _ = BackgroundCorrector.polynomial_surface_detrend_cube(pix_res.delta_t_cube, order=2)

    tsr_res = TSRProcessor.compute(pix_res.delta_t_cube, seq.time, flash_frame_idx=pix_res.flash_frame_idx, poly_order=poly_order)
    ppt_res = PPTProcessor.compute(bg_corr_cube, fps=seq.fps, flash_frame_idx=pix_res.flash_frame_idx)
    pct_res = PCTProcessor.compute(bg_corr_cube, flash_frame_idx=pix_res.flash_frame_idx, n_components=5)

    # False-positive-resistant detection pipeline
    det_res = PixelLevelDefectDetector.detect(
        pixel_analysis=pix_res,
        tsr_result=tsr_res,
        ppt_result=ppt_res,
        pct_result=pct_res,
        config=DetectionPipelineConfig(z_threshold=z_threshold, min_area_px=min_area_px),
    )

    # Sizing (strictly gated on calibration)
    measurements = DefectGeometryMeasurer.measure_all(
        det_res.instances,
        image_shape=(seq.height, seq.width),
        pixel_pitch_mm=eff_pitch,
        anomaly_map=det_res.anomaly_score_map,
    )

    # Separate depth estimation (strictly gated on calibration)
    obs_time = float(max(seq.time[-1] - seq.time[pix_res.flash_frame_idx], 0.1))
    depth_estimates = PhysicsDepthEstimator.estimate_for_defects(
        instances=det_res.instances,
        measurements=measurements,
        tsr_peak_time_map=tsr_res.peak_time_map,
        ppt_dom_freq_map=ppt_res.dominant_freq_map,
        alpha_m2_s=eff_alpha,
        observation_time_s=obs_time,
        ppt_phase_map=ppt_res.max_phase_contrast_map,
        ppt_phase_slope_map=ppt_res.phase_slope_map,
        decay_ratio_map=pix_res.decay_ratio_map,
        is_calibrated=(eff_alpha is not None),
    )

    # 6 required diagnostic visual outputs
    diag_idx = min(pix_res.flash_frame_idx + max(2, (seq.num_frames - pix_res.flash_frame_idx) // 5), seq.num_frames - 1)
    diagnostic_images = DefectLocalizer.render_diagnostic_suite(
        original_frame=seq.data[diag_idx],
        max_contrast_map=pix_res.max_local_contrast_map,
        anomaly_prob_map=det_res.anomaly_probability_map,
        labeled_mask=det_res.labeled_mask,
        instances=det_res.instances,
        measurements=measurements,
    )

    meta_summary = {
        "Source File": os.path.basename(mat_path),
        "Variable": seq.variable_name,
        "Raw Shape": str(seq.metadata["raw_shape"]),
        "Standard Shape (N, H, W)": f"({seq.num_frames}, {seq.height}, {seq.width})",
        "Raw Dtype": seq.metadata["raw_dtype"],
        "Value Interpretation": seq.metadata["value_interpretation"],
        "NaN / Inf Count": f"{seq.metadata['nan_count']} / {seq.metadata['inf_count']}",
        "Temporal Consistent": str(seq.metadata["consistency"]["is_temporally_consistent"]),
        "Frame Rate (Hz)": f"{seq.fps:.3f}",
        "Flash Trigger Frame": f"{pix_res.flash_frame_idx} ({'auto' if pix_res.flash_auto_detected else 'manual/embedded'})",
        "Spatial Pitch (mm/px)": f"{eff_pitch:.4f}" if eff_pitch is not None else "Uncalibrated",
        "Material": eff_mat_label,
        "Thermal Diffusivity (m2/s)": f"{eff_alpha:.3e}" if eff_alpha is not None else DEPTH_UNAVAILABLE_MSG,
        "Noise Floor Sigma": f"{pix_res.global_noise_sigma:.5f}",
    }

    saved = save_intermediate_results(
        output_dir=output_dir,
        measurements=measurements,
        metadata_dict=meta_summary,
        diagnostic_images=diagnostic_images,
        detection_result=det_res,
        pixel_analysis=pix_res,
    )
    # Also save crisp high-resolution report card with side legend
    from PIL import Image
    card_rgb = DefectLocalizer.render_report_card(seq.data[diag_idx], det_res.instances, measurements)
    card_path = os.path.join(output_dir, "07_annotated_report_card.png")
    Image.fromarray(card_rgb).save(card_path)
    saved["report_card_png"] = card_path

    return {
        "sequence": seq,
        "pixel_analysis": pix_res,
        "detection_result": det_res,
        "measurements": measurements,
        "depth_estimates": depth_estimates,
        "diagnostic_images": diagnostic_images,
        "saved_paths": saved,
        "dataframe": measurements_to_dataframe(measurements),
    }


def main():
    parser = argparse.ArgumentParser(description="ThermoNDT Pixel-Level Pulse Thermography Inspection")
    parser.add_argument("mat_file", help="Path to input .mat file")
    parser.add_argument("-o", "--output", default=None, help="Output directory for reports & intermediate images")
    parser.add_argument("--var", default=None, help="MAT variable name")
    parser.add_argument("--fps", type=float, default=50.0, help="Fallback frame rate (Hz) if not in MAT file")
    parser.add_argument("--pitch-mm", type=float, default=None, help="Actual pixel pitch in mm/px (leave unset if uncalibrated)")
    parser.add_argument("--material", default=None, choices=list(STANDARD_MATERIALS.keys()), help="Material name for diffusivity")
    parser.add_argument("--alpha", type=float, default=None, help="Thermal diffusivity in m^2/s")
    parser.add_argument("--flash-frame", type=int, default=None, help="Manual flash trigger frame index")
    parser.add_argument("--z-thresh", type=float, default=3.5, help="Detection threshold in noise sigma units")
    parser.add_argument("--min-area", type=int, default=15, help="Minimum defect area in pixels")
    args = parser.parse_args()

    out_dir = args.output or os.path.join(
        APP_DIR, "data", "results", os.path.splitext(os.path.basename(args.mat_file))[0]
    )
    res = run_mat_inspection(
        mat_path=args.mat_file,
        output_dir=out_dir,
        variable_name=args.var,
        default_fps=args.fps,
        pixel_pitch_mm=args.pitch_mm,
        alpha_m2_s=args.alpha,
        material_name=args.material,
        flash_frame_idx=args.flash_frame,
        z_threshold=args.z_thresh,
        min_area_px=args.min_area,
    )
    print("Inspection Summary:", res["detection_result"].summary)
    if not res["dataframe"].empty:
        print(res["dataframe"][["Defect ID", "Status", "Confidence", "Centroid X (px)", "Centroid Y (px)", "Eq. Circular Diam (mm)", "Max Thermal Contrast", "Est. Depth (mm)"]].to_string(index=False))
    else:
        print("No defects detected.")
    print(f"Saved {len(res['saved_paths'])} files to: {out_dir}")


if __name__ == "__main__":
    main()
