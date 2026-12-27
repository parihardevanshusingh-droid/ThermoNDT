"""ThermoNDT Reporting Module: CSV, Excel, PDF & Intermediate Diagnostic Exports."""
import io
import json
import os
from dataclasses import asdict
from typing import List, Dict, Any, Optional
import numpy as np
import pandas as pd
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet

from physics_informed.depth_estimation import DEPTH_UNAVAILABLE_MSG


def measurements_to_dataframe(measurements: List[Any]) -> pd.DataFrame:
    """Convert DefectMeasurement list into a clean display/export DataFrame (one row per defect)."""
    if not measurements:
        return pd.DataFrame()
    rows = []
    for m in measurements:
        d = asdict(m)
        rows.append({
            "Defect ID": d["defect_id"],
            "Status": d.get("detection_status", "Potential Anomaly"),
            "Category": d["category"],
            "Confidence": round(float(d["confidence_score"]), 3),
            "Centroid X (px)": round(float(d["centroid_x_px"]), 2),
            "Centroid Y (px)": round(float(d["centroid_y_px"]), 2),
            "Centroid X (mm)": round(float(d["centroid_x_mm"]), 2) if d.get("centroid_x_mm") is not None else "Uncalibrated",
            "Centroid Y (mm)": round(float(d["centroid_y_mm"]), 2) if d.get("centroid_y_mm") is not None else "Uncalibrated",
            "BBox (x,y,w,h px)": f"({d['bbox_x_px']}, {d['bbox_y_px']}, {d['bbox_width_px']}, {d['bbox_height_px']})",
            "Area (px)": d["area_px"],
            "Length (px)": round(d["length_px"], 2),
            "Width (px)": round(d["width_px"], 2),
            "Eq. Circular Diam (px)": round(d["equivalent_diameter_px"], 2),
            "Area (mm²)": round(d["area_mm2"], 2) if d["area_mm2"] is not None else "Uncalibrated",
            "Length (mm)": round(d["length_mm"], 2) if d["length_mm"] is not None else "Uncalibrated",
            "Width (mm)": round(d["width_mm"], 2) if d["width_mm"] is not None else "Uncalibrated",
            "Eq. Circular Diam (mm)": round(d["equivalent_diameter_mm"], 2) if d["equivalent_diameter_mm"] is not None else "Uncalibrated",
            "Max Temp": round(d["max_temperature"], 3) if d.get("max_temperature") is not None else "N/A",
            "Max Thermal Contrast": round(d["max_thermal_contrast"], 4) if d.get("max_thermal_contrast") is not None else "N/A",
            "Mean Thermal Contrast": round(d["mean_thermal_contrast"], 4) if d.get("mean_thermal_contrast") is not None else "N/A",
            "Time to Peak (s)": round(d["time_to_peak_s"], 3) if d.get("time_to_peak_s") is not None else "N/A",
            "Temporal Persistence": round(d["temporal_persistence"], 3) if d.get("temporal_persistence") is not None else "N/A",
            "Longest Run (frames)": d["longest_run_frames"] if d.get("longest_run_frames") is not None else "N/A",
            "Ring SNR (dB)": round(d["snr_db"], 2) if d["snr_db"] is not None else "N/A",
            "Est. Depth (mm)": round(d["depth_mm"], 3) if d["depth_mm"] is not None else DEPTH_UNAVAILABLE_MSG if "calibration data required" in str(d.get("depth_status", "")) else "Unidentifiable",
            "Uncertainty (±mm)": round(d["depth_uncertainty_mm"], 3) if d["depth_uncertainty_mm"] is not None else "N/A",
            "Depth Basis": d["depth_method"],
            "Rel. Area (%)": round(d["relative_area_pct"], 2),
            "Evidence Notes": d.get("evidence_notes", ""),
        })
    return pd.DataFrame(rows)


def rejected_candidates_to_dataframe(rejected_candidates: List[Dict[str, Any]]) -> pd.DataFrame:
    """Convert rejected candidate regions into a transparent diagnostic DataFrame."""
    if not rejected_candidates:
        return pd.DataFrame()
    return pd.DataFrame(rejected_candidates)


def export_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def export_excel_bytes(
    df: pd.DataFrame,
    metadata_dict: Dict[str, Any],
    rejected_df: Optional[pd.DataFrame] = None
) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        if df.empty:
            pd.DataFrame([{"Message": "No defects detected"}]).to_excel(writer, sheet_name="Defect_Measurements", index=False)
        else:
            df.to_excel(writer, sheet_name="Defect_Measurements", index=False)
        meta_df = pd.DataFrame(list(metadata_dict.items()), columns=["Attribute", "Value"])
        meta_df.to_excel(writer, sheet_name="Inspection_Metadata", index=False)
        if rejected_df is not None and not rejected_df.empty:
            rejected_df.to_excel(writer, sheet_name="Rejected_Candidates", index=False)
    buf.seek(0)
    return buf.read()


