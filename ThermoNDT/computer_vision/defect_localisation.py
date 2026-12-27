"""
ThermoNDT Computer Vision: Defect Localization & Diagnostic Visualization Suite
Generates all 6 required visual outputs with distinct colors per Defect ID and exact
1:1 pixel coordinate alignment with the original IR thermal frame:
  1. Original IR thermal image
  2. Maximum thermal contrast image
  3. Pixel-level anomaly map
  4. Defect segmentation mask (distinct color per defect ID)
  5. Final IR image with detected defects marked
  6. Numbered defect bounding boxes / enclosing circles with metrics labels
"""

from typing import List, Dict, Any, Optional, Tuple
import numpy as np
import cv2

# High-contrast, distinct RGB colors per Defect ID (cycles gracefully if > 12 defects)
DEFECT_PALETTE_RGB: List[Tuple[int, int, int]] = [
    (0, 230, 255),   # Cyan
    (50, 255, 100),  # Lime Green
    (255, 220, 0),   # Vivid Yellow
    (255, 90, 90),   # Coral Red
    (200, 110, 255), # Lavender Purple
    (255, 145, 0),   # Orange
    (0, 180, 255),   # Sky Blue
    (255, 100, 200), # Magenta Pink
    (120, 255, 220), # Mint
    (255, 255, 160), # Soft Gold
    (160, 220, 80),  # Chartreuse
    (130, 140, 255), # Periwinkle
]


def _color_for_id(defect_id: int) -> Tuple[int, int, int]:
    return DEFECT_PALETTE_RGB[(max(1, int(defect_id)) - 1) % len(DEFECT_PALETTE_RGB)]


def _to_rgb_colormap(
    frame: np.ndarray,
    colormap: int = cv2.COLORMAP_INFERNO,
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
    use_percentiles: bool = True
) -> np.ndarray:
    f = np.nan_to_num(frame.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    if vmin is None:
        lo = float(np.percentile(f, 2.0)) if use_percentiles else float(np.min(f))
    else:
        lo = float(vmin)
    if vmax is None:
        hi = float(np.percentile(f, 98.0)) if use_percentiles else float(np.max(f))
    else:
        hi = float(vmax)
    span = max(hi - lo, 1e-6)
    u8 = np.clip((f - lo) / span * 255.0, 0, 255).astype(np.uint8)
    bgr = cv2.applyColorMap(u8, colormap)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _draw_label_with_bg(
    rgb: np.ndarray,
    text: str,
    org: Tuple[int, int],
    color: Tuple[int, int, int],
    font_scale: float = 0.36,
    thickness: int = 1
) -> None:
    """Draw readable text with a dark translucent pill background clamped inside frame bounds."""
    h, w = rgb.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), baseline = cv2.getTextSize(text, font, font_scale, thickness)
    x = int(np.clip(org[0], 2, max(2, w - tw - 4)))
    y = int(np.clip(org[1], th + 4, max(th + 4, h - baseline - 3)))
    cv2.rectangle(rgb, (x - 2, y - th - 2), (x + tw + 2, y + baseline + 1), (10, 14, 24), -1)
    cv2.putText(rgb, text, (x, y), font, font_scale, color, thickness, cv2.LINE_AA)


