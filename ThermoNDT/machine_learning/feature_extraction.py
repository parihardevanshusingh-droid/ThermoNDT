"""
ThermoNDT Machine Learning: Defect-Level Feature Extraction
Builds per-defect physical and statistical feature descriptors from cooling histories and TSR/PPT maps.
"""

from typing import List, Dict, Any
import numpy as np


class DefectFeatureBuilder:
    """Extracts tabular feature vectors per segmented defect instance."""

    @staticmethod
    def extract_for_instances(
        instances: List[Dict[str, Any]],
        delta_cube: np.ndarray,
        time_vec: np.ndarray,
        tsr_peak_d2_map: np.ndarray,
        tsr_peak_time_map: np.ndarray,
        ppt_phase_map: np.ndarray,
        flash_frame_idx: int = 0
    ) -> np.ndarray:
        """
        Compute 8 features per defect:
          [max_contrast, time_to_peak_contrast, max_rising_slope,
           mean_tsr_d2, tsr_peak_time, mean_ppt_phase, area_px, aspect_ratio]
        """
        start_idx = int(np.clip(flash_frame_idx, 0, max(0, delta_cube.shape[0] - 4)))
        seq = delta_cube[start_idx:]
        t_cool = time_vec[start_idx:] - time_vec[start_idx]
        sound_curve = np.median(seq, axis=(1, 2))
        dt = float(np.median(np.diff(t_cool))) if len(t_cool) > 1 else 0.04

        rows = []
        for inst in instances:
            mask = inst["pixel_mask"]
            defect_curve = np.mean(seq[:, mask], axis=1)
            contrast_curve = defect_curve - sound_curve

            max_c = float(np.max(contrast_curve))
            idx_max = int(np.argmax(contrast_curve))
            t_max = float(t_cool[idx_max])
            slope_curve = np.gradient(contrast_curve, max(dt, 1e-4))
            max_slope = float(np.max(slope_curve))

            mean_d2 = float(np.mean(tsr_peak_d2_map[mask]))
            mean_tsr_t = float(np.median(tsr_peak_time_map[mask]))
            mean_ppt = float(np.mean(ppt_phase_map[mask]))

            _, _, bw, bh = inst["bbox"]
            aspect = float(max(bw, bh) / max(min(bw, bh), 1))

            rows.append([
                max_c,
                t_max,
                max_slope,
                mean_d2,
                mean_tsr_t,
                mean_ppt,
                float(inst["area_px"]),
                aspect,
            ])

        return np.asarray(rows, dtype=np.float32) if rows else np.zeros((0, 8), dtype=np.float32)
