"""
ThermoNDT Physics-Informed Neural Network (PINN) Model
Learns a continuous differentiable temperature field T(x, y, t) and spatial effective
thermal diffusivity perturbation alpha_eff(x, y) directly from experimental IR sequences.
"""

from dataclasses import dataclass
from typing import Dict, List
import numpy as np
import torch
import torch.nn as nn

from physics_informed.physics_loss import HeatEquationPINNLoss


@dataclass
class PINNInversionResult:
    reconstructed_temp_map: np.ndarray  # (H, W) at peak observation time
    pde_residual_map: np.ndarray        # (H, W) anomaly indicator |dT/dt - alpha*lap(T)|
    effective_diffusivity_map: np.ndarray  # (H, W) relative diffusivity factor (1.0 = bulk sound)
    loss_history: List[Dict[str, float]]
    final_metrics: Dict[str, float]


class ThermalPINN(nn.Module):
    """
    Coordinate MLP with Swish/SiLU activations outputting:
      - T_norm(x, y, t): Normalized surface temperature evolution
      - alpha_rel(x, y): Spatial thermal diffusivity multiplier (subsurface defects alter local heat transfer)
    """

    def __init__(self, hidden_dim: int = 48, num_layers: int = 4, alpha_nominal: float = 0.05):
        super().__init__()
        self.alpha_nominal = alpha_nominal

        layers_t: List[nn.Module] = [nn.Linear(3, hidden_dim), nn.SiLU()]
        for _ in range(num_layers - 1):
            layers_t.extend([nn.Linear(hidden_dim, hidden_dim), nn.SiLU()])
        layers_t.append(nn.Linear(hidden_dim, 1))
        self.temp_net = nn.Sequential(*layers_t)

        # Spatial diffusivity network taking (x, y) only
        self.alpha_net = nn.Sequential(
            nn.Linear(2, 32),
            nn.SiLU(),
            nn.Linear(32, 32),
            nn.SiLU(),
            nn.Linear(32, 1),
            nn.Sigmoid(),  # Bounded multiplier in (0, 2 * alpha_nominal)
        )

    def forward(self, coords: torch.Tensor):
        t_pred = self.temp_net(coords)
        alpha_pred = 2.0 * self.alpha_nominal * self.alpha_net(coords[:, :2])
        return t_pred, alpha_pred

    @staticmethod
    def fit_sequence(
        delta_cube: np.ndarray,
        time_vec: np.ndarray,
        flash_frame_idx: int = 0,
        alpha_physical: float = 4.4e-7,
        pixel_pitch_mm: float = 0.5,
        epochs: int = 80,
        num_collocation: int = 2048
    ) -> PINNInversionResult:
        """
        Train PINN unsupervised directly on the uploaded sequence (cooling phase)
        to reconstruct temperature, invert local diffusivity shifts, and map PDE residuals.
        """
        torch.manual_seed(42)
        np.random.seed(42)

        start_idx = int(np.clip(flash_frame_idx, 0, max(0, delta_cube.shape[0] - 5)))
        seq = delta_cube[start_idx:].astype(np.float32)
        t_cool = time_vec[start_idx:].astype(np.float32)
        t_cool = t_cool - t_cool[0]

        nt, h, w = seq.shape
        # Normalize temperature to [0, 1] scale for stable PINN gradients
        t_scale = max(float(np.percentile(np.abs(seq), 99.0)), 1e-4)
        seq_norm = (seq / t_scale).astype(np.float32)

        # Build coordinate grid normalized to [-1, 1] for (x, y) and [0, 1] for t
        xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)
        ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)
        ts = np.linspace(0.0, 1.0, nt, dtype=np.float32)

        # Non-dimensional thermal diffusivity alpha_nd = alpha * t_total / L_half^2
        l_half_m = max(0.5 * max(h, w) * pixel_pitch_mm * 1e-3, 1e-3)
        t_total = max(float(t_cool[-1]), 0.1)
        alpha_nd = float(np.clip(alpha_physical * t_total / (l_half_m ** 2), 0.005, 0.25))

        # Sample collocation points uniformly across (t, y, x)
        rng = np.random.default_rng(42)
        idx_t = rng.integers(0, nt, size=num_collocation)
        idx_y = rng.integers(0, h, size=num_collocation)
        idx_x = rng.integers(0, w, size=num_collocation)

        coords_np = np.column_stack([xs[idx_x], ys[idx_y], ts[idx_t]]).astype(np.float32)
        obs_np = seq_norm[idx_t, idx_y, idx_x][:, np.newaxis]

        ic_mask = torch.from_numpy(idx_t <= 1)
        bc_mask = torch.from_numpy((idx_x == 0) | (idx_x == w - 1) | (idx_y == 0) | (idx_y == h - 1))

        coords_t = torch.from_numpy(coords_np).requires_grad_(True)
        obs_t = torch.from_numpy(obs_np)

        model = ThermalPINN(hidden_dim=48, num_layers=4, alpha_nominal=alpha_nd)
        criterion = HeatEquationPINNLoss()
        optimizer = torch.optim.Adam(model.parameters(), lr=3e-3)

        loss_history: List[Dict[str, float]] = []
        model.train()
        for epoch in range(epochs):
            optimizer.zero_grad()
            T_pred, alpha_pred = model(coords_t)
            loss, metrics = criterion(T_pred, obs_t, alpha_pred, alpha_nd, coords_t, ic_mask, bc_mask)
            loss.backward()
            optimizer.step()
            if epoch == 0 or (epoch + 1) % 10 == 0 or epoch == epochs - 1:
                metrics["epoch"] = epoch + 1
                loss_history.append(metrics)

        # Evaluate dense spatial maps at mid-cooling diagnostic time t_mid = 0.25
        grid_y, grid_x = np.meshgrid(ys, xs, indexing="ij")
        t_eval = np.full_like(grid_x, 0.25, dtype=np.float32)
        eval_coords = torch.from_numpy(
            np.column_stack([grid_x.ravel(), grid_y.ravel(), t_eval.ravel()]).astype(np.float32)
        ).requires_grad_(True)

        model.eval()
        T_eval, alpha_eval = model(eval_coords)
        _, _, dT_dt, d2T_dx2, d2T_dy2 = HeatEquationPINNLoss.compute_gradients(T_eval, eval_coords)
        pde_res = torch.abs(dT_dt - alpha_eval * (d2T_dx2 + d2T_dy2) + 0.1 * T_eval)

        rec_map = (T_eval.detach().numpy().reshape(h, w) * t_scale).astype(np.float32)
        res_map = pde_res.detach().numpy().reshape(h, w).astype(np.float32)
        rel_alpha_map = (alpha_eval.detach().numpy().reshape(h, w) / max(alpha_nd, 1e-6)).astype(np.float32)

        return PINNInversionResult(
            reconstructed_temp_map=rec_map,
            pde_residual_map=res_map,
            effective_diffusivity_map=rel_alpha_map,
            loss_history=loss_history,
            final_metrics=loss_history[-1] if loss_history else {},
        )
