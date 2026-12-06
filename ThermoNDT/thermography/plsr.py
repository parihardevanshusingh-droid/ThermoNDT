"""
ThermoNDT Signal Processing: Partial Least-Squares Regression (PLSR)
Lopez et al. (2014): Regresses unfolded thermal predictor X against time matrix Y,
isolating non-uniform heating in Component 1 and extracting defect contrast in Component 2+.
"""

from dataclasses import dataclass
import numpy as np
from sklearn.cross_decomposition import PLSRegression


@dataclass
class PLSRResult:
    component_images: np.ndarray   # Shape: (n_components, H, W)
    defect_contrast_map: np.ndarray  # Zero-reference anomaly map from Component 2 (H, W)


class PLSRProcessor:
    """Partial Least-Squares Regression for pulsed thermography."""

    @staticmethod
    def compute(
        cube: np.ndarray,
        time_vec: np.ndarray,
        flash_frame_idx: int = 0,
        n_components: int = 4
    ) -> PLSRResult:
        nt, h, w = cube.shape
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, nt - 4)))
        seq = cube[start_idx:].astype(np.float32)
        t_sub = time_vec[start_idx:].astype(np.float32)
        t_norm = (t_sub - t_sub[0]) / max(float(t_sub[-1] - t_sub[0]), 1e-4)

        n_cool = seq.shape[0]
        k = int(min(n_components, n_cool - 1, 5))

        # X: (n_cool, H*W), Y: polynomial time predictors (n_cool, 2)
        X = seq.reshape(n_cool, h * w)
        X_centered = X - np.mean(X, axis=0, keepdims=True)
        Y = np.column_stack([t_norm, np.sqrt(np.maximum(t_norm, 1e-4))])

        pls = PLSRegression(n_components=k, scale=False)
        pls.fit(X_centered, Y)

        # Spatial loadings / weights of shape (H*W, k) -> transpose to (k, H, W)
        loadings = pls.x_loadings_.T.reshape(k, h, w).astype(np.float32)
        comp_idx = 1 if k > 1 else 0
        comp_map = loadings[comp_idx]
        defect_contrast_map = np.abs(comp_map - np.median(comp_map)).astype(np.float32)

        return PLSRResult(
            component_images=loadings,
            defect_contrast_map=defect_contrast_map,
        )
