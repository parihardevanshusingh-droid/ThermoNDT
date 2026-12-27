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
            bg = cv2.GaussianBlur(f, (ksize, ksize), sigmaX=sigma, borderType=cv2.BORDER_REPLICATE)
            out[t] = f - bg
        return out

    @staticmethod
    def polynomial_surface_detrend_cube(
        cube: np.ndarray,
        order: int = 2,
        n_iter: int = 2,
        clip_sigma: float = 2.5,
        max_fit_samples: int = 12000
    ) -> tuple:
        """
        Robustly remove smooth non-uniform heating illumination per frame by fitting a 2D
        polynomial surface using iteratively clipped least squares on sound-material pixels.
        Unlike large-kernel Gaussian blur, this avoids defect ringing halos and border artefacts.
        Returns (detrended_cube, background_surface_cube).
        """
        nt, h, w = cube.shape
        y_full, x_full = np.mgrid[0:h, 0:w]
        xn = (x_full - (w - 1) / 2.0) / max((w - 1) / 2.0, 1.0)
        yn = (y_full - (h - 1) / 2.0) / max((h - 1) / 2.0, 1.0)

        def _design_cols(xv: np.ndarray, yv: np.ndarray) -> np.ndarray:
            cols = [np.ones_like(xv), xv, yv]
            if order >= 2:
                cols.extend([xv * xv, yv * yv, xv * yv])
            if order >= 3:
                cols.extend([xv ** 3, (xv ** 2) * yv, xv * (yv ** 2), yv ** 3])
            return np.column_stack(cols).astype(np.float64)

        A_full = _design_cols(xn.ravel(), yn.ravel())
        # Subsample evenly on large frames for speed while keeping full-resolution evaluation
        n_px = h * w
        if n_px > max_fit_samples:
            step = max(1, int(np.sqrt(n_px / max_fit_samples)))
            sub_idx = np.zeros((h, w), dtype=bool)
            sub_idx[::step, ::step] = True
            fit_mask_flat = sub_idx.ravel()
        else:
            fit_mask_flat = np.ones(n_px, dtype=bool)

        A_sub = A_full[fit_mask_flat]
        detrended = np.empty_like(cube, dtype=np.float32)
        bg_cube = np.empty_like(cube, dtype=np.float32)

        for t in range(nt):
            y_all = cube[t].ravel().astype(np.float64)
            y_sub = y_all[fit_mask_flat]
            inliers = np.isfinite(y_sub)
            if inliers.sum() < A_sub.shape[1] + 4:
                bg_cube[t] = float(np.nanmedian(y_all)) if np.isfinite(y_all).any() else 0.0
                detrended[t] = cube[t] - bg_cube[t]
                continue

            coeffs = np.linalg.lstsq(A_sub[inliers], y_sub[inliers], rcond=None)[0]
            for _ in range(n_iter):
                resid = y_sub - (A_sub @ coeffs)
                valid_r = resid[inliers]
                med_r = float(np.median(valid_r))
                mad_r = float(np.median(np.abs(valid_r - med_r)))
                sig_r = max(1.4826 * mad_r, 1e-6)
                # Asymmetric clipping rejects hot defects (positive outliers) and cold dead regions
                new_inliers = np.isfinite(y_sub) & (np.abs(resid - med_r) <= clip_sigma * sig_r)
                if new_inliers.sum() < A_sub.shape[1] + 4:
                    break
                inliers = new_inliers
                coeffs = np.linalg.lstsq(A_sub[inliers], y_sub[inliers], rcond=None)[0]

            bg_flat = (A_full @ coeffs).astype(np.float32)
            bg_frame = bg_flat.reshape(h, w)
            bg_cube[t] = bg_frame
            detrended[t] = cube[t].astype(np.float32) - bg_frame

        return detrended, bg_cube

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
