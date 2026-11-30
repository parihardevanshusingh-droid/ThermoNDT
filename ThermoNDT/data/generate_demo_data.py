"""
ThermoNDT Synthetic Demonstration Data Generator
Generates physically grounded synthetic pulsed thermography datasets based on
transient heat diffusion principles (1D semi-infinite model with 3D defect reflection).
Saves clearly labeled synthetic MATLAB .mat, TIFF stack, and ground-truth metadata.
"""

import os
from typing import Dict, Any, List
import numpy as np
import scipy.io as sio
from PIL import Image
import pandas as pd


def generate_synthetic_pulsed_thermography_dataset(
    output_dir: str = "C:/NDT Thermography/ThermoNDT/data/raw",
    annotations_dir: str = "C:/NDT Thermography/ThermoNDT/data/annotations",
    height: int = 120,
    width: int = 160,
    num_frames: int = 100,
    fps: float = 25.0,
    flash_frame_idx: int = 5,
    material_name: str = "CFRP"
) -> Dict[str, str]:
    """
    Generate synthetic pulsed thermography sequence based on Fourier heat diffusion.
    """
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(annotations_dir, exist_ok=True)

    dt = 1.0 / fps
    total_time = num_frames * dt
    time_vec = np.arange(num_frames, dtype=np.float32) * dt

    # Thermophysical properties for CFRP
    k_z = 0.75  # Through-thickness conductivity W/(m·K)
    rho = 1550.0  # kg/m³
    c_p = 1100.0  # J/(kg·K)
    alpha = k_z / (rho * c_p)  # Thermal diffusivity ≈ 4.4e-7 m²/s
    effusivity = (k_z * rho * c_p) ** 0.5  # W·s^0.5/(m²·K)

    ambient_temp = 293.15  # 20°C in Kelvin
    flash_energy_q = 6000.0  # J/m²

    # Initialize 3D temperature cube (H, W, N_frames)
    cube = np.ones((height, width, num_frames), dtype=np.float32) * ambient_temp

    # Realistic non-uniform flash illumination profile (Gaussian decay from center)
    y_coords, x_coords = np.mgrid[0:height, 0:width]
    cy, cx = height / 2.0, width / 2.0
    illumination_profile = np.exp(-((y_coords - cy) ** 2 + (x_coords - cx) ** 2) / (2.0 * (max(height, width) * 0.75) ** 2))
    illumination_profile = 0.8 + 0.2 * (illumination_profile / illumination_profile.max())

    # Ground truth defects definition
    # Coordinates in pixels, depth in mm, diameter in mm
    # Spatial resolution: 0.5 mm / pixel
    pixel_pitch_mm = 0.5

    defects = [
        {
            "defect_id": 1,
            "type": "Delamination",
            "center_x_px": 45,
            "center_y_px": 40,
            "diameter_mm": 8.0,
            "depth_mm": 0.6,
            "thermal_resistance": 0.05
        },
        {
            "defect_id": 2,
            "type": "Flat_Bottom_Void",
            "center_x_px": 115,
            "center_y_px": 45,
            "diameter_mm": 12.0,
            "depth_mm": 1.2,
            "thermal_resistance": 0.08
        },
        {
            "defect_id": 3,
            "type": "Porosity_Cluster",
            "center_x_px": 80,
            "center_y_px": 85,
            "diameter_mm": 10.0,
            "depth_mm": 1.8,
            "thermal_resistance": 0.04
        }
    ]

    # Pre-calculate spatial masks for each defect
    defect_masks = []
    for d in defects:
        radius_px = (d["diameter_mm"] / pixel_pitch_mm) / 2.0
        dist_sq = (x_coords - d["center_x_px"]) ** 2 + (y_coords - d["center_y_px"]) ** 2
        mask = dist_sq <= (radius_px ** 2)
        defect_masks.append((d, mask, radius_px))

    # Simulate temporal evolution
    for i in range(num_frames):
        if i < flash_frame_idx:
            # Baseline ambient pre-flash with small sensor noise
            noise = np.random.normal(0.0, 0.03, size=(height, width)).astype(np.float32)
            cube[:, :, i] = ambient_temp + noise
        else:
            t_post_flash = (i - flash_frame_idx + 1) * dt
            # 1D semi-infinite Dirac delta cooling solution
            # ΔT_sound = Q / (e * sqrt(pi * t))
            delta_t_sound = (flash_energy_q / (effusivity * np.sqrt(np.pi * t_post_flash))) * illumination_profile

            frame_temp = ambient_temp + delta_t_sound

            # Add defect thermal reflections: Lau & Almond finite 3D defect model
            for d, mask, r_px in defect_masks:
                z_meters = d["depth_mm"] * 1e-3
                # Reflection arrival time scaling
                reflection_decay = np.exp(-(z_meters ** 2) / (alpha * t_post_flash))
                # 3D lateral edge decay factor (defects with smaller radius attenuate faster)
                aspect_ratio_factor = min(1.0, (d["diameter_mm"] / d["depth_mm"]) / 5.0)
                delta_t_defect = 2.0 * delta_t_sound * reflection_decay * aspect_ratio_factor * d["thermal_resistance"] * 10.0

                frame_temp[mask] += delta_t_defect[mask]

            # Realistic high-frequency sensor noise (NETD ≈ 25 mK = 0.025 K)
            noise = np.random.normal(0.0, 0.025, size=(height, width)).astype(np.float32)
            cube[:, :, i] = frame_temp + noise

    # 1. Save MATLAB .mat file
    mat_filename = os.path.join(output_dir, "synthetic_cfrp_pulsed_thermography.mat")
    mat_payload = {
        "thermal_data": cube,  # Shape: (Height, Width, Frames)
        "time_vector": time_vec,
        "frame_rate": fps,
        "flash_frame_index": flash_frame_idx,
        "pixel_pitch_mm": pixel_pitch_mm,
        "specimen_material": material_name,
        "is_synthetic": 1,
        "dataset_label": "SIMULATED_DEMONSTRATION_ONLY"
    }
    sio.savemat(mat_filename, mat_payload, do_compression=True)

    # 2. Save multi-page 16-bit radiometric TIFF stack
    tiff_filename = os.path.join(output_dir, "synthetic_thermal_stack.tif")
    # Scale temperatures (e.g. 293 K to 320 K) into 16-bit counts (Kelvin * 100)
    tiff_frames = []
    for i in range(num_frames):
        counts = np.clip(cube[:, :, i] * 100.0, 0, 65535).astype(np.uint16)
        tiff_frames.append(Image.fromarray(counts))

    tiff_frames[0].save(
        tiff_filename,
        save_all=True,
        append_images=tiff_frames[1:],
        compression=None
    )

    # 3. Save ground-truth annotations CSV
    ann_filename = os.path.join(annotations_dir, "ground_truth_defects.csv")
    df_defects = pd.DataFrame(defects)
    df_defects.to_csv(ann_filename, index=False)

    # 4. Save thermal sequence container (.SEQ file)
    seq_filename = os.path.join(output_dir, "synthetic_thermal_sequence.seq")
    import struct
    header_1024 = bytearray(1024)
    # Magic 0xFEED (Norpix/StreamPix standard)
    struct.pack_into("<H", header_1024, 0, 0xFEED)
    struct.pack_into("<I", header_1024, 546, width)
    struct.pack_into("<I", header_1024, 550, height)
    struct.pack_into("<I", header_1024, 554, 16)  # 16-bit
    struct.pack_into("<I", header_1024, 558, 16)
    struct.pack_into("<I", header_1024, 562, width * height * 2)
    struct.pack_into("<I", header_1024, 570, num_frames)
    struct.pack_into("<d", header_1024, 582, float(fps))

    with open(seq_filename, "wb") as f_seq:
        f_seq.write(header_1024)
        for i in range(num_frames):
            counts = np.clip(cube[:, :, i] * 100.0, 0, 65535).astype(np.uint16)
            f_seq.write(counts.tobytes())

    return {
        "mat_file": mat_filename,
        "tiff_file": tiff_filename,
        "seq_file": seq_filename,
        "annotations_file": ann_filename
    }


if __name__ == "__main__":
    paths = generate_synthetic_pulsed_thermography_dataset()
    print("Synthetic demonstration dataset successfully generated:")
    for k, v in paths.items():
        print(f"  {k}: {v}")
