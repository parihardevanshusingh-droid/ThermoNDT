"""
ThermoNDT: AI-Powered Infrared Thermography Inspection & Defect Characterization Platform
Main Streamlit Application Dashboard (Phase 1: Ingestion, Inspection & Sequence Reconstruction)
"""

import os
import sys
import tempfile
import numpy as np
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt
import plotly.express as px
import plotly.graph_objects as go

# Ensure project root is in sys.path
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from ingestion.mat_reader import MatReader, ThermalSequence
from ingestion.image_reader import ImageSequenceReader
from ingestion.video_reader import VideoSequenceReader
from ingestion.seq_reader import SeqReader
from ingestion.metadata_extractor import InspectionMetadata, STANDARD_MATERIALS
from data.generate_demo_data import generate_synthetic_pulsed_thermography_dataset

# Streamlit Page Configuration
st.set_page_config(
    page_title="ThermoNDT - Thermal NDT Defect Characterization",
    page_icon="🔥",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
<style>
    .main-header {
        font-size: 26px;
        font-weight: 700;
        color: #00DCFF;
        margin-bottom: 2px;
    }
    .sub-header {
        font-size: 14px;
        color: #91AFD2;
        margin-bottom: 20px;
    }
    .metric-card {
        background-color: #121E3A;
        border: 1px solid #23345A;
        border-radius: 8px;
        padding: 12px;
        text-align: center;
    }
    .metric-val {
        font-size: 22px;
        font-weight: 700;
        color: #00DCFF;
    }
    .metric-lbl {
        font-size: 11px;
        color: #D7E1F0;
        text-transform: uppercase;
    }
</style>
""", unsafe_allow_html=True)


def init_session_state():
    """Initialize Streamlit session state variables."""
    if "thermal_sequence" not in st.session_state:
        st.session_state.thermal_sequence = None
    if "metadata" not in st.session_state:
        st.session_state.metadata = InspectionMetadata()
    if "current_file_name" not in st.session_state:
        st.session_state.current_file_name = "None"


init_session_state()

# -------------------------------------------------------------
# SIDEBAR: DATA INGESTION & CONFIGURATION
# -------------------------------------------------------------
st.sidebar.markdown("### 🔥 ThermoNDT Ingestion Engine")
st.sidebar.caption("Active Infrared Thermography Inspection System")

input_source = st.sidebar.radio(
    "Select Input Source",
    ["Use Preloaded Synthetic Demonstration Data", "Upload File (MAT, TIFF, Video, CSV, Image)"],
    index=0
)

uploaded_file = None
sample_path = os.path.join(APP_DIR, "data", "raw", "synthetic_cfrp_pulsed_thermography.mat")

if input_source == "Use Preloaded Synthetic Demonstration Data":
    if not os.path.exists(sample_path):
        with st.spinner("Generating synthetic pulsed thermography standard..."):
            generate_synthetic_pulsed_thermography_dataset(
                output_dir=os.path.join(APP_DIR, "data", "raw"),
                annotations_dir=os.path.join(APP_DIR, "data", "annotations")
            )
    if st.sidebar.button("⚡ Load Demo CFRP Dataset", use_container_width=True):
        reader = MatReader(sample_path)
        seq = reader.read_sequence()
        st.session_state.thermal_sequence = seq
        st.session_state.current_file_name = "synthetic_cfrp_pulsed_thermography.mat"
        st.sidebar.success("Successfully loaded synthetic CFRP pulsed thermography cube!")
else:
    uploaded_file = st.sidebar.file_uploader(
        "Upload Thermal File",
        type=["mat", "tif", "tiff", "seq", "avi", "mp4", "csv", "xlsx", "png", "jpg"],
        help="Upload MATLAB MAT cubes, FLIR/Norpix .SEQ streams, multi-page radiometric TIFFs, thermal videos, or tabular CSVs (Up to 1 GB)."
    )

    if uploaded_file is not None:
        file_ext = os.path.splitext(uploaded_file.name)[1].lower()
        # Save to temporary file for inspection
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_ext) as tmp_file:
            tmp_file.write(uploaded_file.read())
            tmp_path = tmp_file.name

        try:
            if file_ext == ".mat":
                reader = MatReader(tmp_path)
                vars_dict = reader.list_variables()
                st.sidebar.markdown("**MAT File Variable Inspector:**")
                var_names = list(vars_dict.keys())
                auto_var = reader.autodetect_thermal_matrix()
                selected_var = st.sidebar.selectbox("Select Thermal Matrix Variable", var_names, index=var_names.index(auto_var) if auto_var in var_names else 0)
                fps_input = st.sidebar.number_input("Acquisition Frame Rate (Hz)", min_value=1.0, max_value=1000.0, value=50.0)

                if st.sidebar.button("Reconstruct Sequence", use_container_width=True):
                    seq = reader.read_sequence(variable_name=selected_var, default_fps=fps_input)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.sidebar.success(f"Loaded '{selected_var}' ({seq.num_frames} frames, {seq.height}x{seq.width})")

            elif file_ext == ".seq":
                st.sidebar.markdown("**FLIR / Norpix .SEQ Stream Inspector:**")
                fps_input = st.sidebar.number_input("Acquisition Frame Rate (Hz)", min_value=1.0, max_value=1000.0, value=50.0)
                custom_dim = st.sidebar.checkbox("Custom Resolution Override (for headerless raw .seq)", value=False)
                c_w, c_h = None, None
                if custom_dim:
                    c_col1, c_col2 = st.sidebar.columns(2)
                    c_w = c_col1.number_input("Width (px)", min_value=16, max_value=4096, value=640)
                    c_h = c_col2.number_input("Height (px)", min_value=16, max_value=4096, value=512)

                if st.sidebar.button("Reconstruct .SEQ Stream", use_container_width=True):
                    seq = SeqReader.read_seq(tmp_path, fps=fps_input, width=c_w, height=c_h)
                    st.session_state.thermal_sequence = seq
                    st.session_state.current_file_name = uploaded_file.name
                    st.sidebar.success(f"Decoded {seq.num_frames} frames ({seq.height}x{seq.width}) from .SEQ file")

            elif file_ext in [".tif", ".tiff"]:
                fps_input = st.sidebar.number_input("Frame Rate (Hz)", value=50.0)
                seq = ImageSequenceReader.read_tiff_stack(tmp_path, fps=fps_input)
                st.session_state.thermal_sequence = seq
                st.session_state.current_file_name = uploaded_file.name
                st.sidebar.success(f"Loaded TIFF stack ({seq.num_frames} frames)")

            elif file_ext in [".avi", ".mp4"]:
                seq = VideoSequenceReader.read_video(tmp_path)
                st.session_state.thermal_sequence = seq
                st.session_state.current_file_name = uploaded_file.name
                st.sidebar.success(f"Decoded {seq.num_frames} video frames at {seq.fps:.1f} FPS")

            elif file_ext in [".csv", ".xlsx"]:
                seq = ImageSequenceReader.read_csv_or_excel(tmp_path)
                st.session_state.thermal_sequence = seq
                st.session_state.current_file_name = uploaded_file.name
                st.sidebar.success("Loaded tabular temperature field")

            else:
                seq = ImageSequenceReader.read_image(tmp_path)
                st.session_state.thermal_sequence = seq
                st.session_state.current_file_name = uploaded_file.name
                st.sidebar.success("Loaded single thermal image")

        except Exception as e:
            st.sidebar.error(f"Error parsing file: {e}")

# Material Specification Sidebar
st.sidebar.markdown("---")
st.sidebar.markdown("### 🧱 Material Thermophysics")
mat_choice = st.sidebar.selectbox("Specimen Material", list(STANDARD_MATERIALS.keys()), index=0)
sel_mat = STANDARD_MATERIALS[mat_choice]
st.sidebar.caption(f"**Conductivity (k)**: {sel_mat.conductivity_k:.2f} W/(m·K)")
st.sidebar.caption(f"**Diffusivity (α)**: {sel_mat.diffusivity_alpha:.2e} m²/s")
st.sidebar.caption(f"**Effusivity (e)**: {sel_mat.effusivity_e:.1f} W·s^0.5/(m²·K)")

spatial_pitch = st.sidebar.number_input("Spatial Pitch (mm/pixel)", min_value=0.01, max_value=10.0, value=0.5, step=0.05)
flash_trigger = st.sidebar.number_input("Flash Trigger Frame Index", min_value=0, max_value=500, value=5)

# -------------------------------------------------------------
# MAIN DASHBOARD HEADER & KPI METRICS
# -------------------------------------------------------------
st.markdown('<div class="main-header">ThermoNDT – Automated Thermography Inspection Platform</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">Research-Grade Non-Destructive Testing (NDT) Signal Processing, Computer Vision & PINN Inversion</div>', unsafe_allow_html=True)

seq: ThermalSequence = st.session_state.thermal_sequence

col1, col2, col3, col4, col5 = st.columns(5)
with col1:
    st.markdown('<div class="metric-card"><div class="metric-val">{}</div><div class="metric-lbl">Total Frames</div></div>'.format(seq.num_frames if seq else 0), unsafe_allow_html=True)
with col2:
    dim_str = f"{seq.height} × {seq.width}" if seq else "0 × 0"
    st.markdown(f'<div class="metric-card"><div class="metric-val">{dim_str}</div><div class="metric-lbl">Resolution (H×W)</div></div>', unsafe_allow_html=True)
with col3:
    fps_str = f"{seq.fps:.1f} Hz" if seq else "0.0 Hz"
    st.markdown(f'<div class="metric-card"><div class="metric-val">{fps_str}</div><div class="metric-lbl">Sampling Rate</div></div>', unsafe_allow_html=True)
with col4:
    dur_str = f"{seq.duration_seconds:.2f} s" if seq else "0.00 s"
    st.markdown(f'<div class="metric-card"><div class="metric-val">{dur_str}</div><div class="metric-lbl">Acquisition Time</div></div>', unsafe_allow_html=True)
with col5:
    status_str = "LOADED" if seq else "AWAITING DATA"
    color = "#00DCFF" if seq else "#FFC300"
    st.markdown(f'<div class="metric-card"><div class="metric-val" style="color: {color};">{status_str}</div><div class="metric-lbl">System Status</div></div>', unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# -------------------------------------------------------------
# WORKBENCH: VISUALIZATION & TEMPORAL ANALYSIS
# -------------------------------------------------------------
if seq is None:
    st.info("👈 Please load a dataset using the sidebar to begin thermal sequence inspection. You can select 'Use Preloaded Synthetic Demonstration Data' and click 'Load Demo CFRP Dataset'.")
else:
    tab1, tab2, tab3 = st.tabs(["🖼️ 2D Thermal Frame Viewer", "📈 Pixel Probe & Cooling Dynamics", "📋 Metadata & File Summary"])

    with tab1:
        st.markdown("#### Spatiotemporal Thermal Sequence Playback")
        ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([3, 1, 1])

        with ctrl_col1:
            frame_idx = st.slider("Sequence Frame Index", 0, seq.num_frames - 1, int(min(15, seq.num_frames - 1)))
        with ctrl_col2:
            cmap_choice = st.selectbox("Colormap", ["inferno", "plasma", "viridis", "magma", "jet", "gray"], index=0)
        with ctrl_col3:
            curr_time = seq.time[frame_idx] if len(seq.time) > frame_idx else frame_idx / seq.fps
            st.metric("Timestamp", f"{curr_time:.3f} s")

        frame_data = seq.get_frame(frame_idx)

        # Plot 2D thermal frame with Plotly
        fig_frame = px.imshow(
            frame_data,
            color_continuous_scale=cmap_choice,
            labels={"x": "X (pixels)", "y": "Y (pixels)", "color": "Temperature (K)"},
            title=f"Thermal Frame #{frame_idx} | Time: {curr_time:.3f} s post-flash (File: {st.session_state.current_file_name})"
        )
        fig_frame.update_layout(
            height=500,
            margin=dict(l=20, r=20, t=40, b=20),
            coloraxis_colorbar=dict(title="Temp (K)")
        )
        st.plotly_chart(fig_frame, use_container_width=True)

        st.caption(f"Min: {np.min(frame_data):.2f} K | Max: {np.max(frame_data):.2f} K | Mean: {np.mean(frame_data):.2f} K | Std: {np.std(frame_data):.2f} K")

    with tab2:
        st.markdown("#### Interactive Pixel Thermal History (Transient Decay Profile)")
        st.markdown("Inspect local cooling trajectories to compare subsurface defect thermal reflection against sound background decay.")

        pcol1, pcol2 = st.columns([1, 2])

        with pcol1:
            st.markdown("**Probe 1: Defect Pixel**")
            p1_x = st.number_input("Probe 1 X (Pixel)", 0, seq.width - 1, int(seq.width * 0.28))
            p1_y = st.number_input("Probe 1 Y (Pixel)", 0, seq.height - 1, int(seq.height * 0.33))

            st.markdown("**Probe 2: Sound Background Pixel**")
            p2_x = st.number_input("Probe 2 X (Pixel)", 0, seq.width - 1, int(seq.width * 0.70))
            p2_y = st.number_input("Probe 2 Y (Pixel)", 0, seq.height - 1, int(seq.height * 0.70))

            log_scale = st.checkbox("Show Double-Logarithmic Scale (ln T vs ln t)", value=False)

        with pcol2:
            t1, t_prof1 = seq.get_pixel_history(y=p1_y, x=p1_x)
            t2, t_prof2 = seq.get_pixel_history(y=p2_y, x=p2_x)

            fig_decay = go.Figure()

            if not log_scale:
                fig_decay.add_trace(go.Scatter(x=t1, y=t_prof1, mode="lines+markers", name=f"Defect Probe ({p1_x}, {p1_y})", line=dict(color="#00DCFF", width=2)))
                fig_decay.add_trace(go.Scatter(x=t2, y=t_prof2, mode="lines", name=f"Sound Background ({p2_x}, {p2_y})", line=dict(color="#FFAA00", width=2, dash="dash")))
                fig_decay.update_layout(
                    title="Transient Temperature Cooling Curves T(t)",
                    xaxis_title="Time post-flash (seconds)",
                    yaxis_title="Surface Temperature (Kelvin)",
                    height=450,
                    margin=dict(l=20, r=20, t=40, b=20),
                    legend=dict(x=0.65, y=0.95)
                )
            else:
                # Log-log domain: ln(ΔT) vs ln(t) post-flash
                valid_indices = np.where(t1 > 0)[0]
                t_sub = t1[valid_indices]
                p1_sub = np.maximum(t_prof1[valid_indices] - np.min(t_prof1), 1e-4)
                p2_sub = np.maximum(t_prof2[valid_indices] - np.min(t_prof2), 1e-4)

                fig_decay.add_trace(go.Scatter(x=np.log(t_sub), y=np.log(p1_sub), mode="lines+markers", name=f"ln ΔT Defect ({p1_x}, {p1_y})", line=dict(color="#00DCFF", width=2)))
                fig_decay.add_trace(go.Scatter(x=np.log(t_sub), y=np.log(p2_sub), mode="lines", name=f"ln ΔT Sound ({p2_x}, {p2_y})", line=dict(color="#FFAA00", width=2, dash="dash")))
                fig_decay.update_layout(
                    title="Double-Logarithmic Plot: ln(ΔT) vs ln(t) [Slope = -0.5 Baseline]",
                    xaxis_title="ln(Time)",
                    yaxis_title="ln(ΔTemperature)",
                    height=450,
                    margin=dict(l=20, r=20, t=40, b=20),
                    legend=dict(x=0.65, y=0.95)
                )

            st.plotly_chart(fig_decay, use_container_width=True)

    with tab3:
        st.markdown("#### Sequence Metadata & File Attributes")
        meta_dict = {
            "Source File": st.session_state.current_file_name,
            "Reconstructed Variable": seq.variable_name,
            "Total Frames": seq.num_frames,
            "Frame Height": seq.height,
            "Frame Width": seq.width,
            "Frame Rate (Hz)": seq.fps,
            "Duration (s)": seq.duration_seconds,
            "Spatial Pitch (mm/px)": spatial_pitch,
            "Selected Material": sel_mat.name,
            "Thermal Diffusivity (m²/s)": f"{sel_mat.diffusivity_alpha:.3e}"
        }
        df_meta = pd.DataFrame(list(meta_dict.items()), columns=["Attribute", "Value"])
        st.table(df_meta)

        if st.checkbox("Show Detailed Dictionary Metadata"):
            st.json(seq.metadata)
