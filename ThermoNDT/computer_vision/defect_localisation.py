"""
ThermoNDT Computer Vision: Defect Localization & Visual Overlay
"""

from typing import List, Dict, Any, Optional
import numpy as np
import cv2


class DefectLocalizer:
    """Renders defect bounding boxes, contour boundaries, centroids, and IDs on thermal frames."""

    @staticmethod
    def render_annotated_overlay(
        base_frame: np.ndarray,
        instances: List[Dict[str, Any]],
        measurements: Optional[List[Any]] = None,
        colormap: int = cv2.COLORMAP_INFERNO,
        vmin: Optional[float] = None,
        vmax: Optional[float] = None
    ) -> np.ndarray:
        """
        Create an RGB annotated visualization combining base thermal image,
        defect boundaries, bounding boxes, centroids, and unique Defect IDs.
        """
        f = base_frame.astype(np.float32)
        lo = float(np.percentile(f, 2.0)) if vmin is None else float(vmin)
        hi = float(np.percentile(f, 98.0)) if vmax is None else float(vmax)
        span = max(hi - lo, 1e-6)
        u8 = np.clip((f - lo) / span * 255.0, 0, 255).astype(np.uint8)
        bgr = cv2.applyColorMap(u8, colormap)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

        meas_by_id = {m.defect_id: m for m in measurements} if measurements else {}

        for inst in instances:
            did = inst["defect_id"]
            x, y, bw, bh = inst["bbox"]
            cnt = inst["contour"]

            # Draw sharp cyan contour boundary
            cv2.drawContours(rgb, [cnt], -1, (0, 220, 255), 1)
            # Draw bounding box in amber/yellow
            cv2.rectangle(rgb, (x, y), (x + bw, y + bh), (255, 195, 0), 1)

            # Compute or retrieve centroid
            m = meas_by_id.get(did)
            if m is not None:
                cx, cy = int(round(m.centroid_x_px)), int(round(m.centroid_y_px))
                label = f"ID {did}"
                if m.depth_mm is not None:
                    label += f" | z={m.depth_mm:.2f}mm"
            else:
                M = cv2.moments(cnt)
                cx = int(M["m10"] / M["m00"]) if M["m00"] > 0 else x + bw // 2
                cy = int(M["m01"] / M["m00"]) if M["m00"] > 0 else y + bh // 2
                label = f"ID {did}"

            cv2.circle(rgb, (cx, cy), 2, (0, 255, 128), -1)
            text_y = max(12, y - 4)
            cv2.putText(
                rgb,
                label,
                (x, text_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.35,
                (255, 255, 255),
                1,
                cv2.LINE_AA
            )

        return rgb
