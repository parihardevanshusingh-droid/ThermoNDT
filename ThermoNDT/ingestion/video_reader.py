"""
ThermoNDT Ingestion Module: Thermal Video Reader
Supports AVI, MP4, and standard video containers via OpenCV.
"""

import os
from typing import Optional, List, Dict, Any
import numpy as np
import cv2

from ingestion.mat_reader import ThermalSequence


class VideoSequenceReader:
    """Reader for thermal video files (AVI, MP4, MOV)."""

    @staticmethod
    def read_video(
        file_path: str,
        max_frames: Optional[int] = None,
        spatial_pitch_mm: Optional[float] = None
    ) -> ThermalSequence:
        """
        Extract thermal video frames into a standardized ThermalSequence.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Video file not found: {file_path}")

        cap = cv2.VideoCapture(file_path)
        if not cap.isOpened():
            raise ValueError(f"Failed to open video file: {file_path}")

        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0 or np.isnan(fps):
            fps = 30.0  # Fallback default

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        frames: List[np.ndarray] = []
        count = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            # Convert 3-channel BGR to single-channel intensity
            if frame.ndim == 3:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            else:
                gray = frame

            frames.append(gray.astype(np.float32))
            count += 1
            if max_frames and count >= max_frames:
                break

        cap.release()

        if not frames:
            raise ValueError(f"No valid frames could be decoded from video: {file_path}")

        data = np.stack(frames, axis=0)  # Shape: (N_frames, H, W)
        n_frames = data.shape[0]
        time = np.linspace(0.0, (n_frames - 1) / fps, n_frames, dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "total_video_frames": total_frames,
            "decoded_frames": n_frames,
            "native_fps": fps,
            "width": width,
            "height": height,
            "is_video": True
        }

        return ThermalSequence(
            data=data,
            time=time,
            fps=fps,
            variable_name="video_frames",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )
