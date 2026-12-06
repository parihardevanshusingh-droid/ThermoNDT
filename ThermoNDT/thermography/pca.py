"""
ThermoNDT Signal Processing: Standard PCA Wrapper
"""

from typing import Tuple
import numpy as np
from sklearn.decomposition import PCA


class PCAProcessor:
    """Principal Component Analysis across pixel thermal histories."""

    @staticmethod
    def compute(cube: np.ndarray, n_components: int = 5) -> Tuple[np.ndarray, np.ndarray]:
        """Returns (component_images (K, H, W), explained_variance_ratio)."""
        nt, h, w = cube.shape
        k = int(min(n_components, nt, h * w))
        # Treat pixels as samples and time frames as features: (H*W, nt)
        X = cube.reshape(nt, h * w).T.astype(np.float32)
        X = X - np.mean(X, axis=0, keepdims=True)
        pca = PCA(n_components=k, random_state=42)
        scores = pca.fit_transform(X)  # (H*W, k)
        comp_imgs = scores.T.reshape(k, h, w).astype(np.float32)
        return comp_imgs, pca.explained_variance_ratio_.astype(np.float32)
