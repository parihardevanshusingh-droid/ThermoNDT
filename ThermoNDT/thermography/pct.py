"""
ThermoNDT Signal Processing: Principal Component Thermography (PCT)
Rajic (2002): Unfolds 3D cube into 2D raster matrix, standardizes pixel columns,
and applies SVD to extract Empirical Orthogonal Functions (EOFs).
"""

from dataclasses import dataclass
import numpy as np


@dataclass
class PCTResult:
    eof_images: np.ndarray        # Shape: (n_components, H, W)
    temporal_scores: np.ndarray   # Shape: (N_frames, n_components)
    explained_variance_ratio: np.ndarray
    best_defect_eof: np.ndarray   # 2D EOF2 (typically top defect contrast mode)


class PCTProcessor:
    """Principal Component Thermography using SVD."""

    @staticmethod
    def compute(
        cube: np.ndarray,
        flash_frame_idx: int = 0,
        n_components: int = 6
    ) -> PCTResult:
        n_frames, h, w = cube.shape
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, n_frames - 4)))
        seq = cube[start_idx:].astype(np.float64)
        nt = seq.shape[0]
        k = int(min(n_components, nt, h * w))

        # Matrix A of shape (nt, H*W)
        A = seq.reshape(nt, h * w)
        # Temporal mean-centering per pixel WITHOUT dividing flat sound pixels by near-zero std
        # (prevents blowing up background sensor noise to defect amplitude).
        col_mean = np.mean(A, axis=0, keepdims=True)
        A_centered = A - col_mean
        # Remove global frame-wise baseline shift so EOFs isolate localized defect modes
        row_median = np.median(A_centered, axis=1, keepdims=True)
        A_norm = A_centered - row_median

        # Economic SVD on A_norm (nt x N_pixels, where usually nt << N_pixels)
        U, S, Vt = np.linalg.svd(A_norm, full_matrices=False)

        total_var = float(np.sum(S**2))
        var_ratio = ((S[:k] ** 2) / max(total_var, 1e-12)).astype(np.float32)

        eof_images = Vt[:k].reshape(k, h, w).astype(np.float32)
        temporal_scores = (U[:, :k] * S[:k]).astype(np.float32)

        # Select the highest-contrast defect-bearing EOF (peak robust z-score)
        best_eof = np.zeros((h, w), dtype=np.float32)
        best_score = -1.0
        for idx in range(k):
            dev = np.abs(eof_images[idx] - np.median(eof_images[idx]))
            mad = float(np.median(dev))
            sig = max(1.4826 * mad, 1e-6)
            p995_z = float(np.percentile(dev, 99.5)) / sig
            # Weight by explained variance so tiny pure-noise modes don't win
            score = p995_z * np.sqrt(max(float(var_ratio[idx]), 1e-6))
            if score > best_score:
                best_score = score
                best_eof = dev.astype(np.float32)

        return PCTResult(
            eof_images=eof_images,
            temporal_scores=temporal_scores,
            explained_variance_ratio=var_ratio,
            best_defect_eof=best_eof,
        )
