"""
ThermoNDT Ingestion Module: Image, TIFF Stack, and Tabular Reader
Supports single thermal images (PNG, JPEG), multi-page radiometric TIFF stacks,
and tabular CSV/Excel temperature files.
"""

import os
from typing import Optional, List, Dict, Any, Tuple
import numpy as np
import pandas as pd
from PIL import Image
import cv2

from ingestion.mat_reader import ThermalSequence


class ImageSequenceReader:
    """Reader for thermal images, TIFF stacks, and tabular CSV/Excel matrices."""

    @staticmethod
    def read_image(file_path: str, spatial_pitch_mm: Optional[float] = None) -> ThermalSequence:
        """
        Read a single thermal image (PNG, JPG, single-page TIFF, BMP).
        Preserves 16-bit radiometric values if available.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Image file not found: {file_path}")

        # Try reading with cv2.IMREAD_UNCHANGED to preserve 16-bit radiometric values
        img = cv2.imread(file_path, cv2.IMREAD_UNCHANGED)
        if img is None:
            # Fallback to PIL
            with Image.open(file_path) as pil_img:
                img = np.array(pil_img)

        if img.ndim == 3 and img.shape[2] == 3:
            # Convert 3-channel colorized thermal image to grayscale intensity
            # Note: Warns that colorized images may not be radiometric
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        data = img.astype(np.float32)[np.newaxis, :, :]  # Shape: (1, H, W)
        time = np.array([0.0], dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "is_single_image": True,
            "min_val": float(np.min(data)),
            "max_val": float(np.max(data)),
            "mean_val": float(np.mean(data))
        }

        return ThermalSequence(
            data=data,
            time=time,
            fps=1.0,
            variable_name="image",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    @staticmethod
    def read_tiff_stack(
        file_path: str,
        fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None
    ) -> ThermalSequence:
        """
        Read multi-page TIFF stacks containing temporal thermal sequences.
        Preserves 16-bit radiometric data across all pages.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"TIFF stack file not found: {file_path}")

        frames: List[np.ndarray] = []
        with Image.open(file_path) as img:
            n_pages = getattr(img, "n_frames", 1)
            for i in range(n_pages):
                img.seek(i)
                frame = np.array(img, dtype=np.float32)
                if frame.ndim == 3:
                    frame = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
                frames.append(frame)

        data = np.stack(frames, axis=0)  # Shape: (N_frames, H, W)
        n_frames = data.shape[0]
        time = np.linspace(0.0, (n_frames - 1) / fps, n_frames, dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "n_frames": n_frames,
            "is_tiff_stack": True,
            "min_val": float(np.min(data)),
            "max_val": float(np.max(data)),
            "mean_val": float(np.mean(data))
        }

        return ThermalSequence(
            data=data,
            time=time,
            fps=fps,
            variable_name="tiff_stack",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    @staticmethod
    def read_csv_or_excel(
        file_path: str,
        fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None
    ) -> ThermalSequence:
        """
        Read CSV or Excel files containing a 2D temperature field or tabular measurements.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Tabular file not found: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()
        if ext in [".xls", ".xlsx"]:
            df = pd.read_excel(file_path, header=None)
        else:
            df = pd.read_csv(file_path, header=None)

        # Drop entirely NaN rows or columns
        df = df.dropna(how="all").dropna(axis=1, how="all")
        arr = df.to_numpy(dtype=np.float32)

        # Represent as a single frame or time sequence
        if arr.ndim == 2:
            data = arr[np.newaxis, :, :]  # Shape: (1, H, W)
        else:
            data = arr

        time = np.array([0.0], dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "format": ext,
            "min_val": float(np.min(data)),
            "max_val": float(np.max(data))
        }

        return ThermalSequence(
            data=data,
            time=time,
            fps=fps,
            variable_name="tabular_data",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )
