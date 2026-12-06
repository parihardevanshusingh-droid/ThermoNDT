"""
ThermoNDT Deep Learning: Temporal LSTM Sequence Model
"""

import torch
import torch.nn as nn


class ThermalLSTM(nn.Module):
    """LSTM model processing 1D temperature-time cooling sequences."""

    def __init__(self, input_dim: int = 1, hidden_dim: int = 32, num_layers: int = 2, out_dim: int = 1):
        super().__init__()
        self.lstm = nn.LSTM(input_dim, hidden_dim, num_layers=num_layers, batch_first=True)
        self.fc = nn.Sequential(
            nn.Linear(hidden_dim, 16),
            nn.ReLU(inplace=True),
            nn.Linear(16, out_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.lstm(x)
        return self.fc(out[:, -1, :])
