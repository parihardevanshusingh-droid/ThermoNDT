"""
ThermoNDT Signal Processing: Thermographic Signal Reconstruction (TSR)
Shepard et al. (2003): Polynomial fitting in double-logarithmic domain,
analytical 1st & 2nd logarithmic derivatives, and inflection timing maps.
"""

from dataclasses import dataclass
import numpy as np


@dataclass
class TSRResult:
    coefficients: np.ndarray       # Shape: (order + 1, H, W)
    reconstructed: np.ndarray      # Shape: (N_cooling, H, W)
    first_derivative: np.ndarray   # Shape: (N_cooling, H, W)
    second_derivative: np.ndarray  # Shape: (N_cooling, H, W)
    peak_second_deriv_map: np.ndarray  # 2D max anomaly amplitude map (H, W)
    peak_time_map: np.ndarray          # Time (s) of peak 2nd derivative (H, W)
    cooling_time: np.ndarray           # Time vector post-flash (N_cooling,)
    poly_order: int


class TSRProcessor:
    """Vectorized Thermographic Signal Reconstruction (TSR) processor."""

    @staticmethod
    def compute(
        delta_cube: np.ndarray,
        time_vec: np.ndarray,
        flash_frame_idx: int = 0,
        poly_order: int = 5
    ) -> TSRResult:
        """
        Execute vectorized TSR polynomial fitting along cooling frames.
        delta_cube: excess temperature ΔT = T(t) - T_pre of shape (N_frames, H, W).
        """
        n_frames, h, w = delta_cube.shape
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, n_frames - 6)))
        cooling_cube = delta_cube[start_idx:]
        t_raw = time_vec[start_idx:].astype(np.float64)

        # Ensure strictly positive cooling time offset
        t0 = float(t_raw[0])
        dt_est = float(np.median(np.diff(t_raw))) if len(t_raw) > 1 else 0.04
        t_cooling = np.maximum(t_raw - t0 + max(dt_est, 1e-3), 1e-3)

        n_cool = cooling_cube.shape[0]
        if n_cool < 4:
            raise ValueError(f"TSR requires at least 4 cooling frames; got {n_cool}.")

        order = int(np.clip(poly_order, 2, min(7, n_cool - 2)))

        # Shift temperatures strictly positive before log transform
        min_val = float(np.min(cooling_cube))
        eps_offset = max(1e-2, -min_val + 1e-2) if min_val <= 0 else 1e-3
        y_pos = np.maximum(cooling_cube.astype(np.float64) + eps_offset, 1e-4)

        ln_t = np.log(t_cooling)
        ln_y = np.log(y_pos).reshape(n_cool, h * w)  # (N_cool, N_pixels)

        # Vectorized least-squares Vandermonde polynomial fit: ln(T) = sum_{n=0}^N a_n * ln(t)^n
        # Design matrix V of shape (N_cool, order + 1)
        V = np.vstack([ln_t ** k for k in range(order + 1)]).T
        coeffs_flat, _, _, _ = np.linalg.lstsq(V, ln_y, rcond=None)  # (order + 1, N_pixels)

        # Reconstructed log temperature and real temperature
        ln_y_rec = V @ coeffs_flat
        reconstructed = (np.exp(np.clip(ln_y_rec, -15.0, 15.0)) - eps_offset).reshape(n_cool, h, w).astype(np.float32)

        # Analytical 1st derivative: d(ln T)/d(ln t) = sum_{k=1}^N k * a_k * ln(t)^(k-1)
        V_d1 = np.zeros_like(V)
        for k in range(1, order + 1):
            V_d1[:, k] = k * (ln_t ** (k - 1))
        d1 = (V_d1 @ coeffs_flat).reshape(n_cool, h, w).astype(np.float32)

        # Analytical 2nd derivative: d^2(ln T)/d(ln t)^2 = sum_{k=2}^N k*(k-1)*a_k * ln(t)^(k-2)
        V_d2 = np.zeros_like(V)
        for k in range(2, order + 1):
            V_d2[:, k] = k * (k - 1) * (ln_t ** (k - 2))
        d2 = (V_d2 @ coeffs_flat).reshape(n_cool, h, w).astype(np.float32)

        # Trim boundary frame ringing (1st and last frames) when locating peak 2nd derivative
        trim = max(1, min(3, n_cool // 12)) if n_cool > 10 else (1 if n_cool > 8 else 0)
        d2_valid = d2[trim:n_cool - trim]
        t_valid = t_cooling[trim:n_cool - trim]

        # Sound-referenced deviation: compare each pixel's 2nd derivative against the spatial
        # median sound-material curve. (Raw |d2| inverts deeper defects because sound cooling
        # itself has non-zero curvature after offset shifting.)
        sound_d2 = np.median(d2_valid, axis=(1, 2), keepdims=True)
        d2_dev = np.abs(d2_valid - sound_d2)
        peak_idx = np.argmax(d2_dev, axis=0)
        peak_second_deriv_map = np.max(d2_dev, axis=0).astype(np.float32)
        peak_time_map = t_valid[peak_idx].astype(np.float32)

        return TSRResult(
            coefficients=coeffs_flat.reshape(order + 1, h, w).astype(np.float32),
            reconstructed=reconstructed,
            first_derivative=d1,
            second_derivative=d2,
            peak_second_deriv_map=peak_second_deriv_map,
            peak_time_map=peak_time_map,
            cooling_time=t_cooling.astype(np.float32),
            poly_order=order,
        )
