"""
ThermoNDT Preprocessing: Thermal Denoising & Missing Data Handling
Implements missing/bad-pixel replacement, spatial filtering (Gaussian, Median, Non-Local Means),
and temporal smoothing (Savitzky-Golay).
"""

import numpy as np
import cv2
from scipy.signal import savgol_filter


class ThermalDenoiser:
    """Spatial and temporal denoising operations preserving float32 radiometric accuracy."""

    @staticmethod
    def handle_missing_and_outliers(cube: np.ndarray, z_thresh: float = 5.0) -> np.ndarray:
        """Replace NaNs, Infs, and extreme dead/hot pixel spikes using spatial median fallback."""
        out = cube.astype(np.float32, copy=True)
        for t in range(out.shape[0]):
            frame = out[t]
            invalid = ~np.isfinite(frame)
            med_frame = cv2.medianBlur(np.nan_to_num(frame, nan=float(np.nanmedian(frame)) if np.isfinite(frame).any() else 0.0), 3)
            # Detect dead/hot spikes via MAD
            diff = np.abs(frame - med_frame)
            mad = float(np.median(diff[np.isfinite(diff)])) if np.isfinite(diff).any() else 0.0
            if mad > 1e-6:
                outlier_mask = invalid | (diff > z_thresh * 1.4826 * mad)
            else:
                outlier_mask = invalid
            if outlier_mask.any():
                frame[outlier_mask] = med_frame[outlier_mask]
                out[t] = frame
        return out

    @staticmethod
    def spatial_gaussian(cube: np.ndarray, ksize: int = 3, sigma: float = 0.8) -> np.ndarray:
        """Apply 2D Gaussian smoothing per frame."""
        ksize = max(3, ksize | 1)  # Ensure odd >= 3
        out = np.empty_like(cube, dtype=np.float32)
        for t in range(cube.shape[0]):
            out[t] = cv2.GaussianBlur(cube[t].astype(np.float32), (ksize, ksize), sigmaX=sigma)
        return out

    @staticmethod
    def spatial_median(cube: np.ndarray, ksize: int = 3) -> np.ndarray:
        """Apply 2D median filtering per frame to suppress salt-and-pepper / dead-pixel noise."""
        ksize = max(3, ksize | 1)
        if ksize not in (3, 5):
            ksize = 3
        out = np.empty_like(cube, dtype=np.float32)
        for t in range(cube.shape[0]):
            out[t] = cv2.medianBlur(cube[t].astype(np.float32), ksize)
        return out

    @staticmethod
    def spatial_nlm(cube: np.ndarray, h_strength: float = 5.0) -> np.ndarray:
        """Apply Non-Local Means denoising per frame on normalized 8-bit map scaled back to float32."""
        out = np.empty_like(cube, dtype=np.float32)
        for t in range(cube.shape[0]):
            f = cube[t].astype(np.float32)
            fmin, fmax = float(np.min(f)), float(np.max(f))
            span = max(fmax - fmin, 1e-6)
            u8 = np.clip((f - fmin) / span * 255.0, 0, 255).astype(np.uint8)
            den_u8 = cv2.fastNlMeansDenoising(u8, None, h=h_strength, templateWindowSize=7, searchWindowSize=21)
            out[t] = fmin + (den_u8.astype(np.float32) / 255.0) * span
        return out

    @staticmethod
    def temporal_savgol(cube: np.ndarray, window_length: int = 11, polyorder: int = 3) -> np.ndarray:
        """Apply Savitzky-Golay temporal polynomial smoothing along the time axis (axis=0)."""
        n_frames = cube.shape[0]
        if n_frames < 5:
            return cube.astype(np.float32, copy=True)
        win = min(window_length, n_frames if n_frames % 2 == 1 else n_frames - 1)
        win = max(5, win | 1)
        poly = min(polyorder, win - 2)
        return savgol_filter(cube.astype(np.float32), window_length=win, polyorder=poly, axis=0).astype(np.float32)
