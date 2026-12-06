"""
ThermoNDT Machine Learning: Defect Classification
Configurable supervised classification (Random Forest, SVM) with strict honesty:
If no labeled model is trained, defaults to 'Unknown Thermal Anomaly' instead of inventing defect classes.
"""

from typing import List, Dict, Any, Optional, Tuple
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.svm import SVC
from sklearn.preprocessing import StandardScaler


DEFAULT_DEFECT_CATEGORIES = [
    "Delamination",
    "Void",
    "Crack",
    "Disbond",
    "Inclusion",
    "Porosity",
    "Subsurface Defect",
    "Unknown Thermal Anomaly",
]


class DefectClassifier:
    """Supervised defect classifier supporting Random Forest and RBF SVM."""

    def __init__(self, model_type: str = "random_forest", categories: Optional[List[str]] = None, random_state: int = 42):
        self.model_type = model_type
        self.categories = categories or DEFAULT_DEFECT_CATEGORIES
        self.random_state = random_state
        self.scaler = StandardScaler()
        self.is_trained = False

        if model_type == "svm":
            self.model = SVC(kernel="rbf", probability=True, class_weight="balanced", random_state=random_state)
        else:
            self.model = RandomForestClassifier(n_estimators=100, class_weight="balanced", random_state=random_state)

    def fit(self, X: np.ndarray, y: np.ndarray) -> None:
        """Train classifier on labeled defect feature vectors."""
        if len(np.unique(y)) < 2:
            raise ValueError("Training requires at least 2 distinct class labels.")
        X_scaled = self.scaler.fit_transform(X)
        self.model.fit(X_scaled, y)
        self.is_trained = True

    def predict(self, X: np.ndarray, confidence_threshold: float = 0.50) -> List[Dict[str, Any]]:
        """
        Classify defects. When model is untrained or confidence < threshold,
        assigns 'Unknown Thermal Anomaly'.
        """
        n_samples = X.shape[0]
        if not self.is_trained:
            return [
                {
                    "predicted_class": "Unknown Thermal Anomaly",
                    "confidence": 0.0,
                    "probabilities": {},
                    "is_validated_label": False,
                }
                for _ in range(n_samples)
            ]

        X_scaled = self.scaler.transform(X)
        probs = self.model.predict_proba(X_scaled)
        classes = list(self.model.classes_)

        outputs = []
        for i in range(n_samples):
            best_idx = int(np.argmax(probs[i]))
            conf = float(probs[i, best_idx])
            raw_label = str(classes[best_idx])
            label = raw_label if conf >= confidence_threshold else "Unknown Thermal Anomaly"
            outputs.append({
                "predicted_class": label,
                "confidence": conf,
                "probabilities": {str(c): float(p) for c, p in zip(classes, probs[i])},
                "is_validated_label": conf >= confidence_threshold,
            })
        return outputs
