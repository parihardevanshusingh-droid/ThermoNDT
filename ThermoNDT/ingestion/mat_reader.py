"""
ThermoNDT Ingestion Module: MAT File Reader
Supports MATLAB v4, v6, v7 (via scipy.io) and v7.3 (via h5py).
Autodetects 3D spatiotemporal thermal cubes, time vectors, and metadata.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any, Union
import numpy as np
import scipy.io as sio
import h5py


@dataclass
class ThermalSequence:
    """Standardized representation of a reconstructed thermal sequence."""
    data: np.ndarray  # Shape: (N_frames, Height, Width), float32 radiometric values
    time: np.ndarray  # Shape: (N_frames,), timestamps in seconds post-flash
    fps: float  # Acquisition frame rate in Hz
    variable_name: str  # Variable name extracted from MAT file
    file_path: str  # Source file path
    spatial_pitch_mm: Optional[float] = None  # mm per pixel if available
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def num_frames(self) -> int:
        return self.data.shape[0]

    @property
    def height(self) -> int:
        return self.data.shape[1]

    @property
    def width(self) -> int:
        return self.data.shape[2]

    @property
    def duration_seconds(self) -> float:
        if len(self.time) > 1:
            return float(self.time[-1] - self.time[0])
        return float(self.num_frames / self.fps) if self.fps > 0 else 0.0

    def get_frame(self, index: int) -> np.ndarray:
        """Return 2D temperature slice at given frame index."""
        if index < 0 or index >= self.num_frames:
            raise IndexError(f"Frame index {index} out of bounds (0 to {self.num_frames - 1})")
        return self.data[index, :, :]

    def get_pixel_history(self, y: int, x: int) -> Tuple[np.ndarray, np.ndarray]:
        """Return (time, temperature_vector) for a specific pixel (y, x)."""
        if not (0 <= y < self.height and 0 <= x < self.width):
            raise IndexError(f"Pixel coordinates ({y}, {x}) exceed frame dimensions ({self.height}, {self.width})")
        return self.time, self.data[:, y, x]


class MatReader:
    """Robust, flexible MATLAB .mat file reader supporting v4, v6, v7, and v7.3."""

    def __init__(self, file_path: str):
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"MAT file not found at path: {file_path}")
        self.file_path = file_path
        self.is_v73 = self._check_if_v73(file_path)
        self.variables_info: Dict[str, Dict[str, Any]] = {}
        self._inspect_file()

    @staticmethod
    def _check_if_v73(path: str) -> bool:
        """Check if MAT file is in HDF5 format (v7.3)."""
        try:
            return h5py.is_hdf5(path)
        except Exception:
            return False

    def _inspect_file(self) -> None:
        """Inspect and catalog all variables inside the MAT file."""
        self.variables_info.clear()

        if self.is_v73:
            with h5py.File(self.file_path, "r") as f:
                for k in f.keys():
                    item = f[k]
                    if isinstance(item, h5py.Dataset):
                        self.variables_info[k] = {
                            "shape": tuple(item.shape),
                            "dtype": str(item.dtype),
                            "ndim": item.ndim,
                            "type": "dataset"
                        }
                    elif isinstance(item, h5py.Group):
                        self.variables_info[k] = {
                            "shape": None,
                            "dtype": "group",
                            "ndim": None,
                            "type": "group"
                        }
        else:
            try:
                # Use whosmat to get variable shapes without loading large arrays into RAM
                vars_summary = sio.whosmat(self.file_path)
                for var_name, var_shape, var_dtype in vars_summary:
                    if not var_name.startswith("__"):
                        self.variables_info[var_name] = {
                            "shape": tuple(var_shape),
                            "dtype": str(var_dtype),
                            "ndim": len(var_shape),
                            "type": "array"
                        }
            except Exception as e:
                # Fallback to direct loadmat if whosmat fails
                mat_dict = sio.loadmat(self.file_path, struct_as_record=False, squeeze_me=False)
                for k, v in mat_dict.items():
                    if not k.startswith("__") and isinstance(v, np.ndarray):
                        self.variables_info[k] = {
                            "shape": tuple(v.shape),
                            "dtype": str(v.dtype),
                            "ndim": v.ndim,
                            "type": "array"
                        }

    def list_variables(self) -> Dict[str, Dict[str, Any]]:
        """Return catalog of available variables and their shapes."""
        return self.variables_info

    def autodetect_thermal_matrix(self) -> Optional[str]:
        """
        Identify the most likely thermal data matrix variable name.
        Looks for 3D numeric matrices, or 2D image arrays with thermal keywords.
        """
        candidate_names = [
            "data", "thermal", "sequence", "film", "movie", "cube",
            "T", "temperature", "raw", "images", "frames", "seq"
        ]

        # First pass: check for explicit keyword match among 3D arrays
        for cand in candidate_names:
            for var_name, info in self.variables_info.items():
                if cand in var_name.lower() and info.get("ndim") == 3:
                    return var_name

        # Second pass: pick the 3D array with the largest element count
        best_3d = None
        max_size = 0
        for var_name, info in self.variables_info.items():
            shape = info.get("shape")
            if shape and len(shape) == 3:
                size = np.prod(shape)
                if size > max_size:
                    max_size = size
                    best_3d = var_name

        if best_3d:
            return best_3d

        # Third pass: check 2D arrays if no 3D sequence found
        for var_name, info in self.variables_info.items():
            if info.get("ndim") == 2 and any(c in var_name.lower() for c in candidate_names):
                return var_name

        return None

    def autodetect_time_vector(self) -> Optional[str]:
        """Identify time vector or timestamp array variable name."""
        time_keywords = ["time", "t", "timestamp", "timestamps", "sampling", "time_sec"]
        for cand in time_keywords:
            for var_name, info in self.variables_info.items():
                if cand == var_name.lower() or (cand in var_name.lower() and info.get("ndim") in (1, 2)):
                    shape = info.get("shape")
                    if shape and (len(shape) == 1 or 1 in shape):
                        return var_name
        return None

    def read_sequence(
        self,
        variable_name: Optional[str] = None,
        time_variable: Optional[str] = None,
        default_fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None,
        axis_order: str = "auto"
    ) -> ThermalSequence:
        """
        Load and reconstruct the thermal sequence into standard (N_frames, H, W) format.
        Supports axis_order: 'auto', '(H, W, Frames)', '(Frames, H, W)', '(W, H, Frames)'.
        """
        if variable_name is None:
            variable_name = self.autodetect_thermal_matrix()
            if variable_name is None:
                raise ValueError(
                    f"Could not automatically detect thermal data variable. "
                    f"Available variables: {list(self.variables_info.keys())}. "
                    f"Please specify 'variable_name' explicitly."
                )

        if variable_name not in self.variables_info:
            raise KeyError(f"Variable '{variable_name}' not found in file: {list(self.variables_info.keys())}")

        raw_array = self._load_variable(variable_name)
        raw_array = np.asarray(raw_array, dtype=np.float32)

        # Reconstruct into standard (N_frames, Height, Width)
        standardized_data = self._standardize_cube_dimensions(raw_array, axis_order=axis_order)

        # Validate values
        if np.isnan(standardized_data).any() or np.isinf(standardized_data).any():
            # Interpolate or fill NaNs with median of valid entries
            valid_mask = np.isfinite(standardized_data)
            if not valid_mask.any():
                raise ValueError("Thermal matrix contains only NaN or Inf values.")
            fill_val = np.nanmedian(standardized_data)
            standardized_data = np.nan_to_num(standardized_data, nan=fill_val, posinf=fill_val, neginf=fill_val)

        n_frames = standardized_data.shape[0]

        # Load or generate time vector
        if time_variable is None:
            time_variable = self.autodetect_time_vector()

        if time_variable and time_variable in self.variables_info:
            time_arr = self._load_variable(time_variable).squeeze()
            if len(time_arr) == n_frames:
                time_vec = np.asarray(time_arr, dtype=np.float32)
                # Compute effective fps from time vector
                if len(time_vec) > 1:
                    dt = np.diff(time_vec)
                    mean_dt = float(np.mean(dt[dt > 0])) if (dt > 0).any() else (1.0 / default_fps)
                    fps = 1.0 / mean_dt if mean_dt > 0 else default_fps
                else:
                    fps = default_fps
            else:
                # Time vector length mismatch: fall back to calculated
                time_vec = np.linspace(0.0, (n_frames - 1) / default_fps, n_frames, dtype=np.float32)
                fps = default_fps
        else:
            time_vec = np.linspace(0.0, (n_frames - 1) / default_fps, n_frames, dtype=np.float32)
            fps = default_fps

        metadata = {
            "source_file": os.path.basename(self.file_path),
            "is_v73": self.is_v73,
            "raw_shape": self.variables_info[variable_name]["shape"],
            "raw_dtype": self.variables_info[variable_name]["dtype"],
            "min_temperature": float(np.min(standardized_data)),
            "max_temperature": float(np.max(standardized_data)),
            "mean_temperature": float(np.mean(standardized_data))
        }

        return ThermalSequence(
            data=standardized_data,
            time=time_vec,
            fps=fps,
            variable_name=variable_name,
            file_path=self.file_path,
            spatial_pitch_mm=spatial_pitch_mm,
            metadata=metadata
        )

    def _load_variable(self, var_name: str) -> np.ndarray:
        """Internal helper to load a variable regardless of MAT format."""
        if self.is_v73:
            with h5py.File(self.file_path, "r") as f:
                val = f[var_name][()]
                # HDF5 stores in C-order (which transposes MATLAB Fortran-order arrays)
                return np.transpose(val) if val.ndim >= 2 else val
        else:
            mat_dict = sio.loadmat(self.file_path, variable_names=[var_name], squeeze_me=False)
            return mat_dict[var_name]

    @staticmethod
    def _standardize_cube_dimensions(arr: np.ndarray, axis_order: str = "auto") -> np.ndarray:
        """
        Standardize array to shape (N_frames, Height, Width).
        Handles formats:
          - '(H, W, Frames)' -> permute (2, 0, 1)
          - '(W, H, Frames)' -> permute (2, 1, 0)
          - '(Frames, H, W)' -> keep as (0, 1, 2)
          - 'auto'           -> infer using common IR sensor shapes or axis lengths
        """
        if arr.ndim == 2:
            return arr[np.newaxis, :, :]

        if arr.ndim == 3:
            if axis_order == "(H, W, Frames)":
                return np.transpose(arr, (2, 0, 1))
            if axis_order == "(W, H, Frames)":
                return np.transpose(arr, (2, 1, 0))
            if axis_order == "(Frames, H, W)":
                return arr

            d0, d1, d2 = arr.shape
            common_widths = {640, 512, 384, 320, 256, 160, 1280, 1024}
            common_heights = {512, 480, 288, 256, 240, 120, 1024, 720}
            # Standard MATLAB export is (H, W, N_t)
            if (d0 in common_heights and d1 in common_widths) or (d2 > d0 and d2 > d1):
                return np.transpose(arr, (2, 0, 1))
            # Standard Python/NumPy export is (N_t, H, W)
            if (d1 in common_heights and d2 in common_widths) or (d0 > d1 and d0 > d2):
                return arr
            # Default fallback: assume MATLAB (H, W, N_t)
            return np.transpose(arr, (2, 0, 1))

        raise ValueError(f"Unsupported array dimensionality: {arr.ndim}. Expected 2D or 3D thermal array.")
