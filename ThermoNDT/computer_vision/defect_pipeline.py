"""
ThermoNDT Computer Vision: False-Positive-Resistant Defect Detection Pipeline
Replaces arbitrary single-frame brightness/percentile-stretched thresholding with a
physics-grounded, noise-calibrated, multi-stage pixel-level detection engine:

  1. Pixel-level temporal analysis (Delta_T, local polynomial contrast, persistence, coherence)
  2. Noise-calibrated standardized z-score evidence maps (NOT stretched [p2, p98] -> [0, 1])
  3. Temporal persistence & spatial coherence gating (kills glare, flashes, isolated hot pixels)
  4. Adaptive segmentation + saddle-checked watershed separation of nearby distinct defects
  5. Local annular sound-ring verification per candidate region (rejects gradients, borders,
     transient spikes, and unstable oscillations; logs every rejected candidate with reason)
  6. Honest labeling: 'Confirmed Defect' vs 'Potential Anomaly'
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import cv2

from thermography.pixel_analysis import PixelThermalAnalysis
from thermography.tsr import TSRResult
from thermography.ppt import PPTResult
from thermography.pct import PCTResult
from computer_vision.segmentation import DefectSegmenter


@dataclass
class DetectionPipelineConfig:
    """Adaptive, scale-free configuration thresholds (no fixed temperature cutoffs)."""
    z_threshold: float = 3.5              # Combined noise-calibrated anomaly score threshold (sigma)
    min_area_px: int = 15                 # Minimum connected component area (pixels)
    min_ring_snr: float = 2.5             # Minimum peak contrast SNR vs local sound ring
    confirmed_ring_snr: float = 4.0       # Ring SNR required for 'Confirmed Defect'
    min_persistence_frac: float = 0.25    # Min fraction of cooling frames above local noise floor
    confirmed_persistence_frac: float = 0.40
    min_consecutive_frac: float = 0.10    # Min longest consecutive run (fraction of cooling frames)
    min_consecutive_frames_abs: int = 4   # Absolute floor for consecutive frames (rejects glare spikes)
    min_spatial_coherence: float = 0.25   # Rejects isolated single hot/cold pixels
    border_margin_px: int = 3             # Margin for detecting border/edge artefacts
    split_touching_defects: bool = True   # Split bridged nearby defects via valley-checked watershed
    ring_inner_pad_px: int = 2            # Gap outside defect mask before local sound ring starts
    ring_thickness_px: int = 6            # Width of surrounding annular sound-material ring
    max_negative_ratio: float = 0.45      # Reject oscillating/bipolar thermal fluctuations


@dataclass
class DefectDetectionResult:
    """Full output of the pixel-level anomaly detection & verification pipeline."""
    anomaly_score_map: np.ndarray            # (H, W) noise-calibrated combined z-score
    anomaly_probability_map: np.ndarray      # (H, W) [0, 1] calibrated probability (near 0 on sound panel)
    candidate_mask: np.ndarray               # (H, W) pre-rejection segmented candidate mask
    binary_mask: np.ndarray                  # (H, W) final accepted defect/anomaly mask
    labeled_mask: np.ndarray                 # (H, W) int32 unique defect IDs (1..K)
    instances: List[Dict[str, Any]]          # Accepted instances with rich verification metadata
    rejected_candidates: List[Dict[str, Any]] = field(default_factory=list)
    evidence_maps: Dict[str, np.ndarray] = field(default_factory=dict)
    summary: Dict[str, Any] = field(default_factory=dict)


class PixelLevelDefectDetector:
    """Multi-criteria, false-positive-resistant subsurface defect detection engine."""

    @staticmethod
    def _robust_positive_z(arr: np.ndarray, floor_std_ratio: float = 0.10) -> np.ndarray:
        """
        Convert a 2D feature map into non-negative robust z-scores relative to its background
        median & MAD. Never artificially stretches a flat/noise map to [0, 1].
        """
        m = np.nan_to_num(arr.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        med = float(np.median(m))
        mad = float(np.median(np.abs(m - med)))
        std = float(np.std(m))
        # Use MAD primarily so real defects don't inflate noise floor; add tiny std guard
        sigma = max(1.4826 * mad, std * floor_std_ratio, 1e-6)
        return np.maximum((m - med) / sigma, 0.0).astype(np.float32)

    @classmethod
    def _split_bridged_defects(
        cls,
        binary_mask: np.ndarray,
        score_map: np.ndarray,
        min_area_px: int
    ) -> np.ndarray:
        """
        Separate nearby distinct defects that happen to be weakly connected by a narrow bridge,
        WITHOUT splitting a single uniform circular/elliptical defect.
        Checks for multiple strong local maxima in the distance-smoothed score map with a
        genuine saddle valley dipping below 70% of the weaker peak.
        """
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
            binary_mask.astype(np.uint8) * 255, connectivity=8
        )
        out_labeled = np.zeros(binary_mask.shape, dtype=np.int32)
        next_id = 1
        h, w = binary_mask.shape

        for lbl in range(1, num_labels):
            comp_mask = labels == lbl
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area < min_area_px:
                continue

            # Only consider splitting if large enough to contain 2 separate defects
            if area < max(2 * min_area_px, 40):
                out_labeled[comp_mask] = next_id
                next_id += 1
                continue

            x, y, bw, bh = (
                int(stats[lbl, cv2.CC_STAT_LEFT]),
                int(stats[lbl, cv2.CC_STAT_TOP]),
                int(stats[lbl, cv2.CC_STAT_WIDTH]),
                int(stats[lbl, cv2.CC_STAT_HEIGHT]),
            )
            pad = 2
            x0, y0 = max(0, x - pad), max(0, y - pad)
            x1, y1 = min(w, x + bw + pad), min(h, y + bh + pad)
            sub_mask = comp_mask[y0:y1, x0:x1]
            sub_score = np.where(sub_mask, score_map[y0:y1, x0:x1], 0.0).astype(np.float32)

            # Distance transform helps separate equal-height touching circular blobs
            dist = cv2.distanceTransform(sub_mask.astype(np.uint8), cv2.DIST_L2, 5)
            max_dist = float(dist.max())
            if max_dist < 3.0:
                out_labeled[comp_mask] = next_id
                next_id += 1
                continue

            # Smooth distance map lightly to avoid spurious micro-peaks on rough edges
            dist_sm = cv2.GaussianBlur(dist, (5, 5), 1.0)
            score_max = max(float(sub_score.max()), 1e-6)
            combined_h = (0.65 * (dist_sm / max_dist) + 0.35 * (sub_score / score_max)) * sub_mask

            # Local maxima with minimum peak separation proportional to object radius
            min_sep = max(7, int(round(max_dist * 0.9)) | 1)
            k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (min_sep, min_sep))
            dil = cv2.dilate(combined_h, k_dil)
            peaks_mask = sub_mask & (combined_h >= dil - 1e-6) & (combined_h > 0.45)
            pys, pxs = np.where(peaks_mask)

            if len(pys) < 2:
                out_labeled[comp_mask] = next_id
                next_id += 1
                continue

            # Deduplicate close peak pixels (plateau ties)
            order = np.argsort(-combined_h[pys, pxs])
            kept: List[Tuple[int, int]] = []
            for idx in order:
                py, px = int(pys[idx]), int(pxs[idx])
                if all((py - ky) ** 2 + (px - kx) ** 2 >= (min_sep * 0.65) ** 2 for ky, kx in kept):
                    kept.append((py, px))

            # Verify a genuine saddle valley exists between at least one pair of peaks
            valid_split = False
            if len(kept) >= 2:
                for i in range(len(kept)):
                    for j in range(i + 1, len(kept)):
                        y_a, x_a = kept[i]
                        y_b, x_b = kept[j]
                        n_pts = max(8, int(np.hypot(y_b - y_a, x_b - x_a)))
                        lys = np.round(np.linspace(y_a, y_b, n_pts)).astype(int)
                        lxs = np.round(np.linspace(x_a, x_b, n_pts)).astype(int)
                        line_vals = combined_h[lys, lxs]
                        # Either drops outside mask (bridge!) or dips meaningfully below weaker peak
                        peak_min = min(float(combined_h[y_a, x_a]), float(combined_h[y_b, x_b]))
                        if float(np.min(line_vals)) < 0.72 * peak_min:
                            valid_split = True
                            break
                    if valid_split:
                        break

            if not valid_split:
                out_labeled[comp_mask] = next_id
                next_id += 1
                continue

            # Assign each mask pixel to nearest peak marker via watershed on inverted height
            markers = np.zeros(sub_mask.shape, dtype=np.int32)
            for m_i, (py, px) in enumerate(kept, start=1):
                markers[py, px] = m_i
            markers[~sub_mask] = -1  # background

            # OpenCV watershed expects 3-channel uint8 image
            h_norm = np.clip((1.0 - combined_h) * 255.0, 0, 255).astype(np.uint8)
            h_rgb = cv2.cvtColor(h_norm, cv2.COLOR_GRAY2BGR)
            ws_markers = markers.copy()
            ws_markers[ws_markers == -1] = 0
            # Seed background at border pixels if available
            bg_seed = ~sub_mask
            if bg_seed.any():
                ws_markers[bg_seed] = len(kept) + 1
            cv2.watershed(h_rgb, ws_markers)

            assigned_any = False
            for m_i in range(1, len(kept) + 1):
                part = sub_mask & (ws_markers == m_i)
                if int(part.sum()) >= min_area_px:
                    full_part = np.zeros(binary_mask.shape, dtype=bool)
                    full_part[y0:y1, x0:x1] = part
                    out_labeled[full_part] = next_id
                    next_id += 1
                    assigned_any = True

            if not assigned_any:
                out_labeled[comp_mask] = next_id
                next_id += 1

        return out_labeled

    @classmethod
    def _compute_local_sound_ring(
        cls,
        mask: np.ndarray,
        all_candidates_mask: np.ndarray,
        pad_px: int,
        thickness_px: int
    ) -> np.ndarray:
        """Build surrounding annular sound-material ring excluding all candidate anomaly pixels."""
        u8 = mask.astype(np.uint8)
        k_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad_px + 1, 2 * pad_px + 1))
        k_out = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (2 * (pad_px + thickness_px) + 1, 2 * (pad_px + thickness_px) + 1)
        )
        inner = cv2.dilate(u8, k_in) > 0
        outer = cv2.dilate(u8, k_out) > 0
        ring = outer & (~inner) & (~all_candidates_mask)
        if int(ring.sum()) < 8:
            # Fallback: allow ring to expand slightly if crowded by neighbors
            k_ext = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE, (2 * (pad_px + thickness_px + 8) + 1, 2 * (pad_px + thickness_px + 8) + 1)
            )
            ring = (cv2.dilate(u8, k_ext) > 0) & (~mask) & (~all_candidates_mask)
        if int(ring.sum()) < 8:
            ring = (~all_candidates_mask)
        return ring

    @classmethod
    def detect(
        cls,
        pixel_analysis: PixelThermalAnalysis,
        tsr_result: Optional[TSRResult] = None,
        ppt_result: Optional[PPTResult] = None,
        pct_result: Optional[PCTResult] = None,
        config: Optional[DetectionPipelineConfig] = None,
        custom_anomaly_map: Optional[np.ndarray] = None,
    ) -> DefectDetectionResult:
        """
        Execute full noise-calibrated, false-positive-resistant pixel-level defect detection.
        """
        cfg = config or DetectionPipelineConfig()
        h, w = pixel_analysis.max_local_contrast_map.shape
        n_cool = pixel_analysis.local_contrast_cube.shape[0]
        t_cool = pixel_analysis.cooling_time

        # 1. Noise-calibrated standardized evidence maps (units of robust sigma)
        z_energy = np.maximum(pixel_analysis.contrast_energy_z_map, 0.0)
        z_peak = np.maximum(pixel_analysis.peak_contrast_z_map, 0.0)
        z_tsr = cls._robust_positive_z(tsr_result.peak_second_deriv_map) if tsr_result is not None else np.zeros((h, w), dtype=np.float32)
        z_ppt = cls._robust_positive_z(ppt_result.max_phase_contrast_map) if ppt_result is not None else np.zeros((h, w), dtype=np.float32)
        z_pct = cls._robust_positive_z(pct_result.best_defect_eof) if pct_result is not None else np.zeros((h, w), dtype=np.float32)

        # Combine temporal contrast evidence with physics-based TSR/PPT confirmation
        if custom_anomaly_map is not None:
            raw_score = cls._robust_positive_z(custom_anomaly_map)
        else:
            # Cap extreme z-scores from dominating linear sum while keeping ordering intact
            e_clip = np.minimum(z_energy, 40.0)
            p_clip = np.minimum(z_peak, 40.0)
            t_clip = np.minimum(z_tsr, 40.0)
            ph_clip = np.minimum(z_ppt, 40.0)

            has_tsr = tsr_result is not None
            has_ppt = ppt_result is not None
            if has_tsr and has_ppt:
                raw_score = 0.42 * e_clip + 0.28 * p_clip + 0.16 * t_clip + 0.14 * ph_clip
            elif has_tsr:
                raw_score = 0.48 * e_clip + 0.32 * p_clip + 0.20 * t_clip
            elif has_ppt:
                raw_score = 0.48 * e_clip + 0.32 * p_clip + 0.20 * ph_clip
            else:
                raw_score = 0.58 * e_clip + 0.42 * p_clip

        # 2. Temporal persistence & spatial coherence gating
        # Suppresses isolated hot/cold pixels and short glare/reflection bursts at pixel level
        pers_gate = np.clip(pixel_analysis.temporal_persistence_map / max(cfg.min_persistence_frac, 1e-4), 0.15, 1.0)
        coh_gate = np.clip(pixel_analysis.spatial_coherence_map / max(cfg.min_spatial_coherence, 1e-4), 0.10, 1.0)
        # Allow core pixels with very high persistence OR strong neighborhood coherence
        st_gate = np.sqrt(pers_gate * coh_gate).astype(np.float32)

        # If sequence has no real heating/cooling transient AND peak contrast is noise-level,
        # suppress the score map so random noise tails are never flagged as defects.
        if (not pixel_analysis.is_cooling_sequence) and float(np.percentile(z_peak, 99.5)) < 4.5:
            anomaly_score = (raw_score * st_gate * 0.25).astype(np.float32)
        else:
            anomaly_score = (raw_score * st_gate).astype(np.float32)

        # Calibrated anomaly probability in [0, 1] using logistic curve centered at z_threshold
        # (stays near 0 on defect-free panels instead of stretching noise to 1.0!)
        anomaly_prob = (1.0 / (1.0 + np.exp(-1.1 * (anomaly_score - cfg.z_threshold)))).astype(np.float32)

        # 3. Initial adaptive candidate segmentation (no arbitrary temperature threshold)
        # Also require basic pixel-level persistence & coherence so isolated spikes can't seed regions
        candidate_raw = (
            (anomaly_score >= cfg.z_threshold)
            & (pixel_analysis.temporal_persistence_map >= max(0.12, cfg.min_persistence_frac * 0.6))
            & (pixel_analysis.spatial_coherence_map >= max(0.12, cfg.min_spatial_coherence * 0.5))
        )
        candidate_mask = DefectSegmenter._morphological_cleanup(
            candidate_raw, min_area_px=cfg.min_area_px, close_ksize=3
        )

        # 4. Separate nearby weakly bridged defects without over-splitting uniform blobs
        if cfg.split_touching_defects and candidate_mask.any():
            split_labeled = cls._split_bridged_defects(candidate_mask, anomaly_score, min_area_px=cfg.min_area_px)
        else:
            n_cc, cc_lbl, cc_stats, _ = cv2.connectedComponentsWithStats(
                candidate_mask.astype(np.uint8) * 255, connectivity=8
            )
            split_labeled = np.zeros((h, w), dtype=np.int32)
            nid = 1
            for lbl in range(1, n_cc):
                if cc_stats[lbl, cv2.CC_STAT_AREA] >= cfg.min_area_px:
                    split_labeled[cc_lbl == lbl] = nid
                    nid += 1

        # 5. Region-level verification against local surrounding sound-material ring
        all_cand_mask = split_labeled > 0
        raw_ids = sorted(int(v) for v in np.unique(split_labeled) if v > 0)
        # Sort deterministically top-to-bottom, left-to-right
        id_order = []
        for rid in raw_ids:
            rm = split_labeled == rid
            ys, xs = np.where(rm)
            id_order.append((int(ys.min()), int(xs.min()), rid))
        id_order.sort()

        local_cube = pixel_analysis.local_contrast_cube
        raw_delta_cool = pixel_analysis.delta_t_cube[pixel_analysis.flash_frame_idx:]
        raw_temp_cool = pixel_analysis.delta_t_from_initial[pixel_analysis.flash_frame_idx:] + pixel_analysis.initial_temp_map[np.newaxis, :, :]
        min_consec_req = max(cfg.min_consecutive_frames_abs, int(np.ceil(cfg.min_consecutive_frac * n_cool)))
        # Ensure requirement stays achievable on very short sequences
        min_consec_req = min(min_consec_req, max(2, n_cool // 2))

        accepted_instances: List[Dict[str, Any]] = []
        rejected_candidates: List[Dict[str, Any]] = []
        final_labeled = np.zeros((h, w), dtype=np.int32)
        next_defect_id = 1

        for _, _, rid in id_order:
            mask = split_labeled == rid
            px_area = int(mask.sum())
            ys, xs = np.where(mask)
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            cx, cy = float(xs.mean()), float(ys.mean())

            # Surround sound-material ring excluding ALL candidates
            ring_mask = cls._compute_local_sound_ring(mask, all_cand_mask, cfg.ring_inner_pad_px, cfg.ring_thickness_px)

            # Temporal response curves (defect vs local sound ring)
            defect_local_curve = np.mean(local_cube[:, mask], axis=1).astype(np.float64)
            ring_local_curve = np.median(local_cube[:, ring_mask], axis=1).astype(np.float64)
            rel_curve = defect_local_curve - ring_local_curve

            defect_raw_delta = np.mean(raw_delta_cool[:, mask], axis=1).astype(np.float32)
            ring_raw_delta = np.median(raw_delta_cool[:, ring_mask], axis=1).astype(np.float32)
            defect_temp_curve = np.mean(raw_temp_cool[:, mask], axis=1).astype(np.float32)
            max_temp_region = float(np.max(pixel_analysis.max_temp_map[mask]))

            # Robust noise floor of the difference curve from 2nd temporal diff + sequence noise floor
            if n_cool >= 4:
                d2_rel = np.diff(rel_curve, n=2)
                curve_noise = float(1.4826 * np.median(np.abs(d2_rel)) / np.sqrt(6.0))
            else:
                curve_noise = pixel_analysis.global_noise_sigma
            # Averaging over px_area reduces uncorrelated noise, but floor at spatial residual level
            ring_spatial_std = float(np.std(local_cube[:, ring_mask]))
            eff_curve_noise = max(
                curve_noise,
                pixel_analysis.global_noise_sigma / np.sqrt(max(1.0, min(px_area, 25))),
                ring_spatial_std * 0.25,
                1e-6,
            )

            # Light 3-frame smoothing for spike-resistant peak contrast & SNR
            if n_cool >= 3:
                rel_sm = np.convolve(rel_curve, np.ones(3) / 3.0, mode="same")
            else:
                rel_sm = rel_curve

            # Dominant sign check (defects normally retard cooling -> positive excess ΔT)
            pos_peak = float(np.max(rel_sm))
            neg_peak = float(np.min(rel_sm))
            max_contrast = pos_peak if abs(pos_peak) >= abs(neg_peak) else neg_peak
            mean_contrast = float(np.mean(rel_curve))
            peak_idx = int(np.argmax(rel_sm if max_contrast >= 0 else -rel_sm))
            t_peak_s = float(t_cool[peak_idx])

            ring_snr = float(abs(max_contrast) / max(eff_curve_noise, 1e-6))
            ring_snr_db = float(20.0 * np.log10(max(ring_snr, 1e-6)))

            # Temporal persistence & longest consecutive run on the region-vs-ring curve
            dom_curve = rel_curve if max_contrast >= 0 else -rel_curve
            active_frames = dom_curve > (2.0 * eff_curve_noise)
            persistence_frac = float(np.mean(active_frames))
            # Longest consecutive run in active_frames
            longest_run = 0
            cur_run = 0
            for flag in active_frames:
                if flag:
                    cur_run += 1
                    if cur_run > longest_run:
                        longest_run = cur_run
                else:
                    cur_run = 0

            # Stability: count opposite-polarity excursions exceeding 2*noise
            opp_frames = (-dom_curve) > (2.0 * eff_curve_noise)
            neg_ratio = float(np.sum(opp_frames) / max(int(np.sum(active_frames)), 1))

            # Border / edge artefact geometry check
            touches_border = (x0 <= cfg.border_margin_px - 1) or (y0 <= cfg.border_margin_px - 1) or (x1 >= w - cfg.border_margin_px) or (y1 >= h - cfg.border_margin_px)
            border_band = np.zeros((h, w), dtype=bool)
            bm = max(1, cfg.border_margin_px)
            border_band[:bm, :] = True
            border_band[-bm:, :] = True
            border_band[:, :bm] = True
            border_band[:, -bm:] = True
            border_px_frac = float(np.sum(mask & border_band) / max(px_area, 1))
            aspect = float(max(bw, bh) / max(min(bw, bh), 1))
            is_border_strip = touches_border and (border_px_frac > 0.35 or (aspect > 3.5 and border_px_frac > 0.15))

            # Supporting modality z-scores inside candidate region
            mean_z_tsr = float(np.mean(z_tsr[mask]))
            mean_z_ppt = float(np.mean(z_ppt[mask]))
            mean_z_pct = float(np.mean(z_pct[mask]))
            mean_coh = float(np.mean(pixel_analysis.spatial_coherence_map[mask]))
            mean_score = float(np.mean(anomaly_score[mask]))

            # Hard false-positive rejection gates
            reasons: List[str] = []
            if px_area < cfg.min_area_px:
                reasons.append(f"Area {px_area}px < min {cfg.min_area_px}px")
            if is_border_strip:
                reasons.append(f"Border/edge artefact strip (border_frac={border_px_frac:.2f}, aspect={aspect:.1f})")
            if ring_snr < cfg.min_ring_snr:
                reasons.append(f"Low local ring SNR ({ring_snr:.2f} < {cfg.min_ring_snr:.2f})")
            if persistence_frac < cfg.min_persistence_frac:
                reasons.append(f"Transient/non-persistent ({persistence_frac:.2f} < {cfg.min_persistence_frac:.2f})")
            if longest_run < min_consec_req:
                reasons.append(f"Short consecutive run ({longest_run} < {min_consec_req} frames — likely spike/glare)")
            if neg_ratio > cfg.max_negative_ratio:
                reasons.append(f"Unstable/oscillating curve (opposite_ratio={neg_ratio:.2f} > {cfg.max_negative_ratio:.2f})")
            if mean_coh < cfg.min_spatial_coherence:
                reasons.append(f"Low spatial coherence ({mean_coh:.2f} < {cfg.min_spatial_coherence:.2f} — isolated noise)")

            cand_info = {
                "candidate_id": rid,
                "centroid_x_px": round(cx, 2),
                "centroid_y_px": round(cy, 2),
                "bbox": (x0, y0, bw, bh),
                "area_px": px_area,
                "max_contrast": round(max_contrast, 4),
                "mean_contrast": round(mean_contrast, 4),
                "ring_snr": round(ring_snr, 2),
                "persistence_frac": round(persistence_frac, 3),
                "longest_run_frames": int(longest_run),
                "opposite_ratio": round(neg_ratio, 3),
                "spatial_coherence": round(mean_coh, 3),
                "tsr_z": round(mean_z_tsr, 2),
                "ppt_z": round(mean_z_ppt, 2),
                "touches_border": bool(touches_border),
            }

            if reasons:
                cand_info["rejection_reasons"] = "; ".join(reasons)
                rejected_candidates.append(cand_info)
                continue

            # Transparent multi-criteria confidence score in [0, 1]
            s_snr = float(np.clip((ring_snr - cfg.min_ring_snr) / 8.0, 0.0, 1.0))
            s_pers = float(np.clip((persistence_frac - 0.15) / 0.65, 0.0, 1.0))
            s_multi = float(np.clip((max(mean_z_tsr, mean_z_ppt) - 1.0) / 5.0, 0.0, 1.0))
            s_stab = float(np.clip(0.55 * mean_coh + 0.45 * (1.0 - min(neg_ratio, 1.0)), 0.0, 1.0))
            confidence = float(np.clip(0.30 * s_snr + 0.25 * s_pers + 0.25 * s_multi + 0.20 * s_stab, 0.05, 0.99))

            # Penalize confidence slightly if touching border (could be partial edge effect)
            if touches_border:
                confidence = min(confidence, 0.62)

            # Honest classification: Confirmed Defect vs Potential Anomaly
            has_modal_support = (mean_z_tsr >= 1.8) or (mean_z_ppt >= 1.8) or (mean_z_pct >= 2.2)
            is_confirmed = (
                (confidence >= 0.58)
                and (ring_snr >= cfg.confirmed_ring_snr)
                and (persistence_frac >= cfg.confirmed_persistence_frac)
                and (not touches_border)
                and has_modal_support
            )
            status = "Confirmed Defect" if is_confirmed else "Potential Anomaly"

            # Build contour cleanly for downstream sizing & rendering
            u8_m = mask.astype(np.uint8) * 255
            cnts, _ = cv2.findContours(u8_m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if not cnts:
                continue
            main_cnt = max(cnts, key=cv2.contourArea)
            final_labeled[mask] = next_defect_id

            notes = []
            if touches_border:
                notes.append("touches_border")
            if not has_modal_support:
                notes.append("weak_tsr_ppt_support")
            if max_contrast < 0:
                notes.append("cold_anomaly")

            accepted_instances.append({
                "defect_id": next_defect_id,
                "contour": main_cnt,
                "bbox": (x0, y0, bw, bh),
                "pixel_mask": mask,
                "ring_mask": ring_mask,
                "area_px": px_area,
                "contour_area_px": float(cv2.contourArea(main_cnt)),
                "detection_status": status,
                "confidence_score": round(confidence, 3),
                "max_temp": max_temp_region,
                "max_contrast": max_contrast,
                "mean_contrast": mean_contrast,
                "time_to_peak_s": t_peak_s,
                "ring_snr": ring_snr,
                "ring_snr_db": ring_snr_db,
                "temporal_persistence": persistence_frac,
                "longest_run_frames": int(longest_run),
                "opposite_ratio": neg_ratio,
                "spatial_coherence": mean_coh,
                "tsr_z": mean_z_tsr,
                "ppt_z": mean_z_ppt,
                "pct_z": mean_z_pct,
                "anomaly_score_mean": mean_score,
                "thermal_response_curve": defect_temp_curve,
                "excess_delta_curve": defect_raw_delta,
                "local_contrast_curve": rel_curve.astype(np.float32),
                "sound_ring_curve": ring_raw_delta,
                "touches_border": bool(touches_border),
                "evidence_notes": ", ".join(notes) if notes else "strong_spatiotemporal_evidence",
            })
            next_defect_id += 1

        final_binary = final_labeled > 0
        evidence_maps = {
            "z_energy": z_energy,
            "z_peak": z_peak,
            "z_tsr": z_tsr,
            "z_ppt": z_ppt,
            "z_pct": z_pct,
            "temporal_persistence": pixel_analysis.temporal_persistence_map,
            "longest_run_fraction": pixel_analysis.longest_run_fraction_map,
            "spatial_coherence": pixel_analysis.spatial_coherence_map,
        }
        summary = {
            "total_candidates": len(id_order),
            "accepted_count": len(accepted_instances),
            "confirmed_count": sum(1 for a in accepted_instances if a["detection_status"] == "Confirmed Defect"),
            "potential_count": sum(1 for a in accepted_instances if a["detection_status"] == "Potential Anomaly"),
            "rejected_count": len(rejected_candidates),
            "is_cooling_sequence": pixel_analysis.is_cooling_sequence,
            "global_noise_sigma": round(pixel_analysis.global_noise_sigma, 6),
            "min_consecutive_frames_required": int(min_consec_req),
        }

        return DefectDetectionResult(
            anomaly_score_map=anomaly_score,
            anomaly_probability_map=anomaly_prob,
            candidate_mask=candidate_mask,
            binary_mask=final_binary,
            labeled_mask=final_labeled,
            instances=accepted_instances,
            rejected_candidates=rejected_candidates,
            evidence_maps=evidence_maps,
            summary=summary,
        )
