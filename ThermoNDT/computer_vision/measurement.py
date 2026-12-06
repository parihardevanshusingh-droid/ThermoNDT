"""
ThermoNDT Computer Vision: Defect Geometric Characterization & Sizing
Calculates pixel and calibrated physical measurements (mm / mm²).
Strictly avoids reporting physical dimensions when spatial calibration is missing.
"""

from dataclasses import dataclass
from typing import List, Dict, Any, Optional
import numpy as np
import cv2


@dataclass
class DefectMeasurement:
    defect_id: int
    centroid_x_px: float
    centroid_y_px: float
    bbox_x_px: int
    bbox_y_px: int
    bbox_width_px: int
    bbox_height_px: int
    area_px: int
    length_px: float
    width_px: float
    equivalent_diameter_px: float
    perimeter_px: float
    aspect_ratio: float
    circularity: float
    relative_area_pct: float

    # Calibrated physical units (strictly None if pixel_pitch_mm is not calibrated)
    is_spatially_calibrated: bool = False
    centroid_x_mm: Optional[float] = None
    centroid_y_mm: Optional[float] = None
    area_mm2: Optional[float] = None
    length_mm: Optional[float] = None
    width_mm: Optional[float] = None
    equivalent_diameter_mm: Optional[float] = None
    perimeter_mm: Optional[float] = None

    # Classification, Depth & Confidence (populated by downstream modules)
    category: str = "Unknown Thermal Anomaly"
    confidence_score: float = 0.0
    depth_mm: Optional[float] = None
    depth_uncertainty_mm: Optional[float] = None
    depth_method: str = "Not Estimated"
    depth_status: str = "Unvalidated / Experimental"
    snr_db: Optional[float] = None


class DefectGeometryMeasurer:
    """Computes quantitative 2D geometry descriptors from segmented contours."""

    @staticmethod
    def measure_all(
        instances: List[Dict[str, Any]],
        image_shape: tuple,
        pixel_pitch_mm: Optional[float] = None,
        anomaly_map: Optional[np.ndarray] = None
    ) -> List[DefectMeasurement]:
        """Measure geometry for every detected defect instance."""
        h, w = image_shape[:2]
        total_image_px = max(h * w, 1)
        valid_calib = (pixel_pitch_mm is not None) and (pixel_pitch_mm > 0)

        results: List[DefectMeasurement] = []
        sound_vals = None
        if anomaly_map is not None:
            union_mask = np.zeros((h, w), dtype=bool)
            for inst in instances:
                union_mask |= inst["pixel_mask"]
            if (~union_mask).sum() > 2:
                sound_vals = anomaly_map[~union_mask]

        for inst in instances:
            did = inst["defect_id"]
            cnt = inst["contour"]
            x, y, bw, bh = inst["bbox"]
            area_px = int(inst["area_px"])
            mask = inst["pixel_mask"]

            # Centroid from image moments
            M = cv2.moments(mask.astype(np.uint8))
            if M["m00"] > 0:
                cx = float(M["m10"] / M["m00"])
                cy = float(M["m01"] / M["m00"])
            else:
                cx = float(x + bw / 2.0)
                cy = float(y + bh / 2.0)

            # Oriented bounding box for true major/minor dimensions (length & width)
            rect = cv2.minAreaRect(cnt)
            dim1, dim2 = rect[1]
            length_px = float(max(dim1, dim2, bw, bh if dim1 == 0 or dim2 == 0 else 0.0))
            width_px = float(min(dim1, dim2)) if min(dim1, dim2) > 0 else float(min(bw, bh))
            if length_px <= 0:
                length_px = float(max(bw, bh))

            perimeter_px = float(cv2.arcLength(cnt, True))
            eq_diam_px = float(2.0 * np.sqrt(area_px / np.pi))
            aspect_ratio = float(length_px / max(width_px, 1e-4))
            circularity = float((4.0 * np.pi * area_px) / max(perimeter_px ** 2, 1e-4))
            circularity = min(1.0, circularity)
            rel_area_pct = float((area_px / total_image_px) * 100.0)

            # Local SNR relative to sound region
            snr_db = None
            if anomaly_map is not None and sound_vals is not None:
                mu_d = float(np.mean(anomaly_map[mask]))
                mu_s = float(np.mean(sound_vals))
                sd_s = float(np.std(sound_vals))
                snr_db = float(20.0 * np.log10(max(abs(mu_d - mu_s), 1e-8) / max(sd_s, 1e-8)))

            meas = DefectMeasurement(
                defect_id=did,
                centroid_x_px=cx,
                centroid_y_px=cy,
                bbox_x_px=x,
                bbox_y_px=y,
                bbox_width_px=bw,
                bbox_height_px=bh,
                area_px=area_px,
                length_px=length_px,
                width_px=width_px,
                equivalent_diameter_px=eq_diam_px,
                perimeter_px=perimeter_px,
                aspect_ratio=aspect_ratio,
                circularity=circularity,
                relative_area_pct=rel_area_pct,
                is_spatially_calibrated=valid_calib,
                snr_db=snr_db,
            )

            if valid_calib:
                pitch = float(pixel_pitch_mm)
                meas.centroid_x_mm = cx * pitch
                meas.centroid_y_mm = cy * pitch
                meas.area_mm2 = float(area_px * (pitch ** 2))
                meas.length_mm = length_px * pitch
                meas.width_mm = width_px * pitch
                meas.equivalent_diameter_mm = eq_diam_px * pitch
                meas.perimeter_mm = perimeter_px * pitch

            results.append(meas)

        return results
