"""
ThermoNDT Signal Processing: Full Pixel-Level Temporal Thermal Analysis
Analyses every pixel (x, y) across the complete thermal frame sequence:
  - T(x, y, 0): Initial temperature
  - Delta_T(x, y, t) = T(x, y, t) - T(x, y, 0) (and pre-flash baseline delta)
  - T_max, T_min, global & local thermal contrast
  - Time to maximum temperature / contrast peak
  - Heating rate, cooling rate, temperature decay ratio
  - Temporal noise floor estimation (MAD of 2nd temporal differences)
  - Temporal persistence & longest consecutive run above noise floor
  - Spatial neighborhood coherence (suppresses isolated hot/cold pixels)
"""

from dataclasses import dataclass
from typing import Optional
import numpy as np
import cv2

from preprocessing.background_correction import BackgroundCorrector


@dataclass
class PixelThermalAnalysis:
    """Comprehensive per-pixel spatiotemporal descriptors computed across all frames."""
    flash_frame_idx: int
    flash_auto_detected: bool
    initial_temp_map: np.ndarray            # (H, W) T(x, y, 0)
    baseline_temp_map: np.ndarray           # (H, W) pre-flash mean (or T0 if flash=0)
    delta_t_from_initial: np.ndarray        # (N, H, W) T(x, y, t) - T(x, y, 0)
    delta_t_cube: np.ndarray                # (N, H, W) T(x, y, t) - T_baseline(x, y)
    local_contrast_cube: np.ndarray         # (N_cool, H, W) detrended local contrast vs sound bg
    background_surface_cube: np.ndarray     # (N_cool, H, W) fitted smooth 2D illumination surface
    cooling_time: np.ndarray                # (N_cool,) seconds relative to flash frame
    max_temp_map: np.ndarray                # (H, W)
    min_temp_map: np.ndarray                # (H, W)
    max_contrast_map: np.ndarray            # (H, W) peak global Delta_T contrast
    max_local_contrast_map: np.ndarray      # (H, W) peak positive local contrast (smoothed)
    mean_local_contrast_map: np.ndarray     # (H, W) mean positive local contrast across cooling
    time_to_max_temp_map: np.ndarray        # (H, W) seconds from frame 0 to T_max
    time_to_peak_contrast_map: np.ndarray   # (H, W) seconds post-flash to peak local contrast
    heating_rate_map: np.ndarray            # (H, W) peak positive dT/dt (units/s)
    cooling_rate_map: np.ndarray            # (H, W) mean cooling rate -dT/dt during decay (units/s)
    decay_ratio_map: np.ndarray             # (H, W) late / peak excess temperature retention
    noise_sigma_map: np.ndarray             # (H, W) per-pixel temporal noise std estimate
    global_noise_sigma: float               # Robust sequence-wide temporal noise floor
    contrast_energy_z_map: np.ndarray       # (H, W) integrated positive local contrast SNR (z)
    peak_contrast_z_map: np.ndarray         # (H, W) peak smoothed local contrast z-score
    temporal_persistence_map: np.ndarray    # (H, W) fraction of cooling frames exceeding k*sigma
    longest_run_fraction_map: np.ndarray    # (H, W) longest consecutive run / N_cool
    spatial_coherence_map: np.ndarray       # (H, W) neighborhood fraction sharing anomaly response
    is_cooling_sequence: bool               # True if sequence exhibits clear heating/cooling transient


