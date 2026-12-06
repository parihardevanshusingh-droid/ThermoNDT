"""ThermoNDT Reporting Module: CSV, Excel, and PDF Inspection Reports."""
import io
from dataclasses import asdict
from typing import List, Dict, Any, Optional
import numpy as np
import pandas as pd
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet


def measurements_to_dataframe(measurements: List[Any]) -> pd.DataFrame:
    """Convert DefectMeasurement list into a clean display/export DataFrame."""
    if not measurements:
        return pd.DataFrame()
    rows = []
    for m in measurements:
        d = asdict(m)
        rows.append({
            "Defect ID": d["defect_id"],
            "Category": d["category"],
            "Confidence": d["confidence_score"],
            "Centroid (px)": f"({d['centroid_x_px']:.1f}, {d['centroid_y_px']:.1f})",
            "BBox (x,y,w,h px)": f"({d['bbox_x_px']}, {d['bbox_y_px']}, {d['bbox_width_px']}, {d['bbox_height_px']})",
            "Area (px)": d["area_px"],
            "Length (px)": round(d["length_px"], 2),
            "Width (px)": round(d["width_px"], 2),
            "Eq. Diam (px)": round(d["equivalent_diameter_px"], 2),
            "Area (mm²)": round(d["area_mm2"], 2) if d["area_mm2"] is not None else "Uncalibrated",
            "Length (mm)": round(d["length_mm"], 2) if d["length_mm"] is not None else "Uncalibrated",
            "Width (mm)": round(d["width_mm"], 2) if d["width_mm"] is not None else "Uncalibrated",
            "Eq. Diam (mm)": round(d["equivalent_diameter_mm"], 2) if d["equivalent_diameter_mm"] is not None else "Uncalibrated",
            "Est. Depth (mm)": round(d["depth_mm"], 3) if d["depth_mm"] is not None else "Unidentifiable",
            "Uncertainty (±mm)": round(d["depth_uncertainty_mm"], 3) if d["depth_uncertainty_mm"] is not None else "N/A",
            "Depth Basis": d["depth_method"],
            "SNR (dB)": round(d["snr_db"], 2) if d["snr_db"] is not None else "N/A",
            "Rel. Area (%)": round(d["relative_area_pct"], 2),
        })
    return pd.DataFrame(rows)


def export_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def export_excel_bytes(df: pd.DataFrame, metadata_dict: Dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Defect_Measurements", index=False)
        meta_df = pd.DataFrame(list(metadata_dict.items()), columns=["Attribute", "Value"])
        meta_df.to_excel(writer, sheet_name="Inspection_Metadata", index=False)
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
        elements.append(Paragraph("No anomalies exceeded the detection threshold.", styles["Normal"]))
    else:
        cols = ["Defect ID", "Category", "Area (mm²)", "Length (mm)", "Width (mm)", "Est. Depth (mm)", "Uncertainty (±mm)", "SNR (dB)"]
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
        "Note: Depth estimates are derived from transient thermal diffusion physics (TSR/PPT/PINN) using configured material diffusivity and require experimental step-wedge validation before structural certification.",
        styles["Italic"]
    ))

    doc.build(elements)
    buf.seek(0)
    return buf.read()
