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
    max_phase_contrast_map: np.ndarray  # 2D combined SNR-gated phase contrast anomaly map (H, W)
    dominant_freq_map: np.ndarray       # Frequency (Hz) of maximum phase deviation (H, W)
    phase_slope_map: np.ndarray         # Low-frequency phase slope d(phi)/df (H, W)


class PPTProcessor:
    """Pulsed Phase Thermography (FFT frequency/phase analysis)."""

    @staticmethod
    def compute(
        cube: np.ndarray,
        fps: float = 50.0,
        flash_frame_idx: int = 0,
        max_diag_bins: int = 6
    ) -> PPTResult:
        """
        Compute 1D FFT along temporal axis for every pixel post-flash.
        Uses amplitude-SNR gating on low-frequency bins so high-frequency phase noise
        (wrapped uniformly over [-pi, pi]) does not corrupt defect contrast maps.
        """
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

        # Estimate spectral noise floor from upper-half frequency amplitudes
        n_bins = min(max_diag_bins, phase.shape[0])
        if amplitude.shape[0] >= 6:
            hi_amp = amplitude[amplitude.shape[0] // 2:]
            noise_floor = max(float(np.median(hi_amp)) * 1.4826, 1e-6)
        else:
            noise_floor = 1e-6

        # Select diagnostic low-frequency bins with meaningful AC energy (SNR > 1.5)
        bin_snr = np.array([
            float(np.percentile(amplitude[k], 98.0)) / noise_floor
            for k in range(n_bins)
        ], dtype=np.float32)
        valid_bins = np.where(bin_snr > 1.5)[0]
        if len(valid_bins) == 0:
            # Pure noise or flat sequence: return zero-contrast map safely
            return PPTResult(
                frequencies_hz=freqs_ac,
                phase_cube=phase,
                amplitude_cube=amplitude,
                max_phase_contrast_map=np.zeros((h, w), dtype=np.float32),
                dominant_freq_map=np.full((h, w), float(freqs_ac[0]), dtype=np.float32),
                phase_slope_map=np.zeros((h, w), dtype=np.float32),
            )

        # Compute amplitude-weighted complex phasor deviation from the spatial circular median
        # (prevents low-amplitude sound pixels from wrapping randomly across ±pi)
        phase_diff_list = []
        valid_freqs = freqs_ac[valid_bins]
        for k in valid_bins:
            z = fft_ac[k]
            amp_k = amplitude[k]
            # Reference sound phasor from median real/imag (robust to outliers)
            ref_re = float(np.median(np.real(z)))
            ref_im = float(np.median(np.imag(z)))
            ref_phi = float(np.arctan2(ref_im, ref_re))
            d_phi = np.abs(np.angle(np.exp(1j * (phase[k] - ref_phi))))
            # Soft amplitude confidence gate: ignores phase at pixels with near-zero amplitude
            amp_weight = np.clip(amp_k / max(amp_k.mean() + noise_floor, 1e-6), 0.0, 1.0)
            phase_diff_list.append((d_phi * amp_weight).astype(np.float32))

        phase_diff = np.stack(phase_diff_list, axis=0)
        max_idx = np.argmax(phase_diff, axis=0)
        max_phase_contrast_map = np.max(phase_diff, axis=0).astype(np.float32)
        dominant_freq_map = valid_freqs[max_idx].astype(np.float32)

        # Low-frequency unwrapped phase slope (feature for future calibrated depth models)
        if len(valid_bins) >= 2:
            p_unw = np.unwrap(phase[valid_bins], axis=0)
            f_sub = valid_freqs.astype(np.float64)
            f_centered = f_sub - f_sub.mean()
            denom = max(float(np.sum(f_centered ** 2)), 1e-12)
            p_centered = p_unw - np.mean(p_unw, axis=0, keepdims=True)
            phase_slope_map = (np.sum(f_centered[:, None, None] * p_centered, axis=0) / denom).astype(np.float32)
        else:
            phase_slope_map = np.zeros((h, w), dtype=np.float32)

        return PPTResult(
            frequencies_hz=freqs_ac,
            phase_cube=phase,
            amplitude_cube=amplitude,
            max_phase_contrast_map=max_phase_contrast_map,
            dominant_freq_map=dominant_freq_map,
            phase_slope_map=phase_slope_map,
        )
