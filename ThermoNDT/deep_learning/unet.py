"""
ThermoNDT Deep Learning: U-Net Segmentation & Convolutional Autoencoder
Supports supervised pixel-level segmentation (when trained weights are loaded)
and unsupervised spatial anomaly reconstruction via Autoencoder.
"""

from typing import Tuple
import numpy as np
import torch
import torch.nn as nn


class DoubleConv(nn.Module):
    def __init__(self, in_ch: int, out_ch: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class ThermalUNet(nn.Module):
    """2D U-Net for pixel-level thermographic defect segmentation."""

    def __init__(self, in_channels: int = 3, out_channels: int = 1, base_ch: int = 16):
        super().__init__()
        self.enc1 = DoubleConv(in_channels, base_ch)
        self.pool1 = nn.MaxPool2d(2)
        self.enc2 = DoubleConv(base_ch, base_ch * 2)
        self.pool2 = nn.MaxPool2d(2)
        self.bottleneck = DoubleConv(base_ch * 2, base_ch * 4)

        self.up2 = nn.ConvTranspose2d(base_ch * 4, base_ch * 2, kernel_size=2, stride=2)
        self.dec2 = DoubleConv(base_ch * 4, base_ch * 2)
        self.up1 = nn.ConvTranspose2d(base_ch * 2, base_ch, kernel_size=2, stride=2)
        self.dec1 = DoubleConv(base_ch * 2, base_ch)
        self.head = nn.Conv2d(base_ch, out_channels, kernel_size=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        e1 = self.enc1(x)
        e2 = self.enc2(self.pool1(e1))
        b = self.bottleneck(self.pool2(e2))

        d2 = self.up2(b)
        if d2.shape[-2:] != e2.shape[-2:]:
            d2 = nn.functional.interpolate(d2, size=e2.shape[-2:], mode="bilinear", align_corners=False)
        d2 = self.dec2(torch.cat([d2, e2], dim=1))

        d1 = self.up1(d2)
        if d1.shape[-2:] != e1.shape[-2:]:
            d1 = nn.functional.interpolate(d1, size=e1.shape[-2:], mode="bilinear", align_corners=False)
        d1 = self.dec1(torch.cat([d1, e1], dim=1))
        return torch.sigmoid(self.head(d1))


class ConvAutoencoder(nn.Module):
    """Unsupervised 2D Spatial Autoencoder for defect anomaly enhancement."""

    def __init__(self, in_channels: int = 3):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Conv2d(in_channels, 16, 3, padding=1),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(16, 8, 3, padding=1),
            nn.ReLU(inplace=True),
        )
        self.decoder = nn.Sequential(
            nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False),
            nn.Conv2d(8, 16, 3, padding=1),
            nn.ReLU(inplace=True),
            nn.Conv2d(16, in_channels, 3, padding=1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        z = self.encoder(x)
        rec = self.decoder(z)
        if rec.shape[-2:] != x.shape[-2:]:
            rec = nn.functional.interpolate(rec, size=x.shape[-2:], mode="bilinear", align_corners=False)
        return rec

    @staticmethod
    def fit_and_score_anomaly(feature_stack: np.ndarray, epochs: int = 25) -> Tuple[np.ndarray, float]:
        """
        Train unsupervised autoencoder on current multi-channel thermal maps (H, W, C)
        and return reconstruction error map (H, W) highlighting spatial anomalies.
        """
        torch.manual_seed(42)
        h, w, c = feature_stack.shape
        norm_stack = np.empty_like(feature_stack, dtype=np.float32)
        for ch in range(c):
            mu = float(np.mean(feature_stack[:, :, ch]))
            sd = max(float(np.std(feature_stack[:, :, ch])), 1e-6)
            norm_stack[:, :, ch] = (feature_stack[:, :, ch] - mu) / sd

        x_tensor = torch.from_numpy(norm_stack.transpose(2, 0, 1)).unsqueeze(0)  # (1, C, H, W)
        model = ConvAutoencoder(in_channels=c)
        opt = torch.optim.Adam(model.parameters(), lr=1e-2)
        loss_fn = nn.SmoothL1Loss()

        model.train()
        final_loss = 0.0
        for _ in range(epochs):
            opt.zero_grad()
            rec = model(x_tensor)
            loss = loss_fn(rec, x_tensor)
            loss.backward()
            opt.step()
            final_loss = float(loss.item())

        model.eval()
        with torch.no_grad():
            rec = model(x_tensor)
            err_map = torch.mean((rec - x_tensor) ** 2, dim=1).squeeze(0).numpy().astype(np.float32)

        return err_map, final_loss
