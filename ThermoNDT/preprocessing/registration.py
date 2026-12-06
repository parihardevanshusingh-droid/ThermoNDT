"""
ThermoNDT Preprocessing: Frame Alignment / Registration
Aligns frames against mechanical vibration or thermal camera drift.
"""

import numpy as np
import cv2


class FrameRegistrar:
    """Sub-pixel translation alignment using phase correlation."""

    @staticmethod
    def register_sequence(cube: np.ndarray, reference_idx: int = 0) -> np.ndarray:
        """Align all frames to a reference frame via 2D phase correlation (rigid shift)."""
        n_frames, h, w = cube.shape
        if n_frames <= 1:
            return cube.astype(np.float32, copy=True)

        ref_idx = int(np.clip(reference_idx, 0, n_frames - 1))
        ref_f = cube[ref_idx].astype(np.float32)
        hann = cv2.createHanningWindow((w, h), cv2.CV_32F)

        out = np.empty_like(cube, dtype=np.float32)
        for t in range(n_frames):
            if t == ref_idx:
                out[t] = ref_f
                continue
            cur = cube[t].astype(np.float32)
            try:
                (dx, dy), response = cv2.phaseCorrelate(ref_f * hann, cur * hann)
                # Ignore tiny or unphysical large jumps (> 10% of image size)
                if abs(dx) < w * 0.1 and abs(dy) < h * 0.1 and (abs(dx) > 0.25 or abs(dy) > 0.25):
                    M = np.float32([[1, 0, -dx], [0, 1, -dy]])
                    out[t] = cv2.warpAffine(cur, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                else:
                    out[t] = cur
            except Exception:
                out[t] = cur
        return out
