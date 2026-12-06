# ThermoNDT: AI-Powered Infrared Thermography Inspection and Defect Characterization Platform

ThermoNDT is a research-grade, modular software platform for automated non-destructive testing (NDT) using active infrared thermography. It processes raw radiometric thermal datasets, including MATLAB `.mat` files and multi-modal image/video streams, to perform autonomous defect detection, localization, semantic segmentation, geometric sizing, and physics-informed neural network (PINN) depth inversion.

---

## 1. System Architecture Overview

```
ThermoNDT/
├── app.py                      # Main Streamlit Graphical Application & Dashboard
├── requirements.txt            # Python Dependencies
├── README.md                   # System Architecture & Documentation
│
├── data/
│   ├── raw/                    # Raw imported thermal files (.mat, .tif, .avi)
│   ├── processed/              # Denoised, normalized, and reconstructed cubes
│   ├── annotations/            # Ground-truth defect masks and metrology CSVs
│   ├── results/                # PDF reports, CSV metrics, 3D voxel maps
│   └── generate_demo_data.py   # Synthetic physics-grounded dataset generator
│
├── ingestion/                  # Phase 1: Data Ingestion & Metadata Processing
│   ├── mat_reader.py           # MATLAB v4, v6, v7, and v7.3 (HDF5) Reader
│   ├── seq_reader.py           # Thermal Sequence (.SEQ) Reader (FLIR & Norpix)
│   ├── image_reader.py         # 16-bit Radiometric TIFF stack & tabular reader
│   ├── video_reader.py         # Thermal video reader (OpenCV AVI/MP4)
│   ├── metadata_extractor.py   # Material thermophysics & inspection specs
│   └── camera_adapters/        # Manufacturer SDK & radiometric export adapters
│       ├── base_adapter.py     # Base abstract class for camera integrations
│       └── flir_adapter.py     # FLIR Systems radiometric export adapter
│
├── preprocessing/              # Phase 2: Denoising & Normalization (Planned)
├── thermography/               # Phase 3: TSR, PPT, PCT, PLSR, HOS (Planned)
├── computer_vision/            # Phase 4: Sizing & Segmentation (Planned)
├── machine_learning/           # Phase 5: Supervised Classifiers & SOM (Planned)
├── deep_learning/              # Phase 6: U-Net & PT-Fusion Transformer (Planned)
├── physics_informed/           # Phase 7: PINN Heat Diffusion Engine (Planned)
├── analytics/                  # Phase 8: Statistical Metrology & Plots (Planned)
├── evaluation/                 # Model Evaluation & Benchmark Metrics (Planned)
├── reporting/                  # Phase 8: PDF & Excel Exporters (Planned)
├── models/                     # Checkpoints & Pretrained Weights
└── tests/                      # Unit & Integration Test Suites
    └── test_phase1_ingestion.py# Ingestion & Reconstruction Verification
```

---

## 2. Installation & Setup

Ensure Python 3.10+ is available (e.g., using Anaconda or standard virtual environment).

```bash
# 1. Navigate to the project directory
cd "C:\NDT Thermography\ThermoNDT"

# 2. Install dependencies
pip install -r requirements.txt
```

---

## 3. Running the Test Suite

```bash
python -m unittest tests/test_phase1_ingestion.py
```

---

## 4. Launching the Interactive Application

```bash
streamlit run app.py
```

The interactive dashboard will open in your default browser at `http://localhost:8501`.

---

## 5. Development Roadmap Status

- [x] **Phase 1: Data Ingestion & Sequence Reconstruction** (Completed)
  - Universal MATLAB `.mat` reader (v4/v6/v7 and v7.3 HDF5) with axis-order overrides.
  - FLIR FFF / Norpix `.seq` stream reader with Planck calibration parsing.
  - Multi-page 16-bit radiometric TIFF stack, video, and tabular CSV/Excel readers.
  - FLIR-style IR Viewer (Auto-AGC Level/Span, FLIR Ironbow palette, °C/K toggle, Rotate/Flip).
- [x] **Phase 2: Thermal Preprocessing & Denoising** (Completed)
  - Bad-pixel handling, spatial Median/Gaussian/NLM, Savitzky–Golay temporal smoothing, illumination flattening, DAC, and CLAHE.
- [x] **Phase 3: Thermography Algorithms (TSR, PPT, PCT, PLSR, HOS)** (Completed)
  - Vectorized TSR polynomial derivatives, FFT PPT phase/amplitude, SVD PCT EOFs, NIPALS PLSR, and Skewness/Kurtosis.
- [x] **Phase 4: Defect Detection & Geometric Sizing** (Completed)
  - MAD/Otsu segmentation, contour separation, bounding boxes, centroids, and calibrated mm dimensions.
- [x] **Phase 5: Machine Learning Classification & Anomaly Detection** (Completed)
  - Isolation Forest, K-Means, GMM, Random Forest/SVM classifier (defaults to `Unknown Thermal Anomaly` when untrained), and depth regression.
- [x] **Phase 6: Deep Learning (U-Net, Autoencoder, LSTM, CNN)** (Completed)
  - PyTorch U-Net, unsupervised ConvAutoencoder anomaly scoring, LSTM, and CNN modules.
- [x] **Phase 7: Physics-Informed Neural Networks (PINN Depth Inversion)** (Completed)
  - PyTorch Autograd transient heat conduction PDE loss, unsupervised diffusivity/residual inversion, and TSR/PPT/PINN depth estimation with uncertainty bounds.
- [x] **Phase 8: Complete Application & Report Generation** (Completed)
  - Full multi-tab Streamlit dashboard with downloadable PDF, Excel, CSV, and PNG reports.
- [ ] **Phase 9: Experimental Validation & Benchmarking** (Requires physical laboratory reference step-wedge specimens)
