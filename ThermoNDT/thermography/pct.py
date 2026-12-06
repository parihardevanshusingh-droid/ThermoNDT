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
        # Standardize across time (zero mean, unit variance per column or per frame)
        col_mean = np.mean(A, axis=0, keepdims=True)
        col_std = np.std(A, axis=0, keepdims=True)
        A_norm = (A - col_mean) / np.maximum(col_std, 1e-6)

        # Economic SVD on A_norm (nt x N_pixels, where usually nt << N_pixels)
        # Using SVD of A_norm^T or thin SVD of A_norm directly
        U, S, Vt = np.linalg.svd(A_norm, full_matrices=False)

        total_var = float(np.sum(S**2))
        var_ratio = ((S[:k] ** 2) / max(total_var, 1e-12)).astype(np.float32)

        eof_images = Vt[:k].reshape(k, h, w).astype(np.float32)
        temporal_scores = (U[:, :k] * S[:k]).astype(np.float32)

        # EOF0 (index 0) captures global cooling/illumination; EOF1 (index 1) typically highlights defects
        best_idx = 1 if k > 1 else 0
        best_eof = np.abs(eof_images[best_idx] - np.median(eof_images[best_idx])).astype(np.float32)

        return PCTResult(
            eof_images=eof_images,
            temporal_scores=temporal_scores,
            explained_variance_ratio=var_ratio,
            best_defect_eof=best_eof,
        )
