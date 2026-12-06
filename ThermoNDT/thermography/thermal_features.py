"""
ThermoNDT Signal Processing: Higher-Order Statistics (HOS) & Thermal Features
Madruga et al. (2010): Skewness, Kurtosis, SNR, Max Thermal Contrast, and Initial Rising Slope.
"""

from typing import Dict
import numpy as np
from scipy.stats import skew, kurtosis


class ThermalFeatureExtractor:
    """Extracts per-pixel spatiotemporal thermal descriptors for statistics & ML."""

    @staticmethod
    def compute_hos_maps(cube: np.ndarray, flash_frame_idx: int = 0) -> Dict[str, np.ndarray]:
        """Compute temporal Skewness and Kurtosis 2D maps per pixel."""
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, cube.shape[0] - 4)))
        seq = cube[start_idx:].astype(np.float32)

        skew_map = skew(seq, axis=0, bias=False)
        kurt_map = kurtosis(seq, axis=0, bias=False)

        # Sound areas follow steep t^-0.5 decay (higher skewness); anomalies suppress skewness
        skew_dev = np.abs(skew_map - np.nanmedian(skew_map))
        kurt_dev = np.abs(kurt_map - np.nanmedian(kurt_map))

        return {
            "skewness": np.nan_to_num(skew_map, nan=0.0).astype(np.float32),
            "kurtosis": np.nan_to_num(kurt_map, nan=0.0).astype(np.float32),
            "skewness_deviation": np.nan_to_num(skew_dev, nan=0.0).astype(np.float32),
            "kurtosis_deviation": np.nan_to_num(kurt_dev, nan=0.0).astype(np.float32),
        }

    @staticmethod
    def compute_snr(signal_map: np.ndarray, defect_mask: np.ndarray) -> float:
        """Compute SNR_dB = 20 * log10(|mu_defect - mu_sound| / sigma_sound)."""
        if not defect_mask.any() or (~defect_mask).sum() < 2:
            return 0.0
        mu_d = float(np.mean(signal_map[defect_mask]))
        mu_s = float(np.mean(signal_map[~defect_mask]))
        sd_s = float(np.std(signal_map[~defect_mask]))
        return float(20.0 * np.log10(max(abs(mu_d - mu_s), 1e-8) / max(sd_s, 1e-8)))

    @staticmethod
    def extract_pixel_feature_matrix(
        delta_cube: np.ndarray,
        tsr_coeffs: np.ndarray,
        ppt_phase_map: np.ndarray,
        pct_eof_map: np.ndarray,
        flash_frame_idx: int = 0
    ) -> np.ndarray:
        """
        Build a tabular feature matrix (N_pixels x N_features) combining:
          - TSR polynomial coefficients (a0..aN)
          - PPT max phase contrast
          - PCT EOF contrast
          - HOS skewness & kurtosis
          - Max thermal contrast & temporal mean
        """
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, delta_cube.shape[0] - 4)))
        seq = delta_cube[start_idx:]
        _, h, w = seq.shape

        # Sound baseline estimated per frame by spatial median (automatic zero-ref)
        sound_curve = np.median(seq, axis=(1, 2), keepdims=True)
        contrast_cube = seq - sound_curve

        max_contrast = np.max(contrast_cube, axis=0).ravel()
        time_to_peak = np.argmax(contrast_cube, axis=0).ravel().astype(np.float32)
        mean_temp = np.mean(seq, axis=0).ravel()
        std_temp = np.std(seq, axis=0).ravel()

        hos = ThermalFeatureExtractor.compute_hos_maps(delta_cube, flash_frame_idx)
        skew_flat = hos["skewness"].ravel()
        kurt_flat = hos["kurtosis"].ravel()

        tsr_flat = tsr_coeffs.reshape(tsr_coeffs.shape[0], h * w).T  # (H*W, n_coeffs)
        ppt_flat = ppt_phase_map.ravel()
        pct_flat = pct_eof_map.ravel()

        features = np.column_stack([
            tsr_flat,
            ppt_flat,
            pct_flat,
            max_contrast,
            time_to_peak,
            mean_temp,
            std_temp,
            skew_flat,
            kurt_flat,
        ]).astype(np.float32)
        return np.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0)
