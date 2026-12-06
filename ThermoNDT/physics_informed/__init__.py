"""ThermoNDT Physics-Informed Deep Learning & Depth Estimation Module."""
from physics_informed.heat_equation import HeatDiffusionPhysics
from physics_informed.physics_loss import HeatEquationPINNLoss
from physics_informed.pinn_model import ThermalPINN, PINNInversionResult
from physics_informed.depth_estimation import PhysicsDepthEstimator, DepthEstimate

__all__ = [
    "HeatDiffusionPhysics",
    "HeatEquationPINNLoss",
    "ThermalPINN",
    "PINNInversionResult",
    "PhysicsDepthEstimator",
    "DepthEstimate",
]
