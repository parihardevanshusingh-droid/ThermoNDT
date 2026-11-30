# ThermoNDT: AI-Powered Infrared Thermography Platform for Non-Destructive Testing

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32.0-FF4B4B.svg)](https://streamlit.io/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.0%2B-EE4C2C.svg)](https://pytorch.org/)

An automated, research-grade software platform and scientific framework for **automated defect detection, localization, semantic segmentation, geometric sizing, and physics-informed neural network (PINN) depth inversion** in Non-Destructive Testing (NDT) using active infrared thermography.

---

## 📁 Repository Overview

```text
├── ThermoNDT/                                             # Core Software Application
│   ├── app.py                                             # Streamlit Interactive Dashboard & Workbench
│   ├── requirements.txt                                   # Python Dependencies
│   ├── run_thermondt.bat                                  # Standalone Application Launcher
│   ├── data/                                              # Demonstration and Test Data
│   │   ├── raw/                                           # Synthetic 3D Pulsed Thermography MAT & TIFF files
│   │   ├── annotations/                                   # Calibrated Ground-Truth Defect Annotations
│   │   └── generate_demo_data.py                          # Physics-Grounded Synthetic Dataset Generator
│   ├── ingestion/                                         # Multi-Format Data Ingestion
│   │   ├── mat_reader.py                                  # MATLAB v4, v6, v7, and v7.3 (HDF5) Reader
│   │   ├── seq_reader.py                                  # Thermal Sequence (.SEQ) Reader (FLIR & Norpix)
│   │   ├── image_reader.py                                # 16-Bit Radiometric TIFF Stacks & Tabular Data
│   │   ├── video_reader.py                                # OpenCV Thermal Video (AVI, MP4) Reader
│   │   ├── metadata_extractor.py                          # Material Thermophysical Library & Specifications
│   │   └── camera_adapters/                               # Manufacturer Adapters (FLIR, Fluke, Optris)
│   └── tests/                                             # Unit & Integration Test Suites
│       └── test_phase1_ingestion.py                       # Automated Unit Tests
│
├── Automated_Pulsed_Thermography_DeepLearning_PINN_Review.pptx # 32-Slide Scientific Presentation Deck
├── build_full_32_slides.ps1                               # PowerPoint Automation Script
├── run_thermondt.bat                                      # Quick Desktop/Folder Launcher
└── [1-18] Research Papers (.pdf)                          # 14 Benchmark NDT Thermography Literature Papers
```

---

## 🚀 Quick Start (Running the Application)

### Option 1: One-Click Launcher (Windows)
Double-click [`run_thermondt.bat`](run_thermondt.bat) in the repository root.

### Option 2: Command Line
```bash
# 1. Navigate to application folder
cd ThermoNDT

# 2. Install dependencies
pip install -r requirements.txt

# 3. Launch the dashboard
streamlit run app.py
```
Open your browser at `http://localhost:8501`.

---

## 🔬 Scientific Highlights & Presentation Deck

The repository includes the complete 32-slide technical presentation deck:
📄 **[`Automated_Pulsed_Thermography_DeepLearning_PINN_Review.pptx`](Automated_Pulsed_Thermography_DeepLearning_PINN_Review.pptx)**

### Key Topics Covered:
1. **Mathematical Fundamentals**: Radiometric radiation laws (Planck, Wien, Stefan-Boltzmann) and 1D/3D Fourier heat diffusion.
2. **Breakdown of 1D Heat Transfer**: Proof of why 1D peak contrast time fails for finite 3D defects due to lateral edge conduction.
3. **Signal Processing Modalities**: Comparative evaluation of TSR (logarithmic polynomial derivatives), PPT (Fourier phase spectra), PCT (SVD empirical orthogonal functions), and PLSR (partial least squares regression).
4. **Three Decades of Neural Architectures**: Evolution from shallow MLPs (1995) to Deep Feedforward Networks (2018), TSR-ANN classifiers (2019), and Stacked Autoencoders (2018).
5. **2023–2026 Breakthroughs**:
   - **PINNs in Pulsed Thermography** (*Lim et al. 2025, Hsiao & Yao 2023*): Inverting defect depth and thermal diffusivity simultaneously without labeled training datasets.
   - **PT-Fusion Multi-Modal Attention Transformer** (*Wei et al. 2024*): Cross-attention fusion of temporal derivatives and frequency phase.
   - **Standardized Public Benchmark Dataset** (*Wei et al. 2023*): 120 specimens, 1,200 calibrated defects.
6. **Proposed Project Architecture**: 18-stage end-to-end processing pipeline, calibration protocols, and 9-phase implementation roadmap.

---

## 🧱 Material Thermophysical Library

ThermoNDT includes pre-configured thermophysical properties for major aerospace and structural materials:

| Material | Conductivity $k$ [$\text{W}/(\text{m}\cdot\text{K})$] | Density $\rho$ [$\text{kg/m}^3$] | Specific Heat $C_p$ [$\text{J}/(\text{kg}\cdot\text{K})$] | Diffusivity $\alpha$ [$\text{m}^2/\text{s}$] |
| :--- | :---: | :---: | :---: | :---: |
| **CFRP (Through-Thickness)** | $0.75$ | $1550$ | $1100$ | $4.40 \times 10^{-7}$ |
| **Mild Steel** | $52.0$ | $7850$ | $460$ | $1.44 \times 10^{-5}$ |
| **Aluminum 6061-T6** | $167.0$ | $2700$ | $896$ | $6.90 \times 10^{-5}$ |
| **PMMA / Plexiglas** | $0.19$ | $1190$ | $1460$ | $1.09 \times 10^{-7}$ |
| **Polyvinyl Chloride (PVC)** | $0.16$ | $1400$ | $1050$ | $1.08 \times 10^{-7}$ |

---

## 🧪 Testing & Verification

Run the automated test suite:
```bash
python ThermoNDT/tests/test_phase1_ingestion.py
```
```text
.......
----------------------------------------------------------------------
Ran 7 tests in 0.256s

OK
```

---

## 📄 License
This project is licensed under the MIT License.
