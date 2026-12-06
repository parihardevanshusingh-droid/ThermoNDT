"""
ThermoNDT Physics-Informed Module: Governing Heat Diffusion Equations
Provides analytical 1D Dirac-delta solution, thermal diffusion length,
blind depth limits, and 3D reflection bounds.
"""

import numpy as np


class HeatDiffusionPhysics:
    """Analytical transient heat conduction models for pulsed thermography."""

    @staticmethod
    def semi_infinite_dirac_surface(time_s: np.ndarray, q_j_m2: float, effusivity: float) -> np.ndarray:
        """1D semi-infinite Dirac delta surface cooling: ΔT(0, t) = Q / (e * sqrt(pi * t))."""
        t_pos = np.maximum(time_s.astype(np.float64), 1e-4)
        return (q_j_m2 / (max(effusivity, 1e-3) * np.sqrt(np.pi * t_pos))).astype(np.float32)

    @staticmethod
    def max_identifiable_depth_mm(alpha_m2_s: float, observation_time_s: float) -> float:
        """
        Maximum thermal penetration / diffusion depth over observation window:
        z_max ≈ sqrt(alpha * t_obs) (converted to mm).
        """
        z_m = float(np.sqrt(max(alpha_m2_s, 1e-9) * max(observation_time_s, 1e-3)))
        return z_m * 1000.0

    @staticmethod
    def tsr_peak_time_to_depth_mm(t_peak_s: float, alpha_m2_s: float) -> float:
        """
        Shepard TSR analytical relationship:
        Peak 2nd derivative time occurs near t_peak ≈ z^2 / (pi * alpha)  =>  z = sqrt(pi * alpha * t_peak).
        """
        if t_peak_s <= 0 or alpha_m2_s <= 0:
            return 0.0
        z_m = np.sqrt(np.pi * alpha_m2_s * t_peak_s)
        return float(z_m * 1000.0)

    @staticmethod
    def ppt_blind_freq_to_depth_mm(f_blind_hz: float, alpha_m2_s: float, c_ppt: float = 1.82) -> float:
        """
        Maldague / Ibarra-Castanedo PPT depth relationship:
        z = C_PPT * sqrt(alpha / (pi * f_b)), with classical C_PPT ≈ 1.82.
        """
        if f_blind_hz <= 0 or alpha_m2_s <= 0:
            return 0.0
        z_m = c_ppt * np.sqrt(alpha_m2_s / (np.pi * f_blind_hz))
        return float(z_m * 1000.0)
