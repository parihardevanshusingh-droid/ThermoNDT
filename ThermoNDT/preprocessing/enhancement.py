"""
ThermoNDT Preprocessing: Contrast Enhancement, ROI Cropping & Image Quality Assessment
"""

from typing import Tuple, Dict
import numpy as np
import cv2


class ContrastEnhancer:
    """Provides FLIR-style Level/Span stretching, CLAHE enhancement, ROI cropping, and IQA metrics."""

    @staticmethod
    def apply_level_span(frame: np.ndarray, low_pct: float = 2.0, high_pct: float = 98.0) -> Tuple[np.ndarray, float, float]:
        """
        Compute percentile-clipped display bounds (mimics FLIR Auto-AGC Level/Span)
        without altering underlying radiometric temperatures.
        Returns (clipped_frame, vmin, vmax).
        """
        vmin = float(np.percentile(frame, low_pct))
        vmax = float(np.percentile(frame, high_pct))
        if vmax <= vmin:
            vmax = vmin + 1e-4
        clipped = np.clip(frame, vmin, vmax).astype(np.float32)
        return clipped, vmin, vmax

    @staticmethod
    def clahe_enhance(frame: np.ndarray, clip_limit: float = 2.0, tile_size: int = 8) -> np.ndarray:
        """Apply Contrast Limited Adaptive Histogram Equalization (for visualization / defect contrast)."""
        f = frame.astype(np.float32)
        fmin, fmax = float(np.min(f)), float(np.max(f))
        span = max(fmax - fmin, 1e-6)
        u8 = np.clip((f - fmin) / span * 255.0, 0, 255).astype(np.uint8)
        clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(tile_size, tile_size))
        enh = clahe.apply(u8)
        return (fmin + (enh.astype(np.float32) / 255.0) * span).astype(np.float32)

    @staticmethod
    def crop_roi(cube: np.ndarray, x_min: int, y_min: int, x_max: int, y_max: int) -> np.ndarray:
        """Crop 3D sequence spatially to [y_min:y_max, x_min:x_max]."""
        h, w = cube.shape[1], cube.shape[2]
        x0 = max(0, min(x_min, w - 2))
        x1 = max(x0 + 2, min(x_max, w))
        y0 = max(0, min(y_min, h - 2))
        y1 = max(y0 + 2, min(y_max, h))
        return cube[:, y0:y1, x0:x1].copy()

    @staticmethod
    def assess_image_quality(frame: np.ndarray) -> Dict[str, float]:
        """Compute quantitative frame quality metrics (SNR estimate, sharpness, dynamic range)."""
        f = frame.astype(np.float32)
        lap_var = float(cv2.Laplacian(f, cv2.CV_32F).var())
        mu = float(np.mean(f))
        sd = float(np.std(f))
        med = cv2.medianBlur(f, 3)
        noise_std = float(np.std(f - med))
        snr_db = 20.0 * np.log10(max(sd, 1e-6) / max(noise_std, 1e-6))
        return {
            "mean": mu,
            "std": sd,
            "dynamic_range": float(np.max(f) - np.min(f)),
            "estimated_noise_std": noise_std,
            "snr_db": float(snr_db),
            "sharpness_laplacian": lap_var,
        }
