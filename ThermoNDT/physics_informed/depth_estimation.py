"""
ThermoNDT Physics-Informed Module: Defect Depth Estimation (Separated Module)
Integrates:
  1. Depth-feature extraction (time-to-peak, decay characteristics, PPT phase & slope,
     frequency-dependent response, thermal contrast evolution)
  2. Strict calibration gating: NEVER fabricates depths when material diffusivity or
     calibration data are unavailable -> reports:
       "Depth estimation unavailable: calibration data required."
  3. Physics-based TSR / PPT / optional PINN estimators (when calibrated)
  4. CalibratedDepthModel: trainable regression interface ready for experimentally
     measured step-wedge defect depths (Ridge / RandomForest with JSON/pickle persistence)
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
import json
import pickle
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import StandardScaler

from physics_informed.heat_equation import HeatDiffusionPhysics

DEPTH_UNAVAILABLE_MSG = "Depth estimation unavailable: calibration data required."


@dataclass
class DepthEstimate:
    defect_id: int
    depth_tsr_mm: Optional[float]
    depth_ppt_mm: Optional[float]
    depth_pinn_mm: Optional[float]
    depth_ml_mm: Optional[float]
    estimated_depth_mm: Optional[float]
    uncertainty_mm: Optional[float]
    confidence_score: float
    estimation_basis: str
    validation_status: str
    features: Dict[str, float] = field(default_factory=dict)


class CalibratedDepthModel:
    """
    Trainable defect-depth regressor designed for future calibration using experimentally
    measured defect depths (e.g., flat-bottom-hole step-wedge reference specimens).
    """

    FEATURE_NAMES = [
        "tsr_peak_time_s",
        "contrast_time_to_peak_s",
        "ppt_dominant_freq_hz",
        "ppt_max_phase_rad",
        "ppt_phase_slope",
        "decay_ratio",
        "max_contrast",
        "mean_contrast",
    ]

    def __init__(self, model_type: str = "ridge", random_state: int = 42):
        self.model_type = model_type
        self.scaler = StandardScaler()
        if model_type == "random_forest":
            self.model = RandomForestRegressor(n_estimators=100, random_state=random_state)
        else:
            self.model = Ridge(alpha=1.0)
        self.is_trained = False
        self.training_metadata: Dict[str, Any] = {}

    def _dict_to_row(self, feat_dict: Dict[str, float]) -> np.ndarray:
        return np.array([float(feat_dict.get(k, 0.0)) for k in self.FEATURE_NAMES], dtype=np.float64)

    def fit(self, feature_dicts: List[Dict[str, float]], true_depths_mm: np.ndarray, metadata: Optional[Dict[str, Any]] = None) -> None:
        if len(feature_dicts) < 3:
            raise ValueError("At least 3 experimentally measured reference defects are required to fit depth model.")
        y = np.asarray(true_depths_mm, dtype=np.float64)
        if len(y) != len(feature_dicts):
            raise ValueError("Number of feature dicts must match number of ground-truth depth values.")
        X = np.vstack([self._dict_to_row(fd) for fd in feature_dicts])
        X_s = self.scaler.fit_transform(X)
        self.model.fit(X_s, y)
        self.is_trained = True
        self.training_metadata = dict(metadata or {})
        self.training_metadata["n_samples"] = len(feature_dicts)
        self.training_metadata["model_type"] = self.model_type

    def predict(self, feat_dict: Dict[str, float]) -> float:
        if not self.is_trained:
            raise RuntimeError(DEPTH_UNAVAILABLE_MSG)
        x = self._dict_to_row(feat_dict).reshape(1, -1)
        pred = float(self.model.predict(self.scaler.transform(x))[0])
        return max(0.0, pred)

    def save(self, path: str) -> None:
        payload = {
            "model_type": self.model_type,
            "scaler": self.scaler,
            "model": self.model,
            "is_trained": self.is_trained,
            "feature_names": self.FEATURE_NAMES,
            "training_metadata": self.training_metadata,
        }
        with open(path, "wb") as f:
            pickle.dump(payload, f)

    @classmethod
    def load(cls, path: str) -> "CalibratedDepthModel":
        with open(path, "rb") as f:
            payload = pickle.load(f)
        obj = cls(model_type=payload["model_type"])
        obj.scaler = payload["scaler"]
        obj.model = payload["model"]
        obj.is_trained = bool(payload["is_trained"])
        obj.training_metadata = dict(payload.get("training_metadata", {}))
        return obj


class PhysicsDepthEstimator:
    """
    Separate depth-estimation module.
    Extracts thermal depth features for every defect regardless of calibration status,
    but strictly gates numeric depth reporting on actual material/calibration availability.
    """

    @staticmethod
    def extract_depth_features(
        inst: Dict[str, Any],
        tsr_peak_time_map: Optional[np.ndarray] = None,
        ppt_dom_freq_map: Optional[np.ndarray] = None,
        ppt_phase_map: Optional[np.ndarray] = None,
        ppt_phase_slope_map: Optional[np.ndarray] = None,
        decay_ratio_map: Optional[np.ndarray] = None,
    ) -> Dict[str, float]:
        """Extract physics-meaningful features used by TSR, PPT, and trainable depth models."""
        mask = inst["pixel_mask"]
        feats: Dict[str, float] = {
            "tsr_peak_time_s": float(np.median(tsr_peak_time_map[mask])) if tsr_peak_time_map is not None else 0.0,
            "contrast_time_to_peak_s": float(inst.get("time_to_peak_s", 0.0)),
            "ppt_dominant_freq_hz": float(np.median(ppt_dom_freq_map[mask])) if ppt_dom_freq_map is not None else 0.0,
            "ppt_max_phase_rad": float(np.median(ppt_phase_map[mask])) if ppt_phase_map is not None else 0.0,
            "ppt_phase_slope": float(np.median(ppt_phase_slope_map[mask])) if ppt_phase_slope_map is not None else 0.0,
            "decay_ratio": float(np.median(decay_ratio_map[mask])) if decay_ratio_map is not None else 0.0,
            "max_contrast": float(inst.get("max_contrast", 0.0)),
            "mean_contrast": float(inst.get("mean_contrast", 0.0)),
        }
        return feats

    @classmethod
    def estimate_for_defects(
        cls,
        instances: List[Dict[str, Any]],
        measurements: List[Any],
        tsr_peak_time_map: Optional[np.ndarray],
        ppt_dom_freq_map: Optional[np.ndarray],
        alpha_m2_s: Optional[float],
        observation_time_s: float,
        pinn_diffusivity_map: Optional[np.ndarray] = None,
        ppt_phase_map: Optional[np.ndarray] = None,
        ppt_phase_slope_map: Optional[np.ndarray] = None,
        decay_ratio_map: Optional[np.ndarray] = None,
        trained_model: Optional[CalibratedDepthModel] = None,
        is_calibrated: bool = True,
        min_snr_db: float = 6.0
    ) -> List[DepthEstimate]:
        """
        Estimate depth per defect and populate DefectMeasurement objects.
        Never fabricates depths when material diffusivity or calibration data are unavailable.
        """
        meas_by_id = {m.defect_id: m for m in measurements}
        estimates: List[DepthEstimate] = []

        has_physics_calib = bool(is_calibrated and alpha_m2_s is not None and alpha_m2_s > 0)
        has_ml_calib = bool(trained_model is not None and trained_model.is_trained)

        if not has_physics_calib and not has_ml_calib:
            for inst in instances:
                did = inst["defect_id"]
                meas = meas_by_id.get(did)
                feats = cls.extract_depth_features(
                    inst, tsr_peak_time_map, ppt_dom_freq_map, ppt_phase_map, ppt_phase_slope_map, decay_ratio_map
                )
                est = DepthEstimate(
                    defect_id=did,
                    depth_tsr_mm=None,
                    depth_ppt_mm=None,
                    depth_pinn_mm=None,
                    depth_ml_mm=None,
                    estimated_depth_mm=None,
                    uncertainty_mm=None,
                    confidence_score=0.0,
                    estimation_basis=DEPTH_UNAVAILABLE_MSG,
                    validation_status=DEPTH_UNAVAILABLE_MSG,
                    features=feats,
                )
                if meas:
                    meas.depth_mm = None
                    meas.depth_uncertainty_mm = None
                    meas.depth_method = DEPTH_UNAVAILABLE_MSG
                    meas.depth_status = DEPTH_UNAVAILABLE_MSG
                estimates.append(est)
            return estimates

        max_depth = HeatDiffusionPhysics.max_identifiable_depth_mm(alpha_m2_s, observation_time_s) if has_physics_calib else 50.0

        for inst in instances:
            did = inst["defect_id"]
            mask = inst["pixel_mask"]
            meas = meas_by_id.get(did)
            feats = cls.extract_depth_features(
                inst, tsr_peak_time_map, ppt_dom_freq_map, ppt_phase_map, ppt_phase_slope_map, decay_ratio_map
            )

            snr_val = meas.snr_db if (meas and meas.snr_db is not None) else 0.0
            if snr_val < min_snr_db:
                est = DepthEstimate(
                    defect_id=did,
                    depth_tsr_mm=None,
                    depth_ppt_mm=None,
                    depth_pinn_mm=None,
                    depth_ml_mm=None,
                    estimated_depth_mm=None,
                    uncertainty_mm=None,
                    confidence_score=0.1,
                    estimation_basis="Insufficient Thermal Contrast / Unidentifiable",
                    validation_status="Cannot Reliably Estimate from Available Data",
                    features=feats,
                )
                if meas:
                    meas.depth_mm = None
                    meas.depth_uncertainty_mm = None
                    meas.depth_method = est.estimation_basis
                    meas.depth_status = est.validation_status
                estimates.append(est)
                continue

            z_tsr = None
            z_ppt = None
            z_pinn = None
            z_ml = None
            candidates: List[float] = []

            if has_physics_calib:
                t_peak = feats["tsr_peak_time_s"]
                if t_peak > 0:
                    z_tsr = HeatDiffusionPhysics.tsr_peak_time_to_depth_mm(t_peak, alpha_m2_s)
                    if 0.05 <= z_tsr <= max_depth * 2.0:
                        candidates.append(z_tsr)

                f_dom = feats["ppt_dominant_freq_hz"]
                if f_dom > 0:
                    z_ppt = HeatDiffusionPhysics.ppt_blind_freq_to_depth_mm(f_dom, alpha_m2_s)
                    if 0.05 <= z_ppt <= max_depth * 2.0:
                        candidates.append(z_ppt)

                if pinn_diffusivity_map is not None and t_peak > 0:
                    rel_alpha = float(np.median(pinn_diffusivity_map[mask]))
                    alpha_eff = alpha_m2_s * float(np.clip(rel_alpha, 0.2, 2.0))
                    z_pinn = HeatDiffusionPhysics.tsr_peak_time_to_depth_mm(t_peak, alpha_eff)
                    if 0.05 <= z_pinn <= max_depth * 2.0:
                        candidates.append(z_pinn)

            if has_ml_calib:
                z_ml = trained_model.predict(feats)
                candidates.append(z_ml)

            if not candidates:
                est = DepthEstimate(
                    defect_id=did,
                    depth_tsr_mm=round(z_tsr, 3) if z_tsr is not None else None,
                    depth_ppt_mm=round(z_ppt, 3) if z_ppt is not None else None,
                    depth_pinn_mm=round(z_pinn, 3) if z_pinn is not None else None,
                    depth_ml_mm=round(z_ml, 3) if z_ml is not None else None,
                    estimated_depth_mm=None,
                    uncertainty_mm=None,
                    confidence_score=0.1,
                    estimation_basis="Outside Identifiable Diffusion Window",
                    validation_status="Depth estimation unavailable: calibration data required.",
                    features=feats,
                )
                if meas:
                    meas.depth_mm = None
                    meas.depth_uncertainty_mm = None
                    meas.depth_method = est.estimation_basis
                    meas.depth_status = est.validation_status
                estimates.append(est)
                continue

            if has_ml_calib and z_ml is not None:
                z_est = float(z_ml)
                unc = float(max(0.10 * z_est, 0.08))
                basis = "Trained Experimental Calibration Model"
                status = "Calibrated Model Estimate (Verify on Independent Reference)"
            else:
                z_est = float(np.median(candidates))
                spread = float(np.std(candidates)) if len(candidates) > 1 else 0.20 * z_est
                unc = float(max(spread, 0.12 * z_est, 0.08))
                basis = "PINN + TSR/PPT Physics Ensemble" if z_pinn is not None else "Physics Estimate (TSR + PPT Diffusion)"
                status = "Physics-Based Estimate (Requires Reference Step-Wedge Validation)"

            # 3D lateral diffusion warning for deep narrow defects
            aspect_penalty = 0.0
            if meas and meas.equivalent_diameter_mm and z_est > 0:
                if (meas.equivalent_diameter_mm / z_est) < 2.0:
                    aspect_penalty = 0.20
                    unc *= 1.35

            conf = float(np.clip(0.45 + 0.025 * min(snr_val, 18.0) - aspect_penalty, 0.15, 0.90))
            est = DepthEstimate(
                defect_id=did,
                depth_tsr_mm=round(z_tsr, 3) if z_tsr is not None else None,
                depth_ppt_mm=round(z_ppt, 3) if z_ppt is not None else None,
                depth_pinn_mm=round(z_pinn, 3) if z_pinn is not None else None,
                depth_ml_mm=round(z_ml, 3) if z_ml is not None else None,
                estimated_depth_mm=round(z_est, 3),
                uncertainty_mm=round(unc, 3),
                confidence_score=round(conf, 2),
                estimation_basis=basis,
                validation_status=status,
                features=feats,
            )

            if meas:
                meas.depth_mm = est.estimated_depth_mm
                meas.depth_uncertainty_mm = est.uncertainty_mm
                meas.depth_method = basis
                meas.depth_status = status
                # Keep detector's confidence score (don't overwrite it silently with depth conf)
            estimates.append(est)

        return estimates
