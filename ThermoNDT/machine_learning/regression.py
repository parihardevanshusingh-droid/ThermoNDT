"""
ThermoNDT Machine Learning: Regression-Based Depth Estimation
Supports Random Forest Regressor, Gradient Boosting Regressor, and MLP Regressor.
"""

from typing import Tuple, Optional
import numpy as np
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler


class DepthRegressor:
    """Data-driven depth regression model when experimentally calibrated samples exist."""

    def __init__(self, model_type: str = "random_forest", random_state: int = 42):
        self.model_type = model_type
        self.scaler = StandardScaler()
        self.is_trained = False

        if model_type == "gradient_boosting":
            self.model = GradientBoostingRegressor(n_estimators=100, random_state=random_state)
        elif model_type == "mlp":
            self.model = MLPRegressor(hidden_layer_sizes=(64, 32, 16), max_iter=500, random_state=random_state)
        else:
            self.model = RandomForestRegressor(n_estimators=100, random_state=random_state)

    def fit(self, X: np.ndarray, y_depth_mm: np.ndarray) -> None:
        X_scaled = self.scaler.fit_transform(X)
        self.model.fit(X_scaled, y_depth_mm)
        self.is_trained = True

    def predict_with_uncertainty(self, X: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Predict depth and uncertainty (std across trees if Random Forest)."""
        if not self.is_trained:
            raise RuntimeError("DepthRegressor must be trained on calibrated specimens before prediction.")
        X_scaled = self.scaler.transform(X)
        if self.model_type == "random_forest":
            tree_preds = np.array([tree.predict(X_scaled) for tree in self.model.estimators_])
            mean_pred = np.mean(tree_preds, axis=0)
            std_pred = np.std(tree_preds, axis=0)
            return mean_pred, std_pred
        pred = self.model.predict(X_scaled)
        return pred, np.full_like(pred, np.nan)
