"""
ThermoNDT Signal Processing: Pulsed Phase Thermography (PPT)
Maldague & Marinetti (1996): 1D Discrete Fourier Transform along pixel cooling histories,
yielding amplitude and emissivity-invariant phase spectra across frequencies.
"""

from dataclasses import dataclass
import numpy as np


@dataclass
class PPTResult:
    frequencies_hz: np.ndarray     # Shape: (N_freq,)
    phase_cube: np.ndarray         # Shape: (N_freq, H, W), radians
    amplitude_cube: np.ndarray     # Shape: (N_freq, H, W)
    max_phase_contrast_map: np.ndarray  # 2D combined phase contrast anomaly map (H, W)
    dominant_freq_map: np.ndarray       # Frequency (Hz) of maximum phase deviation (H, W)


class PPTProcessor:
    """Pulsed Phase Thermography (FFT frequency/phase analysis)."""

    @staticmethod
    def compute(
        cube: np.ndarray,
        fps: float = 50.0,
        flash_frame_idx: int = 0
    ) -> PPTResult:
        """Compute 1D FFT along temporal axis for every pixel post-flash."""
        n_frames, h, w = cube.shape
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, n_frames - 4)))
        seq = cube[start_idx:].astype(np.float32)
        n_cool = seq.shape[0]
        if n_cool < 4:
            raise ValueError(f"PPT requires at least 4 frames post-flash; got {n_cool}.")

        # Subtract temporal mean per pixel to minimize DC spectral leakage
        seq_centered = seq - np.mean(seq, axis=0, keepdims=True)

        fft_res = np.fft.rfft(seq_centered, axis=0)
        freqs = np.fft.rfftfreq(n_cool, d=1.0 / max(fps, 1e-3)).astype(np.float32)

        # Exclude DC bin (index 0)
        freqs_ac = freqs[1:]
        fft_ac = fft_res[1:]

        amplitude = np.abs(fft_ac).astype(np.float32)
        phase = np.angle(fft_ac).astype(np.float32)

        # Compute spatial phase contrast map across low/mid diagnostic frequency bins
        n_bins = min(6, phase.shape[0])
        phase_low = phase[:n_bins]
        # Background phase at each frequency estimated via spatial median
        med_phase = np.median(phase_low, axis=(1, 2), keepdims=True)
        # Wrap-safe angular difference |angle(exp(j*(phi - phi_bg)))|
        phase_diff = np.abs(np.angle(np.exp(1j * (phase_low - med_phase))))

        max_idx = np.argmax(phase_diff, axis=0)
        max_phase_contrast_map = np.max(phase_diff, axis=0).astype(np.float32)
        dominant_freq_map = freqs_ac[:n_bins][max_idx].astype(np.float32)

        return PPTResult(
            frequencies_hz=freqs_ac,
            phase_cube=phase,
            amplitude_cube=amplitude,
            max_phase_contrast_map=max_phase_contrast_map,
            dominant_freq_map=dominant_freq_map,
        )
