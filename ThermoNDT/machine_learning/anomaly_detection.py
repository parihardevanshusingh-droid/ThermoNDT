"""
ThermoNDT Machine Learning: Unsupervised Anomaly Detection
Supports Isolation Forest, K-Means Clustering, and Gaussian Mixture Models (GMM).
Operates without ground-truth defect labels.
"""

from typing import Tuple
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.cluster import KMeans
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler


class UnsupervisedAnomalyDetector:
    """Unsupervised anomaly detection over pixel spatiotemporal feature vectors."""

    @staticmethod
    def detect_isolation_forest(
        feature_matrix: np.ndarray,
        image_shape: Tuple[int, int],
        contamination: float = 0.05,
        random_state: int = 42
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Detect thermal anomalies using Isolation Forest.
        Returns (binary_anomaly_mask (H, W), anomaly_score_map (H, W) where higher = more anomalous).
        """
        h, w = image_shape
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(feature_matrix)

        iso = IsolationForest(
            n_estimators=100,
            contamination=float(np.clip(contamination, 0.005, 0.35)),
            random_state=random_state,
            n_jobs=-1
        )
        preds = iso.fit_predict(X_scaled)  # -1 = anomaly, 1 = normal
        # decision_function: negative = anomaly; negate so higher = more anomalous
        scores = -iso.decision_function(X_scaled)

        mask = (preds == -1).reshape(h, w)
        score_map = scores.reshape(h, w).astype(np.float32)
        return mask, score_map

    @staticmethod
    def detect_kmeans(
        feature_matrix: np.ndarray,
        image_shape: Tuple[int, int],
        n_clusters: int = 3,
        random_state: int = 42
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Segment image via K-Means clustering; selects the smallest cluster
        deviating from the majority background as candidate anomaly region.
        """
        h, w = image_shape
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(feature_matrix)

        km = KMeans(n_clusters=n_clusters, random_state=random_state, n_init="auto")
        labels = km.fit_predict(X_scaled)
        # Majority cluster assumed to be sound background
        counts = np.bincount(labels)
        bg_label = int(np.argmax(counts))
        bg_center = km.cluster_centers_[bg_label]

        # Distance from background centroid in standardized feature space
        dists = np.linalg.norm(X_scaled - bg_center, axis=1).reshape(h, w).astype(np.float32)
        # Minority cluster furthest from background
        cluster_dists = [np.linalg.norm(km.cluster_centers_[c] - bg_center) if c != bg_label else -1.0 for c in range(n_clusters)]
        anom_cluster = int(np.argmax(cluster_dists))
        mask = (labels == anom_cluster).reshape(h, w)
        return mask, dists

    @staticmethod
    def detect_gmm(
        feature_matrix: np.ndarray,
        image_shape: Tuple[int, int],
        n_components: int = 2,
        percentile_cutoff: float = 95.0,
        random_state: int = 42
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Gaussian Mixture Model density-based anomaly scoring (-log probability)."""
        h, w = image_shape
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(feature_matrix)

        gmm = GaussianMixture(n_components=n_components, covariance_type="diag", random_state=random_state)
        gmm.fit(X_scaled)
        neg_log_prob = (-gmm.score_samples(X_scaled)).reshape(h, w).astype(np.float32)
        thresh = float(np.percentile(neg_log_prob, percentile_cutoff))
        mask = neg_log_prob > thresh
        return mask, neg_log_prob
