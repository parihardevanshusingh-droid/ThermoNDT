"""
ThermoNDT Ingestion Module: Base Camera Adapter
Defines extensible interface for camera manufacturer SDKs and radiometric exports.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import numpy as np

from ingestion.mat_reader import ThermalSequence


class BaseCameraAdapter(ABC):
    """Abstract Base Class for infrared camera manufacturers (FLIR, Fluke, Optris)."""

    def __init__(self, camera_model: str, config: Optional[Dict[str, Any]] = None):
        self.camera_model = camera_model
        self.config = config or {}

    @abstractmethod
    def read_radiometric_export(self, file_path: str) -> ThermalSequence:
        """Parse manufacturer-specific radiometric file export into standardized ThermalSequence."""
        pass

    @abstractmethod
    def extract_calibration_constants(self, file_path: str) -> Dict[str, float]:
        """Extract Planck constants (R1, R2, B, F, J0, J1) or sensor calibration parameters."""
        pass

    def counts_to_temperature(
        self,
        digital_counts: np.ndarray,
        emissivity: float = 0.95,
        ambient_temp_k: float = 293.15
    ) -> np.ndarray:
        """
        Convert raw 14-bit or 16-bit digital counts (DL) to radiometric temperature in Kelvin.
        Default linear or Planck calibration curve.
        """
        # Baseline linear calibration if manufacturer calibration curves are not specified
        return digital_counts.astype(np.float32) * 0.01  # e.g., 0.01 K / count in standard FLIR 100x mode
