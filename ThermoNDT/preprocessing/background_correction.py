"""
ThermoNDT Preprocessing: Background Correction & Non-Uniform Heating Compensation
"""

import numpy as np
import cv2


class BackgroundCorrector:
    """Compensates for non-uniform flash illumination and background thermal drift."""

    @staticmethod
    def spatial_illumination_flattening(cube: np.ndarray, sigma_ratio: float = 0.15) -> np.ndarray:
        """
        Estimate low-frequency non-uniform heating surface per frame via large-kernel Gaussian blur
        and subtract it to isolate localized subsurface defect contrast.
        """
        h, w = cube.shape[1], cube.shape[2]
        sigma = max(5.0, min(h, w) * sigma_ratio)
        ksize = int(max(11, (int(sigma * 4) | 1)))
        out = np.empty_like(cube, dtype=np.float32)
        for t in range(cube.shape[0]):
            f = cube[t].astype(np.float32)
            bg = cv2.GaussianBlur(f, (ksize, ksize), sigmaX=sigma)
            out[t] = f - bg
        return out

    @staticmethod
    def polynomial_surface_detrend(frame: np.ndarray, order: int = 2) -> np.ndarray:
        """Fit a 2D polynomial surface (illumination halo) to a single 2D frame and return residual."""
        h, w = frame.shape
        y, x = np.mgrid[0:h, 0:w]
        xn = (x - w / 2.0) / max(w / 2.0, 1.0)
        yn = (y - h / 2.0) / max(h / 2.0, 1.0)

        cols = [np.ones_like(xn), xn, yn]
        if order >= 2:
            cols.extend([xn**2, yn**2, xn * yn])
        A = np.column_stack([c.ravel() for c in cols])
        coeffs, _, _, _ = np.linalg.lstsq(A, frame.ravel().astype(np.float64), rcond=None)
        fitted = (A @ coeffs).reshape(h, w).astype(np.float32)
        return (frame.astype(np.float32) - fitted)

    @staticmethod
    def differential_absolute_contrast(
        delta_cube: np.ndarray,
        time_vec: np.ndarray,
        t_ref_idx: int = 1
    ) -> np.ndarray:
        """
        Compute Differential Absolute Contrast (DAC):
        T_ideal(t) = T(t_ref) * sqrt(t_ref / t)
        DAC(t) = ΔT(t) - T_ideal(t)
        Eliminates manual sound-area selection.
        """
        n_frames = delta_cube.shape[0]
        idx = int(np.clip(t_ref_idx, 0, n_frames - 1))
        t_pos = np.maximum(time_vec.astype(np.float32) - float(time_vec[0]), 1e-3)
        t_ref = float(t_pos[idx])
        ref_frame = delta_cube[idx].astype(np.float32)

        dac = np.empty_like(delta_cube, dtype=np.float32)
        for k in range(n_frames):
            scale = np.sqrt(t_ref / float(t_pos[k]))
            dac[k] = delta_cube[k] - ref_frame * scale
        return dac
