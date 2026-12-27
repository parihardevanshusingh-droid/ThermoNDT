"""
ThermoNDT Computer Vision: Defect Segmentation
Supports statistical z-score thresholding (MAD-based), Otsu thresholding,
adaptive thresholding, and morphological post-processing.
"""

from typing import Optional
import numpy as np
import cv2


class DefectSegmenter:
    """Segments candidate subsurface defect regions from 2D enhanced thermal anomaly maps."""

    @staticmethod
    def segment_statistical_mad(
        anomaly_map: np.ndarray,
        z_threshold: float = 3.5,
        min_area_px: int = 12,
        roi_mask: Optional[np.ndarray] = None
    ) -> np.ndarray:
        """
        Robust Median Absolute Deviation (MAD) thresholding:
        Flags pixels where anomaly score exceeds median + z_threshold * (1.4826 * MAD).
        """
        m = anomaly_map.astype(np.float32)
        vals = m[roi_mask] if roi_mask is not None and roi_mask.any() else m.ravel()
        med = float(np.median(vals))
        mad = float(np.median(np.abs(vals - med)))
        robust_sigma = max(1.4826 * mad, float(np.std(vals)) * 0.25, 1e-6)

        binary = (m - med) > (z_threshold * robust_sigma)
        if roi_mask is not None:
            binary = binary & roi_mask

        return DefectSegmenter._morphological_cleanup(binary, min_area_px=min_area_px)

    @staticmethod
    def segment_otsu(
        anomaly_map: np.ndarray,
        min_area_px: int = 12,
        roi_mask: Optional[np.ndarray] = None
    ) -> np.ndarray:
        """Apply Otsu global thresholding on 8-bit scaled anomaly map."""
        m = anomaly_map.astype(np.float32)
        if roi_mask is not None:
            m = np.where(roi_mask, m, float(np.median(m)))
        vmin, vmax = float(np.min(m)), float(np.max(m))
        span = max(vmax - vmin, 1e-6)
        u8 = np.clip((m - vmin) / span * 255.0, 0, 255).astype(np.uint8)
        _, thresh = cv2.threshold(u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        binary = thresh > 0
        if roi_mask is not None:
            binary = binary & roi_mask
        return DefectSegmenter._morphological_cleanup(binary, min_area_px=min_area_px)

    @staticmethod
    def _morphological_cleanup(
        binary_mask: np.ndarray,
        min_area_px: int = 12,
        close_ksize: int = 3
    ) -> np.ndarray:
        """
        Remove isolated speckle noise and fill tiny pinholes without aggressively merging
        nearby distinct defects (uses 3x3 close by default instead of 5x5).
        """
        u8 = (binary_mask.astype(np.uint8)) * 255
        kernel_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        cleaned = cv2.morphologyEx(u8, cv2.MORPH_OPEN, kernel_open)
        if close_ksize >= 3:
            k = close_ksize | 1
            kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
            cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel_close)

        # Connected-component area filter
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(cleaned, connectivity=8)
        final_mask = np.zeros_like(binary_mask, dtype=bool)
        for lbl in range(1, num_labels):
            if stats[lbl, cv2.CC_STAT_AREA] >= min_area_px:
                final_mask[labels == lbl] = True
        return final_mask