class DefectLocalizer:
    """Renders defect overlays, distinct-color segmentation masks, and full diagnostic suite."""

    @staticmethod
    def _draw_compact_tag(
        rgb: np.ndarray,
        text: str,
        anchor: Tuple[int, int],
        color: Tuple[int, int, int],
        font_scale: float,
        occupied: List[Tuple[int, int, int, int]],
    ) -> None:
        """Place a dark-backed text tag without overlapping previously placed tags."""
        h, w = rgb.shape[:2]
        font = cv2.FONT_HERSHEY_SIMPLEX
        (tw, th), baseline = cv2.getTextSize(text, font, font_scale, 1)
        ax, ay = anchor
        candidates = [
            (ax, ay - 4),
            (ax, ay + th + 6),
            (ax - tw - 4, ay + th // 2),
            (ax + 6, ay + th // 2),
        ]
        chosen = None
        for cx, cy in candidates:
            x = int(np.clip(cx, 1, max(1, w - tw - 3)))
            y = int(np.clip(cy, th + 2, max(th + 2, h - baseline - 2)))
            rect = (x - 1, y - th - 1, x + tw + 1, y + baseline + 1)
            if not any(
                not (rect[2] < o[0] or rect[0] > o[2] or rect[3] < o[1] or rect[1] > o[3])
                for o in occupied
            ):
                chosen = (x, y, rect)
                break
        if chosen is None:
            x = int(np.clip(ax, 1, max(1, w - tw - 3)))
            y = int(np.clip(ay, th + 2, max(th + 2, h - baseline - 2)))
            rect = (x - 1, y - th - 1, x + tw + 1, y + baseline + 1)
            chosen = (x, y, rect)
        x, y, rect = chosen
        occupied.append(rect)
        cv2.rectangle(rgb, (rect[0], rect[1]), (rect[2], rect[3]), (10, 14, 24), -1)
        cv2.putText(rgb, text, (x, y), font, font_scale, color, 1, cv2.LINE_AA)

    @staticmethod
    def render_annotated_overlay(
        base_frame: np.ndarray,
        instances: List[Dict[str, Any]],
        measurements: Optional[List[Any]] = None,
        colormap: int = cv2.COLORMAP_INFERNO,
        vmin: Optional[float] = None,
        vmax: Optional[float] = None,
        draw_circles: bool = False,
        show_detailed_labels: bool = True,
        mask_alpha: float = 0.18,
    ) -> np.ndarray:
        """
        Create an RGB annotated visualization preserving exact 1:1 original pixel coordinates.
        Uses a unique color per Defect ID and displays ID, coordinates, size, max contrast,
        and depth (only when calibrated) without overlapping text labels.
        """
        rgb = _to_rgb_colormap(base_frame, colormap=colormap, vmin=vmin, vmax=vmax)
        h, w = rgb.shape[:2]
        meas_by_id = {m.defect_id: m for m in measurements} if measurements else {}

        line_w = 2 if max(h, w) >= 400 else 1
        font_sc = 0.42 if max(h, w) >= 400 else 0.30
        occupied: List[Tuple[int, int, int, int]] = []

        # Translucent mask tint layer
        tint = rgb.copy()
        for inst in instances:
            did = int(inst["defect_id"])
            col = _color_for_id(did)
            pm = inst.get("pixel_mask")
            if pm is not None and pm.shape == (h, w):
                tint[pm] = col
        if mask_alpha > 0 and instances:
            rgb = cv2.addWeighted(tint, mask_alpha, rgb, 1.0 - mask_alpha, 0)

        for inst in instances:
            did = int(inst["defect_id"])
            col = _color_for_id(did)
            x, y, bw, bh = inst["bbox"]
            cnt = inst["contour"]
            m = meas_by_id.get(did)
            status = inst.get("detection_status", getattr(m, "detection_status", "Potential Anomaly"))
            is_potential = (status != "Confirmed Defect")

            cv2.drawContours(rgb, [cnt], -1, col, line_w)
            if draw_circles:
                (fcx, fcy), rad = cv2.minEnclosingCircle(cnt)
                cv2.circle(rgb, (int(round(fcx)), int(round(fcy))), max(2, int(round(rad))), col, line_w)
            else:
                cv2.rectangle(rgb, (x, y), (x + bw, y + bh), col, line_w)

            if m is not None:
                cx, cy = int(round(m.centroid_x_px)), int(round(m.centroid_y_px))
            else:
                M = cv2.moments(cnt)
                cx = int(M["m10"] / M["m00"]) if M["m00"] > 0 else x + bw // 2
                cy = int(M["m01"] / M["m00"]) if M["m00"] > 0 else y + bh // 2

            csz = 4 if max(h, w) >= 400 else 2
            cv2.line(rgb, (cx - csz, cy), (cx + csz, cy), (255, 255, 255), 1)
            cv2.line(rgb, (cx, cy - csz), (cx, cy + csz), (255, 255, 255), 1)

            tag = f"D{did}" + ("?" if is_potential else "")
            if show_detailed_labels and m is not None and max(h, w) >= 360:
                size_str = f"{m.equivalent_diameter_mm:.1f}mm" if m.equivalent_diameter_mm is not None else f"{m.equivalent_diameter_px:.1f}px"
                c_str = f"dT={m.max_thermal_contrast:.2f}" if m.max_thermal_contrast is not None else ""
                z_str = f"z={m.depth_mm:.2f}mm" if m.depth_mm is not None else ""
                detail = " ".join(p for p in [f"{tag} ({cx},{cy}) {size_str}", c_str, z_str] if p)
                DefectLocalizer._draw_compact_tag(rgb, detail, (x, y), col, font_sc, occupied)
            else:
                DefectLocalizer._draw_compact_tag(rgb, tag, (x, y), col, font_sc, occupied)

        return rgb

    @classmethod
    def render_report_card(
        cls,
        base_frame: np.ndarray,
        instances: List[Dict[str, Any]],
        measurements: List[Any],
        colormap: int = cv2.COLORMAP_INFERNO,
    ) -> np.ndarray:
        """
        Render a crisp, high-resolution annotated IR figure with a clean side legend
        displaying Defect ID, center coordinates, physical size (or px), max thermal contrast,
        confidence, status, and depth (if calibrated). Exact coordinate scaling guaranteed.
        """
        h, w = base_frame.shape[:2]
        scale = max(1, int(np.ceil(520.0 / max(w, 1))))
        up_w, up_h = w * scale, h * scale
        base_rgb = _to_rgb_colormap(base_frame, colormap=colormap)
        up_rgb = cv2.resize(base_rgb, (up_w, up_h), interpolation=cv2.INTER_NEAREST)
        meas_by_id = {m.defect_id: m for m in measurements}

        for inst in instances:
            did = int(inst["defect_id"])
            col = _color_for_id(did)
            m = meas_by_id.get(did)
            cnt_up = (inst["contour"].astype(np.float32) * scale).astype(np.int32)
            cv2.drawContours(up_rgb, [cnt_up], -1, col, 2)
            (fcx, fcy), rad = cv2.minEnclosingCircle(inst["contour"])
            ccx, ccy, crad = int(round(fcx * scale)), int(round(fcy * scale)), max(4, int(round(rad * scale)))
            cv2.circle(up_rgb, (ccx, ccy), crad, col, 2)
            cv2.line(up_rgb, (ccx - 6, ccy), (ccx + 6, ccy), (255, 255, 255), 1)
            cv2.line(up_rgb, (ccx, ccy - 6), (ccx, ccy + 6), (255, 255, 255), 1)
            _draw_label_with_bg(up_rgb, f"D{did}", (ccx - crad, ccy - crad - 6), col, font_scale=0.52, thickness=1)

        # Clean side legend panel
        panel_w = 340
        canvas = np.full((max(up_h, 120 + 48 * max(1, len(measurements))), up_w + panel_w, 3), (14, 20, 36), dtype=np.uint8)
        canvas[:up_h, :up_w] = up_rgb
        cv2.putText(canvas, "Detected Defects", (up_w + 14, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (0, 220, 255), 1, cv2.LINE_AA)
        cv2.line(canvas, (up_w + 14, 38), (up_w + panel_w - 14, 38), (45, 65, 100), 1)

        y_cursor = 60
        if not measurements:
            cv2.putText(canvas, "No defects detected.", (up_w + 14, y_cursor), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (200, 210, 230), 1, cv2.LINE_AA)
        for m in measurements:
            col = _color_for_id(m.defect_id)
            cv2.rectangle(canvas, (up_w + 14, y_cursor - 11), (up_w + 26, y_cursor + 1), col, -1)
            status_short = "Confirmed" if m.detection_status == "Confirmed Defect" else "Potential"
            size_s = f"{m.equivalent_diameter_mm:.2f} mm" if m.equivalent_diameter_mm is not None else f"{m.equivalent_diameter_px:.1f} px"
            c_s = f"{m.max_thermal_contrast:.3f}" if m.max_thermal_contrast is not None else "N/A"
            z_s = f"{m.depth_mm:.2f} mm" if m.depth_mm is not None else "Uncal."
            cv2.putText(canvas, f"D{m.defect_id} [{status_short}] conf={m.confidence_score:.2f}", (up_w + 34, y_cursor), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (240, 244, 255), 1, cv2.LINE_AA)
            cv2.putText(canvas, f"  Center: ({m.centroid_x_px:.1f}, {m.centroid_y_px:.1f}) px | Size: {size_s}", (up_w + 14, y_cursor + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (180, 200, 225), 1, cv2.LINE_AA)
            cv2.putText(canvas, f"  Max dT: {c_s} | Depth: {z_s}", (up_w + 14, y_cursor + 31), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (180, 200, 225), 1, cv2.LINE_AA)
            y_cursor += 50

        return canvas

    @staticmethod
    def render_segmentation_mask(labeled_mask: np.ndarray) -> np.ndarray:
        """Render color-coded RGB segmentation mask with a unique color for each Defect ID."""
        h, w = labeled_mask.shape
        rgb = np.zeros((h, w, 3), dtype=np.uint8)
        rgb[:, :] = (16, 20, 32)  # Dark slate background
        for did in sorted(int(v) for v in np.unique(labeled_mask) if v > 0):
            rgb[labeled_mask == did] = _color_for_id(did)
        return rgb

    @classmethod
    def render_diagnostic_suite(
        cls,
        original_frame: np.ndarray,
        max_contrast_map: np.ndarray,
        anomaly_prob_map: np.ndarray,
        labeled_mask: np.ndarray,
        instances: List[Dict[str, Any]],
        measurements: List[Any],
    ) -> Dict[str, np.ndarray]:
        """
        Generate all 6 required visual outputs at exact original spatial resolution (H, W, 3):
          1. original_ir
          2. max_contrast
          3. anomaly_map
          4. segmentation_mask
          5. annotated_ir
          6. numbered_boxes
        """
        original_ir = _to_rgb_colormap(original_frame, colormap=cv2.COLORMAP_INFERNO)
        max_contrast = _to_rgb_colormap(max_contrast_map, colormap=cv2.COLORMAP_PLASMA, use_percentiles=True)
        # Fixed [0, 1] scale for anomaly probability map so sound panels visually stay dark!
        anomaly_map = _to_rgb_colormap(anomaly_prob_map, colormap=cv2.COLORMAP_TURBO, vmin=0.0, vmax=1.0, use_percentiles=False)
        segmentation_mask = cls.render_segmentation_mask(labeled_mask)
        annotated_ir = cls.render_annotated_overlay(
            original_frame, instances, measurements, colormap=cv2.COLORMAP_INFERNO, draw_circles=False, show_detailed_labels=False, mask_alpha=0.22
        )
        numbered_boxes = cls.render_annotated_overlay(
            original_frame, instances, measurements, colormap=cv2.COLORMAP_INFERNO, draw_circles=True, show_detailed_labels=True, mask_alpha=0.10
        )
        return {
            "original_ir": original_ir,
            "max_contrast": max_contrast,
            "anomaly_map": anomaly_map,
            "segmentation_mask": segmentation_mask,
            "annotated_ir": annotated_ir,
            "numbered_boxes": numbered_boxes,
        }
