"""
ThermoNDT Computer Vision: Contour Detection & Instance Separation
"""

from typing import List, Tuple, Dict, Any
import numpy as np
import cv2


class ContourDetector:
    """Extracts separate defect instances, contours, and bounding boxes."""

    @staticmethod
    def extract_instances(binary_mask: np.ndarray, min_area_px: int = 12) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
        """
        Separate connected defect regions into uniquely indexed instances (1..K).
        Returns (labeled_mask, list of instance metadata dicts with contour & bbox).
        """
        u8 = (binary_mask.astype(np.uint8)) * 255
        contours, _ = cv2.findContours(u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        h, w = binary_mask.shape
        labeled_mask = np.zeros((h, w), dtype=np.int32)
        instances: List[Dict[str, Any]] = []

        # Sort top-to-bottom, left-to-right for deterministic defect ID assignment
        contours = sorted(contours, key=lambda c: (cv2.boundingRect(c)[1], cv2.boundingRect(c)[0]))

        defect_id = 1
        for cnt in contours:
            area = float(cv2.contourArea(cnt))
            # For tiny solid masks, count pixel fill as fallback
            x, y, bw, bh = cv2.boundingRect(cnt)
            inst_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.drawContours(inst_mask, [cnt], -1, 1, thickness=-1)
            px_area = int(inst_mask.sum())

            if px_area < min_area_px:
                continue

            labeled_mask[inst_mask == 1] = defect_id
            instances.append({
                "defect_id": defect_id,
                "contour": cnt,
                "bbox": (int(x), int(y), int(bw), int(bh)),
                "pixel_mask": inst_mask.astype(bool),
                "area_px": px_area,
                "contour_area_px": area,
            })
            defect_id += 1

        return labeled_mask, instances