def export_pdf_bytes(
    df: pd.DataFrame,
    metadata_dict: Dict[str, Any],
    overlay_rgb: Optional[np.ndarray] = None
) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("ThermoNDT – Automated Infrared Inspection Report", styles["Title"]))
    elements.append(Spacer(1, 10))
    elements.append(Paragraph("Inspection Summary & Metadata", styles["Heading2"]))

    meta_rows = [["Parameter", "Value"]] + [[str(k), str(v)] for k, v in metadata_dict.items()]
    t_meta = Table(meta_rows, colWidths=[180, 340])
    t_meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#121E3A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
    ]))
    elements.append(t_meta)
    elements.append(Spacer(1, 14))

    if overlay_rgb is not None:
        elements.append(Paragraph("Annotated Defect Detection Overlay", styles["Heading2"]))
        img_buf = io.BytesIO()
        Image.fromarray(overlay_rgb).save(img_buf, format="PNG")
        img_buf.seek(0)
        elements.append(RLImage(img_buf, width=420, height=300, kind="proportional"))
        elements.append(Spacer(1, 12))

    elements.append(Paragraph("Detected Defect Quantitative Metrology", styles["Heading2"]))
    if df.empty:
        elements.append(Paragraph("No anomalies passed spatiotemporal defect verification criteria.", styles["Normal"]))
    else:
        cols = ["Defect ID", "Status", "Confidence", "Eq. Circular Diam (mm)", "Max Thermal Contrast", "Est. Depth (mm)", "Ring SNR (dB)"]
        avail = [c for c in cols if c in df.columns]
        sub = df[avail]
        tbl_data = [avail] + sub.astype(str).values.tolist()
        t_def = Table(tbl_data, repeatRows=1)
        t_def.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#121E3A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ]))
        elements.append(t_def)

    elements.append(Spacer(1, 12))
    elements.append(Paragraph(
        "Note: Depth estimation requires calibrated material diffusivity and/or experimentally measured step-wedge calibration data.",
        styles["Italic"]
    ))

    doc.build(elements)
    buf.seek(0)
    return buf.read()


def save_intermediate_results(
    output_dir: str,
    measurements: List[Any],
    metadata_dict: Dict[str, Any],
    diagnostic_images: Dict[str, np.ndarray],
    detection_result: Any,
    pixel_analysis: Any,
    extra_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """
    Save complete audit trail: CSV, Excel, PDF, all 6 diagnostic PNGs, rejected candidates CSV,
    intermediate 2D arrays (.npz), per-defect thermal curves (.npz), and summary JSON.
    """
    os.makedirs(output_dir, exist_ok=True)
    saved: Dict[str, str] = {}

    df = measurements_to_dataframe(measurements)
    rej_df = rejected_candidates_to_dataframe(getattr(detection_result, "rejected_candidates", []))

    csv_path = os.path.join(output_dir, "defect_report.csv")
    with open(csv_path, "wb") as f:
        f.write(export_csv_bytes(df))
    saved["csv_report"] = csv_path

    xlsx_path = os.path.join(output_dir, "defect_report.xlsx")
    with open(xlsx_path, "wb") as f:
        f.write(export_excel_bytes(df, metadata_dict, rejected_df=rej_df))
    saved["excel_report"] = xlsx_path

    pdf_path = os.path.join(output_dir, "defect_report.pdf")
    overlay_img = diagnostic_images.get("numbered_boxes")
    if overlay_img is None:
        overlay_img = diagnostic_images.get("annotated_ir")
    with open(pdf_path, "wb") as f:
        f.write(export_pdf_bytes(df, metadata_dict, overlay_rgb=overlay_img))
    saved["pdf_report"] = pdf_path

    if not rej_df.empty:
        rej_path = os.path.join(output_dir, "rejected_candidates.csv")
        rej_df.to_csv(rej_path, index=False)
        saved["rejected_candidates_csv"] = rej_path

    # Save all 6 visualization PNGs
    for idx, (key, img) in enumerate(diagnostic_images.items(), start=1):
        img_path = os.path.join(output_dir, f"{idx:02d}_{key}.png")
        Image.fromarray(img).save(img_path)
        saved[f"img_{key}"] = img_path

    # Save intermediate 2D maps for traceability
    maps_path = os.path.join(output_dir, "intermediate_maps.npz")
    np.savez_compressed(
        maps_path,
        initial_temp=pixel_analysis.initial_temp_map,
        max_temp=pixel_analysis.max_temp_map,
        min_temp=pixel_analysis.min_temp_map,
        max_local_contrast=pixel_analysis.max_local_contrast_map,
        mean_local_contrast=pixel_analysis.mean_local_contrast_map,
        time_to_peak_contrast=pixel_analysis.time_to_peak_contrast_map,
        heating_rate=pixel_analysis.heating_rate_map,
        cooling_rate=pixel_analysis.cooling_rate_map,
        decay_ratio=pixel_analysis.decay_ratio_map,
        temporal_persistence=pixel_analysis.temporal_persistence_map,
        spatial_coherence=pixel_analysis.spatial_coherence_map,
        anomaly_score=detection_result.anomaly_score_map,
        anomaly_probability=detection_result.anomaly_probability_map,
        candidate_mask=detection_result.candidate_mask.astype(np.uint8),
        final_labeled_mask=detection_result.labeled_mask,
    )
    saved["intermediate_maps_npz"] = maps_path

    # Save per-defect thermal curves
    curves_payload: Dict[str, np.ndarray] = {"cooling_time_s": pixel_analysis.cooling_time}
    for inst in detection_result.instances:
        did = inst["defect_id"]
        if "thermal_response_curve" in inst:
            curves_payload[f"defect_{did}_temp"] = inst["thermal_response_curve"]
        if "local_contrast_curve" in inst:
            curves_payload[f"defect_{did}_local_contrast"] = inst["local_contrast_curve"]
        if "sound_ring_curve" in inst:
            curves_payload[f"defect_{did}_sound_ring_delta"] = inst["sound_ring_curve"]
    curves_path = os.path.join(output_dir, "thermal_curves.npz")
    np.savez_compressed(curves_path, **curves_payload)
    saved["thermal_curves_npz"] = curves_path

    summary_payload = {
        "metadata": metadata_dict,
        "detection_summary": getattr(detection_result, "summary", {}),
        "extra": extra_summary or {},
    }
    summary_path = os.path.join(output_dir, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary_payload, f, indent=2, default=str)
    saved["summary_json"] = summary_path

    return saved
