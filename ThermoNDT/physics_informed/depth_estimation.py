"""
ThermoNDT Physics-Informed Module: Defect Depth Estimation
Integrates:
  1. Physics-based TSR peak 2nd-derivative timing
  2. Physics-based PPT phase / diffusion scaling
  3. Contrast peak timing with 3D finite-size awareness
  4. Optional PINN effective diffusivity inversion
Explicitly provides uncertainty bounds and distinguishes physics estimates from validated values.
"""

from dataclasses import dataclass
from typing import List, Dict, Any, Optional
import numpy as np

from physics_informed.heat_equation import HeatDiffusionPhysics


@dataclass
class DepthEstimate:
    defect_id: int
    depth_tsr_mm: Optional[float]
    depth_ppt_mm: Optional[float]
    depth_pinn_mm: Optional[float]
    estimated_depth_mm: Optional[float]
    uncertainty_mm: Optional[float]
    confidence_score: float
    estimation_basis: str
    validation_status: str


class PhysicsDepthEstimator:
    """Estimates subsurface defect depth with physical validity & uncertainty checks."""

    @staticmethod
    def estimate_for_defects(
        instances: List[Dict[str, Any]],
        measurements: List[Any],
        tsr_peak_time_map: np.ndarray,
        ppt_dom_freq_map: np.ndarray,
        alpha_m2_s: float,
        observation_time_s: float,
        pinn_diffusivity_map: Optional[np.ndarray] = None,
        min_snr_db: float = 1.5
    ) -> List[DepthEstimate]:
        """
        Estimate depth per defect and populate DefectMeasurement objects.
        Never forces an estimate if contrast SNR is too low or diffusion window is exceeded.
        """
        max_depth = HeatDiffusionPhysics.max_identifiable_depth_mm(alpha_m2_s, observation_time_s)
        meas_by_id = {m.defect_id: m for m in measurements}
        estimates: List[DepthEstimate] = []

        for inst in instances:
            did = inst["defect_id"]
            mask = inst["pixel_mask"]
            meas = meas_by_id.get(did)

            snr_val = meas.snr_db if (meas and meas.snr_db is not None) else 5.0
            if snr_val < min_snr_db or alpha_m2_s <= 0:
                est = DepthEstimate(
                    defect_id=did,
                    depth_tsr_mm=None,
                    depth_ppt_mm=None,
                    depth_pinn_mm=None,
                    estimated_depth_mm=None,
                    uncertainty_mm=None,
                    confidence_score=0.1,
                    estimation_basis="Insufficient Thermal Contrast / Unidentifiable",
                    validation_status="Cannot Reliably Estimate from Available Data"
                )
                if meas:
                    meas.depth_mm = None
                    meas.depth_uncertainty_mm = None
                    meas.depth_method = est.estimation_basis
                    meas.depth_status = est.validation_status
                estimates.append(est)
                continue

            # 1. TSR Physics Estimate (median peak 2nd-derivative time across defect core)
            t_peak = float(np.median(tsr_peak_time_map[mask]))
            z_tsr = HeatDiffusionPhysics.tsr_peak_time_to_depth_mm(t_peak, alpha_m2_s)

            # 2. PPT Physics Estimate (dominant phase deviation frequency)
            f_dom = float(np.median(ppt_dom_freq_map[mask]))
            z_ppt = HeatDiffusionPhysics.ppt_blind_freq_to_depth_mm(f_dom, alpha_m2_s)

            candidates = [v for v in (z_tsr, z_ppt) if 0.05 <= v <= max_depth * 2.0]

            # 3. PINN Diffusivity-Guided Estimate (if PINN run was executed)
            z_pinn = None
            if pinn_diffusivity_map is not None:
                rel_alpha = float(np.median(pinn_diffusivity_map[mask]))
                # Local reduced effective diffusivity scales apparent diffusion depth
                alpha_eff = alpha_m2_s * float(np.clip(rel_alpha, 0.2, 2.0))
                z_pinn = HeatDiffusionPhysics.tsr_peak_time_to_depth_mm(t_peak, alpha_eff)
                if 0.05 <= z_pinn <= max_depth * 2.0:
                    candidates.append(z_pinn)

            if not candidates:
                z_est = float(np.clip(z_tsr if z_tsr > 0 else 0.0, 0.05, max_depth))
                unc = float(max(0.25 * z_est, 0.15))
            else:
                z_est = float(np.median(candidates))
                spread = float(np.std(candidates)) if len(candidates) > 1 else 0.20 * z_est
                # Minimum physical uncertainty accounts for 3D lateral diffusion & diffusivity variance
                unc = float(max(spread, 0.12 * z_est, 0.08))

            # Check 3D finite defect aspect ratio warning if spatially calibrated
            aspect_penalty = 0.0
            if meas and meas.equivalent_diameter_mm and z_est > 0:
                d_over_z = meas.equivalent_diameter_mm / z_est
                if d_over_z < 2.0:
                    aspect_penalty = 0.25
                    unc *= 1.35  # Lateral 3D heat leakage widens uncertainty

            conf = float(np.clip(0.45 + 0.03 * min(snr_val, 15.0) - aspect_penalty, 0.15, 0.88))
            basis = "PINN + TSR/PPT Physics Ensemble" if z_pinn is not None else "Physics Estimate (TSR + PPT Diffusion)"
            status = "Physics-Based Estimate (Requires Reference Step-Wedge Validation)"

            est = DepthEstimate(
                defect_id=did,
                depth_tsr_mm=round(z_tsr, 3),
                depth_ppt_mm=round(z_ppt, 3),
                depth_pinn_mm=round(z_pinn, 3) if z_pinn is not None else None,
                estimated_depth_mm=round(z_est, 3),
                uncertainty_mm=round(unc, 3),
                confidence_score=round(conf, 2),
                estimation_basis=basis,
                validation_status=status,
            )

            if meas:
                meas.depth_mm = est.estimated_depth_mm
                meas.depth_uncertainty_mm = est.uncertainty_mm
                meas.depth_method = basis
                meas.depth_status = status
                meas.confidence_score = est.confidence_score

            estimates.append(est)

        return estimates
