"""
ThermoNDT Ingestion Module: FLIR Camera Adapter
Handles FLIR radiometric exports (16-bit radiometric TIFFs, CSV matrices, raw counts).
"""

import os
from typing import Dict, Any, Optional
import numpy as np

from ingestion.camera_adapters.base_adapter import BaseCameraAdapter
from ingestion.image_reader import ImageSequenceReader
from ingestion.mat_reader import ThermalSequence
from ingestion.seq_reader import SeqReader


class FlirCameraAdapter(BaseCameraAdapter):
    """Adapter for FLIR Systems thermal cameras (SC655, A6750sc, T-Series)."""

    def __init__(self, camera_model: str = "FLIR_SC655", config: Optional[Dict[str, Any]] = None):
        super().__init__(camera_model=camera_model, config=config)

    def read_radiometric_export(self, file_path: str, fps: float = 50.0) -> ThermalSequence:
        """Read FLIR radiometric export file (.seq, .tiff, .csv, image)."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"FLIR export file not found: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".seq":
            seq = SeqReader.read_seq(file_path, fps=fps)
        elif ext in [".tif", ".tiff"]:
            seq = ImageSequenceReader.read_tiff_stack(file_path, fps=fps)
        elif ext in [".csv", ".xlsx", ".xls"]:
            seq = ImageSequenceReader.read_csv_or_excel(file_path, fps=fps)
        else:
            seq = ImageSequenceReader.read_image(file_path)

        seq.metadata["camera_manufacturer"] = "FLIR Systems"
        seq.metadata["camera_model"] = self.camera_model
        return seq

    def extract_calibration_constants(self, file_path: str) -> Dict[str, float]:
        """Return standard FLIR radiometric calibration parameters."""
        return {
            "Planck_R1": 21106.77,
            "Planck_B": 1501.0,
            "Planck_F": 1.0,
            "Planck_O": -7340.0,
            "Planck_R2": 0.012545
        }