class PixelThermalAnalyzer:
    """Vectorized per-pixel temporal analysis engine for active pulse thermography."""

    @staticmethod
    def auto_detect_flash_frame(cube: np.ndarray) -> int:
        """
        Automatically detect excitation (flash/peak-heating) frame from the global
        frame-mean temperature jump. Falls back to 0 when no abrupt heating jump exists.
        """
        nt = cube.shape[0]
        if nt < 4:
            return 0
        frame_means = np.mean(cube.reshape(nt, -1), axis=1, dtype=np.float64)
        diffs = np.diff(frame_means)
        # Search first half of sequence (standard pulsed thermography trigger window)
        search_end = max(2, nt // 2)
        d_win = diffs[:search_end]
        max_jump_idx = int(np.argmax(d_win))
        max_jump = float(d_win[max_jump_idx])
        mad_diff = float(np.median(np.abs(diffs - np.median(diffs))))
        robust_sig = max(1.4826 * mad_diff, float(np.std(diffs)) * 0.25, 1e-6)
        dyn_range = float(np.max(frame_means) - np.min(frame_means))

        # Trigger only if a sharp step rise stands well above baseline fluctuations
        if max_jump > max(4.0 * robust_sig, 0.25 * dyn_range) and dyn_range > 1e-4:
            return min(max_jump_idx + 1, nt - 4)
        return 0

    @staticmethod
    def _longest_consecutive_run(bool_cube: np.ndarray) -> np.ndarray:
        """Compute longest consecutive True run along axis 0 for every (y, x) pixel."""
        nt, h, w = bool_cube.shape
        curr = np.zeros((h, w), dtype=np.int32)
        best = np.zeros((h, w), dtype=np.int32)
        for t in range(nt):
            active = bool_cube[t]
            curr = np.where(active, curr + 1, 0)
            best = np.maximum(best, curr)
        return best

    @classmethod
    def analyze(
        cls,
        cube: np.ndarray,
        time_vec: np.ndarray,
        flash_frame_idx: Optional[int] = None,
        poly_bg_order: int = 2,
        persistence_sigma_k: float = 2.5,
        temporal_smooth_win: int = 5,
    ) -> PixelThermalAnalysis:
        """
        Analyse every pixel across every frame in the standardized (N_frames, H, W) cube.
        Preserves original temperature units; does not normalize to 8-bit RGB.
        """
        data = np.asarray(cube, dtype=np.float32)
        nt, h, w = data.shape
        if nt < 2:
            raise ValueError(f"Pixel temporal analysis requires at least 2 frames; got {nt}.")

        t_vec = np.asarray(time_vec, dtype=np.float64)
        if len(t_vec) != nt:
            raise ValueError(f"time_vec length ({len(t_vec)}) does not match frame count ({nt}).")

        # Determine flash/excitation frame
        if flash_frame_idx is None:
            f_idx = cls.auto_detect_flash_frame(data)
            auto_detected = True
        else:
            f_idx = int(np.clip(flash_frame_idx, 0, max(0, nt - 4)))
            auto_detected = False

        # Exact requested formula: Delta_T(x, y, t) = T(x, y, t) - T(x, y, 0)
        initial_temp = data[0].copy()
        delta_from_initial = data - initial_temp[np.newaxis, :, :]

        # Baseline map: average of pre-flash frames if available, else T(x, y, 0)
        if f_idx > 0:
            baseline_temp = np.mean(data[:f_idx], axis=0, dtype=np.float64).astype(np.float32)
        else:
            baseline_temp = initial_temp.copy()
        delta_cube = data - baseline_temp[np.newaxis, :, :]

        # Basic per-pixel extrema & peak timing across full sequence
        max_temp_map = np.max(data, axis=0)
        min_temp_map = np.min(data, axis=0)
        t_max_idx = np.argmax(data, axis=0)
        time_to_max_temp = (t_vec[t_max_idx] - t_vec[0]).astype(np.float32)

        # Heating & cooling rates using actual time spacing
        dt = np.diff(t_vec)
        med_dt = float(np.median(dt[dt > 0])) if (dt > 0).any() else 0.04
        dT_dt = np.gradient(data, np.maximum(med_dt, 1e-6), axis=0, edge_order=1).astype(np.float32)
        heating_rate_map = np.maximum(np.max(dT_dt, axis=0), 0.0).astype(np.float32)

        # Post-flash cooling window
        cool_delta = delta_cube[f_idx:]
        t_cool = (t_vec[f_idx:] - t_vec[f_idx]).astype(np.float64)
        n_cool = cool_delta.shape[0]

        if n_cool >= 3:
            cool_grad = np.gradient(cool_delta, max(med_dt, 1e-6), axis=0, edge_order=1)
            # Positive cooling rate means temperature is dropping with time
            cooling_rate_map = (-np.mean(cool_grad, axis=0)).astype(np.float32)
        else:
            cooling_rate_map = np.zeros((h, w), dtype=np.float32)

        # Check whether sequence has a genuine heating/cooling transient vs pure noise
        frame_medians = np.median(cool_delta.reshape(n_cool, -1), axis=1)
        if n_cool >= 3:
            d2t_all = np.diff(data, n=2, axis=0)
            noise_sigma_map = (1.4826 * np.median(np.abs(d2t_all), axis=0) / np.sqrt(6.0)).astype(np.float32)
            global_noise_sigma = float(np.median(noise_sigma_map))
            global_noise_sigma = max(global_noise_sigma, float(1.4826 * np.median(np.abs(d2t_all)) / np.sqrt(6.0)), 1e-6)
        else:
            noise_sigma_map = np.full((h, w), 1e-6, dtype=np.float32)
            global_noise_sigma = 1e-6

        is_cooling_seq = bool((float(np.max(frame_medians) - np.min(frame_medians))) > 3.0 * global_noise_sigma)

        # Global thermal contrast relative to frame-median sound curve
        global_contrast = cool_delta - frame_medians[:, np.newaxis, np.newaxis].astype(np.float32)
        max_contrast_map = np.max(global_contrast, axis=0).astype(np.float32)

        # Adaptive local background correction via robust 2D polynomial surface per frame
        # (removes Gaussian/tilted non-uniform illumination without edge ringing or defect halos)
        local_contrast_cube, bg_surface_cube = BackgroundCorrector.polynomial_surface_detrend_cube(
            cool_delta, order=poly_bg_order, n_iter=2, clip_sigma=2.5
        )

        # Light temporal box smoothing only for peak/persistence estimation to suppress single-frame jitter
        k_t = int(min(max(1, temporal_smooth_win), n_cool))
        if k_t > 1:
            kernel = np.ones(k_t, dtype=np.float32) / float(k_t)
            # Fast vectorized moving average along axis 0 via cumulative sum
            pad_l = k_t // 2
            pad_r = k_t - 1 - pad_l
            padded = np.pad(local_contrast_cube, ((pad_l, pad_r), (0, 0), (0, 0)), mode="edge")
            csum = np.cumsum(padded, axis=0, dtype=np.float64)
            csum = np.concatenate([np.zeros((1, h, w), dtype=np.float64), csum], axis=0)
            local_smooth = ((csum[k_t:] - csum[:-k_t]) / float(k_t)).astype(np.float32)
            eff_noise_smooth = global_noise_sigma / np.sqrt(float(k_t))
        else:
            local_smooth = local_contrast_cube
            eff_noise_smooth = global_noise_sigma

        # Use robust spatial residual MAD from local_contrast_cube (excluding outliers) as noise floor
        # so residual smooth illumination mismatch is accounted for automatically!
        sample_step = max(1, n_cool // 12)
        sample_res = local_contrast_cube[::sample_step]
        spatial_mad = float(1.4826 * np.median(np.abs(sample_res - np.median(sample_res))))
        effective_sigma = max(global_noise_sigma, spatial_mad, 1e-6)
        effective_smooth_sigma = max(eff_noise_smooth, spatial_mad * 0.75, 1e-6)

        # Also estimate spatial residual sigma per frame to catch frames with illumination spikes/glare
        frame_sigmas = 1.4826 * np.median(np.abs(local_contrast_cube.reshape(n_cool, -1)), axis=1)
        frame_sigmas = np.maximum(frame_sigmas, effective_sigma)

        # Peak and mean positive local contrast (defect retards cooling -> positive Delta_T vs sound)
        # Note: also track absolute contrast magnitude so cold inclusions/anomalies are measurable if present
        max_local_contrast_map = np.max(local_smooth, axis=0).astype(np.float32)
        mean_local_contrast_map = np.mean(np.maximum(local_contrast_cube, 0.0), axis=0).astype(np.float32)
        peak_c_idx = np.argmax(local_smooth, axis=0)
        time_to_peak_contrast = t_cool[peak_c_idx].astype(np.float32)

        # Temperature decay retention ratio (late window mean / early peak mean)
        if n_cool >= 6:
            early_k = max(1, n_cool // 6)
            late_k = max(1, n_cool // 5)
            early_mean = np.mean(cool_delta[:early_k], axis=0)
            late_mean = np.mean(cool_delta[-late_k:], axis=0)
            decay_ratio_map = np.where(
                np.abs(early_mean) > 3.0 * effective_sigma,
                late_mean / np.where(np.abs(early_mean) > 1e-6, early_mean, 1.0),
                0.0,
            ).astype(np.float32)
        else:
            decay_ratio_map = np.zeros((h, w), dtype=np.float32)

        # Standardized integrated excess energy z-score across the cooling curve.
        # Scale by the larger of theoretical noise AND empirical spatial MAD of the integrated
        # map so temporal smoothing correlation and single-frame baseline noise (when flash=0)
        # cannot inflate sound pixels into false high-energy anomalies.
        pos_energy = np.sum(local_contrast_cube, axis=0, dtype=np.float64)
        denom_theo = effective_sigma * np.sqrt(float(n_cool))
        energy_med = float(np.median(pos_energy))
        denom_emp = float(1.4826 * np.median(np.abs(pos_energy - energy_med)))
        denom_energy = max(denom_theo, denom_emp, 1e-6)
        contrast_energy_z_map = ((pos_energy - energy_med) / denom_energy).astype(np.float32)

        # Peak smoothed local contrast z-score (similarly safeguarded against baseline bias)
        peak_med = float(np.median(max_local_contrast_map))
        peak_emp_sig = float(1.4826 * np.median(np.abs(max_local_contrast_map - peak_med)))
        denom_peak = max(effective_smooth_sigma, peak_emp_sig, 1e-6)
        peak_contrast_z_map = ((max_local_contrast_map - peak_med) / denom_peak).astype(np.float32)

        # Temporal persistence: measure deviation from each pixel's noise-free baseline.
        # When flash_frame_idx == 0 (no pre-flash frames), subtract the robust per-pixel
        # spatial-detrended noise bias using the median across frames only for flat noise
        # suppression while preserving genuine cooling-defect persistence.
        frame_sigmas_pers = np.maximum(frame_sigmas, denom_peak * 0.65)
        abs_thresh = persistence_sigma_k * frame_sigmas_pers[:, np.newaxis, np.newaxis]
        # Use signed positive excess primarily (defects retard cooling -> hotter), plus strong negative
        active_pos = local_smooth > abs_thresh
        active_neg = local_smooth < -abs_thresh
        # Pick dominant polarity per pixel so oscillating noise can't accumulate persistence!
        pos_count = np.sum(active_pos, axis=0)
        neg_count = np.sum(active_neg, axis=0)
        dom_pos = pos_count >= neg_count
        dom_active = np.where(dom_pos[np.newaxis, :, :], active_pos, active_neg)
        temporal_persistence_map = (np.sum(dom_active, axis=0) / float(n_cool)).astype(np.float32)
        longest_run = cls._longest_consecutive_run(dom_active)
        longest_run_fraction_map = (longest_run / float(n_cool)).astype(np.float32)

        # Spatial neighborhood coherence: checks whether surrounding 3x3 pixels agree
        # Isolated hot/cold pixels have ~0.1 coherence; real defect interiors have ~0.8-1.0!
        pers_blur = cv2.boxFilter(temporal_persistence_map, ddepth=cv2.CV_32F, ksize=(3, 3), borderType=cv2.BORDER_REPLICATE)
        # Exclude self weight (center pixel = 1/9) so single spike can't self-validate
        neighbor_mean_pers = np.clip((9.0 * pers_blur - temporal_persistence_map) / 8.0, 0.0, 1.0)
        spatial_coherence_map = neighbor_mean_pers.astype(np.float32)

        return PixelThermalAnalysis(
            flash_frame_idx=f_idx,
            flash_auto_detected=auto_detected,
            initial_temp_map=initial_temp,
            baseline_temp_map=baseline_temp,
            delta_t_from_initial=delta_from_initial.astype(np.float32),
            delta_t_cube=delta_cube.astype(np.float32),
            local_contrast_cube=local_contrast_cube,
            background_surface_cube=bg_surface_cube,
            cooling_time=t_cool.astype(np.float32),
            max_temp_map=max_temp_map.astype(np.float32),
            min_temp_map=min_temp_map.astype(np.float32),
            max_contrast_map=max_contrast_map,
            max_local_contrast_map=max_local_contrast_map,
            mean_local_contrast_map=mean_local_contrast_map,
            time_to_max_temp_map=time_to_max_temp,
            time_to_peak_contrast_map=time_to_peak_contrast,
            heating_rate_map=heating_rate_map,
            cooling_rate_map=cooling_rate_map,
            decay_ratio_map=decay_ratio_map,
            noise_sigma_map=noise_sigma_map,
            global_noise_sigma=effective_sigma,
            contrast_energy_z_map=contrast_energy_z_map,
            peak_contrast_z_map=peak_contrast_z_map,
            temporal_persistence_map=temporal_persistence_map,
            longest_run_fraction_map=longest_run_fraction_map,
            spatial_coherence_map=spatial_coherence_map,
            is_cooling_sequence=is_cooling_seq,
        )
