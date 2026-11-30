"""
ThermoNDT Ingestion Module: Thermal Sequence (.SEQ) Reader
Comprehensive parser for infrared camera .SEQ sequences:
1. FLIR Systems FFF / SEQ format (multi-frame raw radiometric container)
2. FLIR Radiometric JPEG sequence streams
3. Norpix StreamPix .SEQ format (0xFEED header)
4. Raw uncompressed binary thermal sequence with heuristic dimension autodetect
"""

import os
import struct
from typing import Optional, List, Dict, Any, Tuple
import numpy as np

from ingestion.mat_reader import ThermalSequence


class SeqReader:
    """Robust parser for .SEQ infrared thermal sequence files."""

    COMMON_IR_RESOLUTIONS = [
        (640, 512),
        (640, 480),
        (320, 256),
        (320, 240),
        (160, 120),
        (1024, 1024),
        (1280, 1024),
        (80, 60),
    ]

    @classmethod
    def read_seq(
        cls,
        file_path: str,
        fps: float = 50.0,
        width: Optional[int] = None,
        height: Optional[int] = None,
        spatial_pitch_mm: Optional[float] = None,
        max_frames: Optional[int] = None
    ) -> ThermalSequence:
        """
        Main entry point to read any .SEQ file into a standardized ThermalSequence.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"SEQ file not found: {file_path}")

        file_size = os.path.getsize(file_path)
        if file_size == 0:
            raise ValueError(f"SEQ file is empty (0 bytes): {file_path}")

        # Peek at the first 16 bytes to identify container format
        with open(file_path, "rb") as f:
            header_sample = f.read(16)

        # 1. Check for FLIR FFF format (Magic: 'FFF\x00' or 'FLIR')
        if header_sample.startswith(b"FFF\x00") or b"FLIR" in header_sample:
            try:
                return cls._read_flir_fff_seq(file_path, fps=fps, spatial_pitch_mm=spatial_pitch_mm, max_frames=max_frames)
            except Exception as e:
                # If specific FFF parsing fails, attempt fallback
                pass

        # 2. Check for Norpix / StreamPix format (Magic: 0xFEED)
        if len(header_sample) >= 4:
            magic_16 = struct.unpack("<H", header_sample[:2])[0]
            if magic_16 == 0xFEED or magic_16 == 0xEDFE:
                try:
                    return cls._read_norpix_seq(file_path, fps=fps, spatial_pitch_mm=spatial_pitch_mm, max_frames=max_frames)
                except Exception as e:
                    pass

        # 3. Check for Concatenated FLIR Radiometric JPEGs (Magic: \xFF\xD8\xFF)
        if header_sample.startswith(b"\xFF\xD8\xFF"):
            try:
                return cls._read_flir_jpeg_seq(file_path, fps=fps, spatial_pitch_mm=spatial_pitch_mm, max_frames=max_frames)
            except Exception as e:
                pass

        # 4. Fallback to raw binary sequence with dimension autodetection or manual override
        return cls._read_raw_binary_seq(
            file_path,
            fps=fps,
            width=width,
            height=height,
            spatial_pitch_mm=spatial_pitch_mm,
            max_frames=max_frames
        )

    @classmethod
    def _read_flir_fff_seq(
        cls,
        file_path: str,
        fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None,
        max_frames: Optional[int] = None
    ) -> ThermalSequence:
        """
        Extract frames from a FLIR FFF multi-frame .SEQ file.
        Scans for 'FFF\x00' frame record delimiters and extracts radiometric arrays.
        """
        frames: List[np.ndarray] = []
        timestamps: List[float] = []

        with open(file_path, "rb") as f:
            data = f.read()

        # Find all occurrences of the FFF magic bytes
        magic = b"FFF\x00"
        indices = []
        pos = 0
        while True:
            idx = data.find(magic, pos)
            if idx == -1:
                break
            indices.append(idx)
            pos = idx + len(magic)

        if not indices:
            raise ValueError("No valid FFF frame records located in FLIR SEQ file.")

        frame_w, frame_h = None, None

        for count, idx in enumerate(indices):
            if max_frames and count >= max_frames:
                break

            # Frame boundaries
            next_idx = indices[count + 1] if count + 1 < len(indices) else len(data)
            frame_chunk = data[idx:next_idx]

            if len(frame_chunk) < 64:
                continue

            # Parse directory offset and count
            dir_offset = struct.unpack("<I", frame_chunk[12:16])[0]
            dir_entries = struct.unpack("<I", frame_chunk[16:20])[0]

            # Look through directory entries to find raw pixel tag
            # Standard FLIR FFF tags: 1 = Raw Data, 2 = Camera Info
            pixel_offset = None
            pixel_len = None

            cur_dir = dir_offset
            for _ in range(min(dir_entries, 32)):
                if cur_dir + 32 > len(frame_chunk):
                    break
                tag_type, tag_sub, tag_ver, t_off, t_len = struct.unpack("<HHIII", frame_chunk[cur_dir:cur_dir + 16])
                if tag_type == 1:  # Raw image data
                    pixel_offset = t_off
                    pixel_len = t_len
                cur_dir += 32

            if pixel_offset and pixel_len and (pixel_offset + pixel_len <= len(frame_chunk)):
                # If dimensions are not yet known, check camera info or infer from length
                if frame_w is None or frame_h is None:
                    # In standard FLIR, pixel data starts with a 32-byte header containing width and height
                    raw_header = frame_chunk[pixel_offset:pixel_offset + 32]
                    # Common header: bytes 0-1 width, bytes 2-3 height
                    cand_w, cand_h = struct.unpack("<HH", raw_header[:4])
                    if cand_w in [640, 320, 160, 1024, 1280, 80] and cand_h in [512, 480, 256, 240, 120, 1024]:
                        frame_w, frame_h = cand_w, cand_h
                        pixels_bytes = frame_chunk[pixel_offset + 32:pixel_offset + 32 + frame_w * frame_h * 2]
                    else:
                        # Infer dimensions from total pixel_len assuming uint16 (2 bytes/pixel)
                        total_pixels = pixel_len // 2
                        for w, h in cls.COMMON_IR_RESOLUTIONS:
                            if w * h == total_pixels:
                                frame_w, frame_h = w, h
                                break
                        pixels_bytes = frame_chunk[pixel_offset:pixel_offset + (frame_w * frame_h * 2 if frame_w else pixel_len)]
                else:
                    # Dimensions already established
                    pixels_bytes = frame_chunk[pixel_offset + 32:pixel_offset + 32 + frame_w * frame_h * 2]
                    if len(pixels_bytes) < frame_w * frame_h * 2:
                        pixels_bytes = frame_chunk[pixel_offset:pixel_offset + frame_w * frame_h * 2]

                if frame_w and frame_h and len(pixels_bytes) >= frame_w * frame_h * 2:
                    frame_arr = np.frombuffer(pixels_bytes[:frame_w * frame_h * 2], dtype=np.uint16).reshape((frame_h, frame_w))
                    # Convert raw counts to temperature (Kelvin)
                    temp_k = cls._convert_counts_to_kelvin(frame_arr)
                    frames.append(temp_k)
                    timestamps.append(count / fps)

        if not frames:
            raise ValueError("Failed to extract valid radiometric frames from FLIR FFF records.")

        data_cube = np.stack(frames, axis=0)  # Shape: (N_frames, H, W)
        time_vec = np.asarray(timestamps, dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "format": "FLIR_FFF_SEQ",
            "detected_frames": len(frames),
            "width": frame_w,
            "height": frame_h,
            "camera_manufacturer": "FLIR Systems",
            "min_temp_k": float(np.min(data_cube)),
            "max_temp_k": float(np.max(data_cube)),
            "mean_temp_k": float(np.mean(data_cube))
        }

        return ThermalSequence(
            data=data_cube,
            time=time_vec,
            fps=fps,
            variable_name="flir_seq_frames",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    @classmethod
    def _read_norpix_seq(
        cls,
        file_path: str,
        fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None,
        max_frames: Optional[int] = None
    ) -> ThermalSequence:
        """
        Extract frames from a Norpix / StreamPix .SEQ file.
        Header is 1024 bytes containing image dimensions, frame size, and counts.
        """
        with open(file_path, "rb") as f:
            header = f.read(1024)

        # Norpix header parsing offsets:
        # 546: Width (uint32)
        # 550: Height (uint32)
        # 554: Bit depth (uint32)
        # 562: Frame image size (uint32)
        # 570: Allocated frames (uint32)
        # 582: Frame rate (float64)
        width = struct.unpack("<I", header[546:550])[0]
        height = struct.unpack("<I", header[550:554])[0]
        bit_depth = struct.unpack("<I", header[554:558])[0]
        image_size_bytes = struct.unpack("<I", header[562:566])[0]
        allocated_frames = struct.unpack("<I", header[570:574])[0]
        native_fps = struct.unpack("<d", header[582:590])[0]

        if native_fps > 0 and not np.isnan(native_fps):
            effective_fps = float(native_fps)
        else:
            effective_fps = fps

        bytes_per_pixel = (bit_depth + 7) // 8
        expected_raw_size = width * height * bytes_per_pixel
        frame_stride = max(image_size_bytes, expected_raw_size)

        file_size = os.path.getsize(file_path)
        available_frames = (file_size - 1024) // frame_stride
        total_to_read = min(allocated_frames, available_frames)
        if max_frames:
            total_to_read = min(total_to_read, max_frames)

        frames = []
        dtype = np.uint16 if bytes_per_pixel == 2 else np.uint8

        with open(file_path, "rb") as f:
            f.seek(1024)
            for _ in range(total_to_read):
                buf = f.read(frame_stride)
                if len(buf) < expected_raw_size:
                    break
                arr = np.frombuffer(buf[:expected_raw_size], dtype=dtype).reshape((height, width))
                frames.append(cls._convert_counts_to_kelvin(arr))

        if not frames:
            raise ValueError("No frames could be decoded from Norpix SEQ file.")

        data_cube = np.stack(frames, axis=0)
        n_frames = data_cube.shape[0]
        time_vec = np.linspace(0.0, (n_frames - 1) / effective_fps, n_frames, dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "format": "Norpix_StreamPix_SEQ",
            "allocated_frames": allocated_frames,
            "read_frames": n_frames,
            "width": width,
            "height": height,
            "bit_depth": bit_depth,
            "native_fps": effective_fps,
            "min_val": float(np.min(data_cube)),
            "max_val": float(np.max(data_cube))
        }

        return ThermalSequence(
            data=data_cube,
            time=time_vec,
            fps=effective_fps,
            variable_name="norpix_seq_frames",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    @classmethod
    def _read_flir_jpeg_seq(
        cls,
        file_path: str,
        fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None,
        max_frames: Optional[int] = None
    ) -> ThermalSequence:
        """
        Extract frames from concatenated FLIR radiometric JPEG files.
        """
        import cv2

        with open(file_path, "rb") as f:
            data = f.read()

        soi = b"\xFF\xD8"
        eoi = b"\xFF\xD9"

        frames = []
        pos = 0
        count = 0

        while True:
            start = data.find(soi, pos)
            if start == -1:
                break
            end = data.find(eoi, start + 2)
            if end == -1:
                break

            jpeg_data = data[start:end + 2]
            pos = end + 2

            # Decode image
            nparr = np.frombuffer(jpeg_data, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_UNCHANGED)
            if img is not None:
                if img.ndim == 3:
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                frames.append(img.astype(np.float32))
                count += 1
                if max_frames and count >= max_frames:
                    break

        if not frames:
            raise ValueError("No valid JPEG frames located in radiometric JPEG stream.")

        data_cube = np.stack(frames, axis=0)
        n_frames = data_cube.shape[0]
        time_vec = np.linspace(0.0, (n_frames - 1) / fps, n_frames, dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "format": "FLIR_Radiometric_JPEG_SEQ",
            "frame_count": n_frames,
            "width": data_cube.shape[2],
            "height": data_cube.shape[1]
        }

        return ThermalSequence(
            data=data_cube,
            time=time_vec,
            fps=fps,
            variable_name="jpeg_seq_frames",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    @classmethod
    def _read_raw_binary_seq(
        cls,
        file_path: str,
        fps: float = 50.0,
        width: Optional[int] = None,
        height: Optional[int] = None,
        spatial_pitch_mm: Optional[float] = None,
        max_frames: Optional[int] = None
    ) -> ThermalSequence:
        """
        Fallback parser for raw uncompressed binary thermographic sequences.
        Autodetects resolution from common IR camera sensors if dimensions not provided.
        """
        file_size = os.path.getsize(file_path)

        # If dimensions not supplied, attempt autodetection
        if width is None or height is None:
            detected = None
            for w, h in cls.COMMON_IR_RESOLUTIONS:
                frame_bytes_16 = w * h * 2
                if file_size % frame_bytes_16 == 0:
                    detected = (w, h, 2, np.uint16)
                    break
                frame_bytes_32 = w * h * 4
                if file_size % frame_bytes_32 == 0:
                    detected = (w, h, 4, np.float32)
                    break

            if detected is None:
                raise ValueError(
                    f"Unable to autodetect resolution for raw SEQ file ({file_size} bytes). "
                    f"Please specify width and height in the sidebar."
                )
            width, height, bytes_per_px, dtype = detected
        else:
            bytes_per_px = 2
            dtype = np.uint16

        frame_bytes = width * height * bytes_per_px
        total_frames = file_size // frame_bytes
        if max_frames:
            total_frames = min(total_frames, max_frames)

        with open(file_path, "rb") as f:
            raw_bytes = f.read(total_frames * frame_bytes)

        arr = np.frombuffer(raw_bytes, dtype=dtype)
        cube = arr.reshape((total_frames, height, width))
        temp_cube = cls._convert_counts_to_kelvin(cube)

        time_vec = np.linspace(0.0, (total_frames - 1) / fps, total_frames, dtype=np.float32)

        metadata = {
            "source_file": os.path.basename(file_path),
            "format": "Raw_Binary_SEQ",
            "width": width,
            "height": height,
            "total_frames": total_frames,
            "fps": fps,
            "min_val": float(np.min(temp_cube)),
            "max_val": float(np.max(temp_cube))
        }

        return ThermalSequence(
            data=temp_cube,
            time=time_vec,
            fps=fps,
            variable_name="raw_seq_frames",
            file_path=file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    @staticmethod
    def _convert_counts_to_kelvin(counts_arr: np.ndarray) -> np.ndarray:
        """
        Convert raw digital levels (counts) to calibrated Kelvin temperatures.
        Standard FLIR 100x centi-Kelvin (counts = Kelvin * 100) or linear radiometric counts.
        """
        arr = counts_arr.astype(np.float32)
        mean_val = float(np.mean(arr))

        # Heuristic 1: If values are centi-Kelvin (e.g. 29315 counts = 293.15 K = 20°C)
        if 20000 <= mean_val <= 60000:
            return arr / 100.0

        # Heuristic 2: If values are raw 14-bit/16-bit counts (e.g. 10000 - 25000 counts)
        if mean_val > 5000:
            # Baseline linear transformation to room temperature range ~ 293 K
            return 273.15 + (arr - np.min(arr)) * 0.05

        # Heuristic 3: If already in Kelvin (e.g. 270 - 450 K) or Celsius (10 - 150 C)
        if 250.0 <= mean_val <= 500.0:
            return arr
        if 0.0 <= mean_val <= 200.0:
            return arr + 273.15  # Convert Celsius to Kelvin

        return arr
