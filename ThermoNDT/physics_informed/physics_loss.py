"""
ThermoNDT Physics-Informed Module: Multi-Component PINN Loss Function
Combines Data Loss, 2D/3D Heat Conduction PDE Residual Loss, Initial Condition Loss,
and Boundary Condition Loss using PyTorch Automatic Differentiation.
"""

from typing import Dict, Tuple
import torch
import torch.nn as nn


class HeatEquationPINNLoss(nn.Module):
    """
    Governing PDE: rho * Cp * (dT/dt) = k * (d^2T/dx^2 + d^2T/dy^2 + d^2T/dz^2) + Q
    Or in normalized coordinates with effective thermal diffusivity alpha_eff(x, y):
    dT/dt - alpha_eff(x, y) * (d^2T/dx^2 + d^2T/dy^2) = S_cooling
    """

    def __init__(
        self,
        w_data: float = 1.0,
        w_pde: float = 0.25,
        w_ic: float = 0.20,
        w_bc: float = 0.10,
        w_reg: float = 0.01
    ):
        super().__init__()
        self.w_data = w_data
        self.w_pde = w_pde
        self.w_ic = w_ic
        self.w_bc = w_bc
        self.w_reg = w_reg

    @staticmethod
    def compute_gradients(T: torch.Tensor, coords: torch.Tensor) -> Tuple[torch.Tensor, ...]:
        """Compute exact first and second partial derivatives wrt normalized (x, y, t)."""
        grad_T = torch.autograd.grad(
            T, coords, grad_outputs=torch.ones_like(T), create_graph=True, retain_graph=True
        )[0]
        dT_dx = grad_T[:, 0:1]
        dT_dy = grad_T[:, 1:2]
        dT_dt = grad_T[:, 2:3]

        d2T_dx2 = torch.autograd.grad(
            dT_dx, coords, grad_outputs=torch.ones_like(dT_dx), create_graph=True, retain_graph=True
        )[0][:, 0:1]
        d2T_dy2 = torch.autograd.grad(
            dT_dy, coords, grad_outputs=torch.ones_like(dT_dy), create_graph=True, retain_graph=True
        )[0][:, 1:2]

        return dT_dx, dT_dy, dT_dt, d2T_dx2, d2T_dy2

    def forward(
        self,
        T_pred: torch.Tensor,
        T_obs: torch.Tensor,
        alpha_pred: torch.Tensor,
        alpha_nominal: float,
        coords: torch.Tensor,
        ic_mask: torch.Tensor,
        bc_mask: torch.Tensor
    ) -> Tuple[torch.Tensor, Dict[str, float]]:
        """
        Compute composite physics-informed loss and individual component diagnostics.
        """
        # 1. Experimental Data Loss
        loss_data = torch.mean((T_pred - T_obs) ** 2)

        # 2. PDE Residual Loss: dT/dt - alpha * (d2T/dx2 + d2T/dy2) - source_sink
        dT_dx, dT_dy, dT_dt, d2T_dx2, d2T_dy2 = self.compute_gradients(T_pred, coords)
        laplacian = d2T_dx2 + d2T_dy2
        # Vertical 1D cooling sink proportional to excess temperature above ambient (Newton/Dirac cooling)
        pde_residual = dT_dt - alpha_pred * laplacian + 0.1 * T_pred
        loss_pde = torch.mean(pde_residual ** 2)

        # 3. Initial Condition Loss (t ≈ t_0 post-flash peak)
        if ic_mask.any():
            loss_ic = torch.mean((T_pred[ic_mask] - T_obs[ic_mask]) ** 2)
        else:
            loss_ic = torch.tensor(0.0, device=T_pred.device)

        # 4. Boundary Condition Loss (adiabatic edges: normal gradient ≈ 0)
        if bc_mask.any():
            loss_bc = torch.mean(dT_dx[bc_mask] ** 2 + dT_dy[bc_mask] ** 2)
        else:
            loss_bc = torch.tensor(0.0, device=T_pred.device)

        # 5. Diffusivity Regularization toward nominal bulk material diffusivity
        loss_reg = torch.mean((alpha_pred - alpha_nominal) ** 2)

        total_loss = (
            self.w_data * loss_data
            + self.w_pde * loss_pde
            + self.w_ic * loss_ic
            + self.w_bc * loss_bc
            + self.w_reg * loss_reg
        )

        metrics = {
            "total_loss": float(total_loss.item()),
            "data_loss": float(loss_data.item()),
            "pde_loss": float(loss_pde.item()),
            "ic_loss": float(loss_ic.item()),
            "bc_loss": float(loss_bc.item()),
            "reg_loss": float(loss_reg.item()),
        }
        return total_loss, metrics
