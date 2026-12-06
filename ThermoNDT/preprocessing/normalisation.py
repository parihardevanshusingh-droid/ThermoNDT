"""
ThermoNDT Preprocessing: Thermal Normalization & Pre-Flash Baseline Subtraction
"""

from typing import Tuple
import numpy as np


class ThermalNormalizer:
    """Provides baseline subtraction and temperature normalization strategies."""

    @staticmethod
    def subtract_baseline(cube: np.ndarray, flash_frame_idx: int = 0) -> Tuple[np.ndarray, np.ndarray]:
        """
        Compute excess temperature ΔT(x,y,t) = T(x,y,t) - T_pre(x,y).
        Uses average of pre-flash frames if flash_frame_idx > 0, else subtracts frame 0 or cold percentile.
        Returns (delta_cube, baseline_2d).
        """
        data = cube.astype(np.float32)
        if flash_frame_idx > 0 and flash_frame_idx < data.shape[0]:
            baseline = np.mean(data[:flash_frame_idx], axis=0)
        else:
            # Estimate ambient baseline from lowest-temperature cooling tail if no pre-flash frames exist
            baseline = np.min(data, axis=0)
        delta = data - baseline[np.newaxis, :, :]
        return delta.astype(np.float32), baseline.astype(np.float32)

    @staticmethod
    def normalize_minmax(cube: np.ndarray) -> np.ndarray:
        """Global [0, 1] min-max normalization across the cube."""
        vmin = float(np.min(cube))
        vmax = float(np.max(cube))
        span = max(vmax - vmin, 1e-6)
        return ((cube - vmin) / span).astype(np.float32)

    @staticmethod
    def normalize_per_frame_zscore(cube: np.ndarray) -> np.ndarray:
        """Frame-wise z-score normalization: (F - mean) / std per frame."""
        out = np.empty_like(cube, dtype=np.float32)
        for t in range(cube.shape[0]):
            f = cube[t]
            mu = float(np.mean(f))
            sd = float(np.std(f))
            out[t] = (f - mu) / max(sd, 1e-6)
        return out

    @staticmethod
    def normalize_reference_frame(cube: np.ndarray, ref_frame_idx: int = 0) -> np.ndarray:
        """
        Pixel-wise thermal contrast normalization relative to an early reference frame
        (reduces spatial non-uniform heating & emissivity multipliers).
        """
        idx = int(np.clip(ref_frame_idx, 0, cube.shape[0] - 1))
        ref = np.where(np.abs(cube[idx]) < 1e-4, 1e-4, cube[idx])
        return (cube / ref[np.newaxis, :, :]).astype(np.float32)
