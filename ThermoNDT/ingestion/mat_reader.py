"""
ThermoNDT Ingestion Module: MAT File Reader & Dimension Interpretation Engine
Supports MATLAB v4, v6, v7 (via scipy.io) and v7.3 (via h5py).
Provides reliable axis identification (distinguishing spatial Width/Height from Temporal frames),
handles 2D, 3D, 4D, and singleton dimensions, and allows explicit manual axis configuration.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import scipy.io as sio
import h5py


@dataclass
class ThermalSequence:
    """Standardized representation of a reconstructed thermal sequence: (N_frames, Height, Width)."""
    data: np.ndarray  # Shape: (N_frames, Height, Width), float32 values
    time: np.ndarray  # Shape: (N_frames,), timestamps in seconds post-flash
    fps: float  # Acquisition frame rate in Hz
    variable_name: str  # Variable name extracted from MAT file
    file_path: str  # Source file path
    spatial_pitch_mm: Optional[float] = None  # mm per pixel if calibrated
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def num_frames(self) -> int:
        return int(self.data.shape[0])

    @property
    def height(self) -> int:
        return int(self.data.shape[1])

    @property
    def width(self) -> int:
        return int(self.data.shape[2])

    @property
    def duration_seconds(self) -> float:
        if len(self.time) > 1:
            return float(self.time[-1] - self.time[0])
        return float(self.num_frames / self.fps) if self.fps > 0 else 0.0

    def get_frame(self, index: int) -> np.ndarray:
        """Return 2D temperature slice of shape (Height, Width) at given frame index."""
        if index < 0 or index >= self.num_frames:
            raise IndexError(f"Frame index {index} out of bounds (0 to {self.num_frames - 1})")
        return self.data[index, :, :]

    def get_pixel_history(self, y: int, x: int) -> Tuple[np.ndarray, np.ndarray]:
        """Return (time, temperature_vector) for pixel (y, x)."""
        if not (0 <= y < self.height and 0 <= x < self.width):
            raise IndexError(f"Pixel coordinates ({y}, {x}) exceed frame dimensions ({self.height}, {self.width})")
        return self.time, self.data[:, y, x]


@dataclass
class AxisSuggestion:
    """Result of automatic axis interpretation for a thermal array."""
    raw_shape: Tuple[int, ...]
    squeezed_shape: Tuple[int, ...]
    temporal_axis: Optional[int]  # Axis index in squeezed_shape (or None for 2D)
    height_axis: int              # Axis index for spatial Height (rows)
    width_axis: int               # Axis index for spatial Width (cols)
    num_frames: int
    height: int
    width: int
    confidence: str               # "High", "Medium", or "Low (Please Verify)"
    reason: str
    requires_user_confirmation: bool


class MatDimensionAnalyzer:
    """
    Dedicated MAT dimension detector that avoids blindly guessing temporal axes
    based on maximum size alone.
    """

    KNOWN_RESOLUTIONS = {
        (640, 512), (512, 640),
        (640, 480), (480, 640),
        (320, 256), (256, 320),
        (320, 240), (240, 320),
        (384, 288), (288, 384),
        (160, 120), (120, 160),
        (1280, 1024), (1024, 1280),
        (1024, 768), (768, 1024),
        (80, 60), (60, 80),
    }

    @classmethod
    def suggest_axes(
        cls,
        raw_shape: Tuple[int, ...],
        time_vector_length: Optional[int] = None,
        sample_array: Optional[np.ndarray] = None
    ) -> AxisSuggestion:
        """
        Analyze array dimensions and suggest (temporal_axis, height_axis, width_axis)
        on the squeezed shape (with singleton axes removed).
        """
        squeezed_shape = tuple(d for d in raw_shape if d > 1)
        if not squeezed_shape:
            raise ValueError(f"Array shape {raw_shape} contains no non-singleton dimensions.")

        # Case 1: 1D array is not a valid thermal image
        if len(squeezed_shape) == 1:
            raise ValueError(f"1D array {raw_shape} cannot represent a 2D thermal image or 3D sequence.")

        # Case 2: 2D thermal image
        if len(squeezed_shape) == 2:
            d0, d1 = squeezed_shape
            # Default: standard (H, W) unless d0 > d1 matches known landscape (W, H)
            if (d0, d1) in cls.KNOWN_RESOLUTIONS and d0 > d1:
                h_ax, w_ax = 1, 0
                reason = f"2D shape {squeezed_shape} matches landscape resolution (Width={d0}, Height={d1})."
                conf = "Medium"
            else:
                h_ax, w_ax = 0, 1
                reason = f"2D single-frame image interpreted as Height={d0}, Width={d1}."
                conf = "High" if (d0, d1) in cls.KNOWN_RESOLUTIONS else "Medium"
            return AxisSuggestion(
                raw_shape=raw_shape,
                squeezed_shape=squeezed_shape,
                temporal_axis=None,
                height_axis=h_ax,
                width_axis=w_ax,
                num_frames=1,
                height=squeezed_shape[h_ax],
                width=squeezed_shape[w_ax],
                confidence=conf,
                reason=reason,
                requires_user_confirmation=(conf != "High"),
            )

        # Case 3: 3D thermal sequence (or 4D reduced to 3D via slice selection before analysis)
        if len(squeezed_shape) > 3:
            # Take trailing/leading 3 axes as candidate 3D cube; UI allows selecting slice
            squeezed_shape = squeezed_shape[:3]

        d0, d1, d2 = squeezed_shape

        # Priority 1: Exact match against time_vector length
        if time_vector_length is not None and time_vector_length > 1:
            matching_axes = [i for i, d in enumerate(squeezed_shape) if d == time_vector_length]
            if len(matching_axes) == 1:
                t_ax = matching_axes[0]
                h_ax, w_ax = cls._infer_spatial_hw(squeezed_shape, t_ax)
                return AxisSuggestion(
                    raw_shape=raw_shape,
                    squeezed_shape=squeezed_shape,
                    temporal_axis=t_ax,
                    height_axis=h_ax,
                    width_axis=w_ax,
                    num_frames=squeezed_shape[t_ax],
                    height=squeezed_shape[h_ax],
                    width=squeezed_shape[w_ax],
                    confidence="High",
                    reason=f"Axis {t_ax} (size {squeezed_shape[t_ax]}) uniquely matches time vector length.",
                    requires_user_confirmation=False,
                )

        # Priority 2: Temporal continuity analysis if non-constant numerical array is provided
        if sample_array is not None and sample_array.ndim == 3:
            arr_sq = np.squeeze(sample_array)
            finite_vals = arr_sq[np.isfinite(arr_sq)]
            if arr_sq.ndim == 3 and finite_vals.size > 0 and float(np.std(finite_vals)) > 1e-6:
                corr_scores = []
                for ax in range(3):
                    corr_scores.append((cls._axis_temporal_smoothness(arr_sq, ax), ax))
                corr_scores.sort(reverse=True)
                best_score, best_ax = corr_scores[0]
                second_score, _ = corr_scores[1]
                # Require clear separation in smoothness
                if best_score > 0.85 and (best_score - second_score) > 0.05:
                    h_ax, w_ax = cls._infer_spatial_hw(squeezed_shape, best_ax)
                    return AxisSuggestion(
                        raw_shape=raw_shape,
                        squeezed_shape=squeezed_shape,
                        temporal_axis=best_ax,
                        height_axis=h_ax,
                        width_axis=w_ax,
                        num_frames=squeezed_shape[best_ax],
                        height=squeezed_shape[h_ax],
                        width=squeezed_shape[w_ax],
                        confidence="High",
                        reason=f"Axis {best_ax} exhibits smooth temporal cooling correlation ({best_score:.3f}).",
                        requires_user_confirmation=False,
                    )

        # Priority 3: Known IR camera resolutions on (0, 1) -> temporal=2 or (1, 2) -> temporal=0
        if (d0, d1) in cls.KNOWN_RESOLUTIONS:
            t_ax = 2
            h_ax, w_ax = cls._infer_spatial_hw(squeezed_shape, t_ax)
            return AxisSuggestion(
                raw_shape=raw_shape,
                squeezed_shape=squeezed_shape,
                temporal_axis=t_ax,
                height_axis=h_ax,
                width_axis=w_ax,
                num_frames=d2,
                height=squeezed_shape[h_ax],
                width=squeezed_shape[w_ax],
                confidence="High",
                reason=f"Axes (0, 1) match standard IR sensor resolution {d0}x{d1}; Axis 2 is temporal ({d2} frames).",
                requires_user_confirmation=False,
            )

        if (d1, d2) in cls.KNOWN_RESOLUTIONS:
            t_ax = 0
            h_ax, w_ax = cls._infer_spatial_hw(squeezed_shape, t_ax)
            return AxisSuggestion(
                raw_shape=raw_shape,
                squeezed_shape=squeezed_shape,
                temporal_axis=t_ax,
                height_axis=h_ax,
                width_axis=w_ax,
                num_frames=d0,
                height=squeezed_shape[h_ax],
                width=squeezed_shape[w_ax],
                confidence="High",
                reason=f"Axes (1, 2) match standard IR sensor resolution {d1}x{d2}; Axis 0 is temporal ({d0} frames).",
                requires_user_confirmation=False,
            )

        # Priority 4: General MAT / Python dimension conventions without blind max-axis bug
        # Distinguish Python (Frames, H, W) e.g. (375, 509, 650) vs MATLAB (W, H, Frames) e.g. (650, 509, 375)
        if d0 < d1 and d1 < d2:
            # Typical NumPy/Python export: (Frames, Height, Width) e.g. (375, 509, 650)
            t_ax, h_ax, w_ax = 0, 1, 2
            conf = "Medium"
            reason = f"Ordered ascending dimensions {squeezed_shape} match (Frames, Height, Width) convention."
        else:
            # Standard MATLAB export: temporal along axis 2 (e.g., (650, 509, 375) or (509, 650, 375))
            t_ax = 2
            h_ax, w_ax = cls._infer_spatial_hw(squeezed_shape, t_ax)
            conf = "Medium"
            reason = f"MATLAB MAT convention places temporal sequence along Axis 2 ({d2} frames)."

        return AxisSuggestion(
            raw_shape=raw_shape,
            squeezed_shape=squeezed_shape,
            temporal_axis=t_ax,
            height_axis=h_ax,
            width_axis=w_ax,
            num_frames=squeezed_shape[t_ax],
            height=squeezed_shape[h_ax],
            width=squeezed_shape[w_ax],
            confidence=conf,
            reason=reason,
            requires_user_confirmation=True,
        )

    @staticmethod
    def _infer_spatial_hw(shape: Tuple[int, int, int], temporal_axis: int) -> Tuple[int, int]:
        """Given the temporal axis, determine likely (height_axis, width_axis) using landscape IR convention."""
        spatial_axes = [i for i in range(3) if i != temporal_axis]
        a0, a1 = spatial_axes[0], spatial_axes[1]
        # IR camera frames are typically wider than tall (Width > Height, e.g. 650x509, 640x512, 320x240)
        if shape[a0] > shape[a1]:
            return a1, a0  # height=a1 (smaller), width=a0 (larger)
        return a0, a1      # height=a0, width=a1

    @staticmethod
    def _axis_temporal_smoothness(arr: np.ndarray, axis: int) -> float:
        """Compute mean Pearson correlation between adjacent slices along candidate axis."""
        moved = np.moveaxis(arr, axis, 0)
        n = moved.shape[0]
        if n < 3:
            return 0.0
        idxs = np.linspace(0, n - 2, min(6, n - 1), dtype=int)
        corrs = []
        for idx in idxs:
            s0 = moved[idx].ravel().astype(np.float64)
            s1 = moved[idx + 1].ravel().astype(np.float64)
            valid = np.isfinite(s0) & np.isfinite(s1)
            if valid.sum() < 4:
                continue
            s0v, s1v = s0[valid], s1[valid]
            sd0, sd1 = np.std(s0v), np.std(s1v)
            if sd0 > 1e-8 and sd1 > 1e-8:
                c = float(np.corrcoef(s0v, s1v)[0, 1])
                if np.isfinite(c):
                    corrs.append(c)
        return float(np.mean(corrs)) if corrs else 0.0

    @staticmethod
    def reconstruct_standard_cube(
        raw_array: np.ndarray,
        temporal_axis: Optional[int],
        height_axis: int,
        width_axis: int,
        slice_index_4d: int = 0
    ) -> np.ndarray:
        """
        Permute array cleanly into canonical internal format: (N_frames, Height, Width).
        Handles singleton squeezing, 2D images, 3D sequences, and 4D cubes.
        """
        arr = np.squeeze(raw_array)

        # Handle 4D+ non-singleton arrays via explicit slice selection along extra axis
        while arr.ndim > 3:
            idx = int(np.clip(slice_index_4d, 0, arr.shape[0] - 1))
            arr = arr[idx]

        if arr.ndim == 2:
            if (height_axis, width_axis) == (1, 0):
                arr = arr.T
            elif (height_axis, width_axis) != (0, 1):
                raise ValueError(f"Invalid 2D spatial axes ({height_axis}, {width_axis}).")
            return np.ascontiguousarray(arr[np.newaxis, :, :], dtype=np.float32)

        if arr.ndim == 3:
            if temporal_axis is None:
                raise ValueError("temporal_axis must be specified for a 3D array.")
            if len({temporal_axis, height_axis, width_axis}) != 3:
                raise ValueError(
                    f"Temporal ({temporal_axis}), Height ({height_axis}), and Width ({width_axis}) axes must be distinct."
                )
            for ax in (temporal_axis, height_axis, width_axis):
                if ax not in (0, 1, 2):
                    raise ValueError(f"Axis index {ax} out of range [0, 1, 2].")

            reconstructed = np.transpose(arr, (temporal_axis, height_axis, width_axis))
            return np.ascontiguousarray(reconstructed, dtype=np.float32)

        raise ValueError(f"Cannot reconstruct thermal sequence from array with squeezed shape {arr.shape}.")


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
        """
        Inspect and catalog all variables inside the MAT file.
        For v7.3 HDF5 files, reverses shape so displayed shape matches MATLAB's column-major dimensions.
        """
        self.variables_info.clear()

        if self.is_v73:
            with h5py.File(self.file_path, "r") as f:
                for k in f.keys():
                    if k.startswith("#"):
                        continue
                    item = f[k]
                    if isinstance(item, h5py.Dataset):
                        # h5py exposes MATLAB arrays in reversed axis order; restore MATLAB order
                        matlab_shape = tuple(reversed(item.shape)) if item.ndim >= 2 else tuple(item.shape)
                        self.variables_info[k] = {
                            "shape": matlab_shape,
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
                vars_summary = sio.whosmat(self.file_path)
                for var_name, var_shape, var_dtype in vars_summary:
                    if not var_name.startswith("__"):
                        self.variables_info[var_name] = {
                            "shape": tuple(var_shape),
                            "dtype": str(var_dtype),
                            "ndim": len(var_shape),
                            "type": "array"
                        }
            except Exception:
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
        """Return catalog of available variables, shapes, dtypes, and ndim."""
        return self.variables_info

    def autodetect_thermal_matrix(self) -> Optional[str]:
        """Identify the most likely thermal data matrix variable name (3D/4D first, then 2D)."""
        candidate_names = [
            "data", "thermal", "sequence", "film", "movie", "cube",
            "temperature", "raw", "images", "frames", "seq", "t"
        ]

        # Pass 1: Explicit keyword match among 3D or 4D numeric arrays
        for cand in candidate_names:
            for var_name, info in self.variables_info.items():
                if cand in var_name.lower() and info.get("ndim") in (3, 4):
                    return var_name

        # Pass 2: Largest 3D or 4D numeric array
        best_multi = None
        max_size = 0
        for var_name, info in self.variables_info.items():
            shape = info.get("shape")
            if shape and len(shape) in (3, 4):
                size = int(np.prod(shape))
                if size > max_size:
                    max_size = size
                    best_multi = var_name
        if best_multi:
            return best_multi

        # Pass 3: Largest 2D numeric image (excluding 1D vectors stored as (1, N) or (N, 1))
        best_2d = None
        max_2d_size = 0
        for var_name, info in self.variables_info.items():
            shape = info.get("shape")
            if shape and len(shape) == 2 and min(shape) > 1:
                size = int(np.prod(shape))
                if size > max_2d_size:
                    max_2d_size = size
                    best_2d = var_name
        return best_2d

    def autodetect_time_vector(self) -> Optional[str]:
        """Identify time vector or timestamp array variable name."""
        time_keywords = ["time", "timestamp", "timestamps", "sampling", "time_sec", "t_vec", "t"]
        for cand in time_keywords:
            for var_name, info in self.variables_info.items():
                if cand == var_name.lower() or (cand in var_name.lower() and info.get("ndim") in (1, 2)):
                    shape = info.get("shape")
                    if shape and (len(shape) == 1 or 1 in shape):
                        return var_name
        return None

    def suggest_dimensions(self, variable_name: Optional[str] = None) -> AxisSuggestion:
        """Inspect target variable and suggest axis assignment without necessarily loading huge arrays unless needed."""
        if variable_name is None:
            variable_name = self.autodetect_thermal_matrix()
        if variable_name is None or variable_name not in self.variables_info:
            raise ValueError(f"Variable '{variable_name}' not available in MAT file.")

        shape = self.variables_info[variable_name]["shape"]
        time_var = self.autodetect_time_vector()
        time_len = None
        if time_var and time_var in self.variables_info:
            t_shape = self.variables_info[time_var].get("shape")
            if t_shape:
                time_len = int(max(t_shape))

        # Load small sample check only if needed and array <= 250 MB
        sample_arr = None
        if shape and len(shape) == 3 and np.prod(shape) * 4 <= 250 * 1024 * 1024 and time_len is None:
            try:
                sample_arr = self._load_variable(variable_name)
            except Exception:
                sample_arr = None

        return MatDimensionAnalyzer.suggest_axes(shape, time_vector_length=time_len, sample_array=sample_arr)

    def read_sequence(
        self,
        variable_name: Optional[str] = None,
        time_variable: Optional[str] = None,
        default_fps: float = 50.0,
        spatial_pitch_mm: Optional[float] = None,
        temporal_axis: Optional[int] = None,
        height_axis: Optional[int] = None,
        width_axis: Optional[int] = None,
        axis_order: Optional[str] = None,
        slice_index_4d: int = 0
    ) -> ThermalSequence:
        """
        Load and reconstruct the thermal sequence into canonical (N_frames, Height, Width) format.
        Supports explicit (temporal_axis, height_axis, width_axis) selection, legacy axis_order strings,
        or automatic dimension inference via MatDimensionAnalyzer.
        """
        if variable_name is None:
            variable_name = self.autodetect_thermal_matrix()
            if variable_name is None:
                raise ValueError(
                    f"Could not automatically detect thermal data variable. "
                    f"Available variables: {list(self.variables_info.keys())}."
                )

        if variable_name not in self.variables_info:
            raise KeyError(f"Variable '{variable_name}' not found in file: {list(self.variables_info.keys())}")

        raw_array = np.asarray(self._load_variable(variable_name), dtype=np.float32)
        raw_shape = tuple(raw_array.shape)
        squeezed = np.squeeze(raw_array)

        # Resolve legacy axis_order presets if explicit axes weren't supplied
        if temporal_axis is None and height_axis is None and width_axis is None:
            if axis_order == "(H, W, Frames)":
                temporal_axis, height_axis, width_axis = 2, 0, 1
            elif axis_order == "(W, H, Frames)":
                temporal_axis, height_axis, width_axis = 2, 1, 0
            elif axis_order == "(Frames, H, W)":
                temporal_axis, height_axis, width_axis = 0, 1, 2
            else:
                # Auto-detect using MatDimensionAnalyzer
                time_var_auto = time_variable or self.autodetect_time_vector()
                t_len = None
                if time_var_auto and time_var_auto in self.variables_info:
                    ts = self.variables_info[time_var_auto].get("shape")
                    if ts:
                        t_len = int(max(ts))
                suggestion = MatDimensionAnalyzer.suggest_axes(
                    raw_shape, time_vector_length=t_len, sample_array=squeezed if squeezed.ndim == 3 else None
                )
                temporal_axis = suggestion.temporal_axis
                height_axis = suggestion.height_axis
                width_axis = suggestion.width_axis

        standardized_data = MatDimensionAnalyzer.reconstruct_standard_cube(
            raw_array,
            temporal_axis=temporal_axis,
            height_axis=height_axis if height_axis is not None else 0,
            width_axis=width_axis if width_axis is not None else 1,
            slice_index_4d=slice_index_4d,
        )

        # Validate numerical values (NaN / Inf tracking & repair without altering valid values)
        finite_mask = np.isfinite(standardized_data)
        nan_count = int(np.isnan(standardized_data).sum())
        posinf_count = int(np.isposinf(standardized_data).sum())
        neginf_count = int(np.isneginf(standardized_data).sum())
        bad_value_count = nan_count + posinf_count + neginf_count
        total_elements = int(standardized_data.size)
        bad_value_pct = (100.0 * bad_value_count / max(total_elements, 1))
        bad_pixel_mask = ~np.all(finite_mask, axis=0) if standardized_data.ndim == 3 else np.zeros(standardized_data.shape[1:], dtype=bool)

        if bad_value_count > 0:
            if not finite_mask.any():
                raise ValueError("Thermal matrix contains only NaN or Inf values.")
            fill_val = float(np.median(standardized_data[finite_mask]))
            standardized_data = np.nan_to_num(standardized_data, nan=fill_val, posinf=fill_val, neginf=fill_val)

        n_frames = standardized_data.shape[0]

        # Helper to safely read scalar/string embedded metadata variables without guessing
        embedded: Dict[str, Any] = {}
        def _try_read_scalar(candidates: List[str]) -> Optional[float]:
            for cname in candidates:
                for vk in self.variables_info.keys():
                    if vk.lower() == cname.lower():
                        try:
                            v = np.asarray(self._load_variable(vk)).squeeze()
                            if v.size == 1 and np.isfinite(float(v)):
                                return float(v)
                        except Exception:
                            pass
            return None

        def _try_read_string(candidates: List[str]) -> Optional[str]:
            for cname in candidates:
                for vk in self.variables_info.keys():
                    if vk.lower() == cname.lower():
                        try:
                            v = self._load_variable(vk)
                            if isinstance(v, np.ndarray) and v.dtype.kind in ("U", "S", "O"):
                                s = "".join(str(x) for x in v.ravel()).strip()
                                if s:
                                    return s
                        except Exception:
                            pass
            return None

        emb_fps = _try_read_scalar(["frame_rate", "fps", "sampling_rate", "freq_hz"])
        emb_flash = _try_read_scalar(["flash_frame_index", "flash_frame", "trigger_frame"])
        emb_pitch = _try_read_scalar(["pixel_pitch_mm", "spatial_pitch_mm", "mm_per_pixel"])
        emb_mat = _try_read_string(["specimen_material", "material", "material_name"])
        emb_synth = _try_read_scalar(["is_synthetic"])
        if emb_fps is not None and emb_fps > 0:
            embedded["fps"] = emb_fps
        if emb_flash is not None and 0 <= int(round(emb_flash)) < n_frames:
            embedded["flash_frame_index"] = int(round(emb_flash))
        if emb_pitch is not None and emb_pitch > 0:
            embedded["pixel_pitch_mm"] = emb_pitch
        if emb_mat is not None:
            embedded["specimen_material"] = emb_mat
        if emb_synth is not None:
            embedded["is_synthetic"] = bool(int(round(emb_synth)))

        # Use embedded pixel pitch only if caller didn't override
        effective_pitch = spatial_pitch_mm if spatial_pitch_mm is not None else embedded.get("pixel_pitch_mm")

        # Load or construct time vector
        if time_variable is None:
            time_variable = self.autodetect_time_vector()

        time_source = "default_fps"
        effective_default_fps = embedded.get("fps", default_fps)
        if time_variable and time_variable in self.variables_info:
            time_arr = np.asarray(self._load_variable(time_variable), dtype=np.float32).squeeze()
            if time_arr.ndim == 1 and len(time_arr) == n_frames and np.all(np.isfinite(time_arr)):
                time_vec = time_arr
                time_source = f"variable:{time_variable}"
                if len(time_vec) > 1:
                    dt = np.diff(time_vec)
                    pos_dt = dt[dt > 0]
                    mean_dt = float(np.median(pos_dt)) if pos_dt.size > 0 else (1.0 / effective_default_fps)
                    fps = 1.0 / mean_dt if mean_dt > 0 else effective_default_fps
                else:
                    fps = effective_default_fps
            else:
                time_vec = np.linspace(0.0, (n_frames - 1) / effective_default_fps, n_frames, dtype=np.float32)
                fps = effective_default_fps
        else:
            if "fps" in embedded:
                time_source = "embedded_fps"
            time_vec = np.linspace(0.0, (n_frames - 1) / effective_default_fps, n_frames, dtype=np.float32)
            fps = effective_default_fps

        # Spatial & temporal consistency diagnostics
        monotonic_time = bool(len(time_vec) <= 1 or np.all(np.diff(time_vec) > 0))
        if len(time_vec) > 2:
            dt_all = np.diff(time_vec.astype(np.float64))
            med_dt = float(np.median(np.abs(dt_all)))
            dt_std_ratio = float(np.std(dt_all) / max(med_dt, 1e-12))
            uniform_time = bool(monotonic_time and dt_std_ratio < 0.05)
        else:
            dt_std_ratio = 0.0
            uniform_time = True

        frame_stds = np.std(standardized_data.reshape(n_frames, -1), axis=1, dtype=np.float64)
        constant_frame_indices = [int(i) for i in np.where(frame_stds < 1e-8)[0]]
        if n_frames >= 3:
            # High-pass temporal noise estimate (MAD of 2nd temporal diff / sqrt(6))
            d2t = np.diff(standardized_data, n=2, axis=0)
            est_noise_sigma = float(1.4826 * np.median(np.abs(d2t)) / np.sqrt(6.0))
        else:
            est_noise_sigma = 0.0
        temporal_dynamic_range = float(np.percentile(standardized_data, 99.5) - np.percentile(standardized_data, 0.5))

        consistency = {
            "time_source": time_source,
            "monotonic_time": monotonic_time,
            "uniform_time_step": uniform_time,
            "time_step_std_ratio": round(dt_std_ratio, 6),
            "constant_frame_count": len(constant_frame_indices),
            "constant_frame_indices": constant_frame_indices[:20],
            "estimated_temporal_noise_sigma": est_noise_sigma,
            "dynamic_range_p005_p995": temporal_dynamic_range,
            "is_spatially_consistent": bool(standardized_data.ndim == 3 and standardized_data.shape[1] >= 4 and standardized_data.shape[2] >= 4),
            "is_temporally_consistent": bool(monotonic_time and uniform_time and len(constant_frame_indices) == 0),
        }

        # Detect likely temperature unit / raw count status
        mean_val = float(np.mean(standardized_data, dtype=np.float64))
        min_val = float(np.min(standardized_data))
        max_val = float(np.max(standardized_data))
        if 200.0 <= mean_val <= 600.0 and min_val > 100.0 and max_val < 1500.0:
            unit_note = "Calibrated Kelvin (inferred from range 200-600)"
            calibration_status = "assumed_kelvin"
        elif -50.0 <= mean_val < 200.0 and min_val > -100.0 and max_val < 500.0:
            unit_note = "Calibrated Celsius or ΔT (inferred from range < 200)"
            calibration_status = "assumed_celsius_or_delta"
        else:
            unit_note = "Raw Digital Sensor Counts (Requires radiometric calibration)"
            calibration_status = "raw_sensor_counts"

        metadata = {
            "source_file": os.path.basename(self.file_path),
            "is_v73": self.is_v73,
            "raw_shape": raw_shape,
            "standardized_shape": tuple(standardized_data.shape),
            "axes_used": {
                "temporal_axis": temporal_axis,
                "height_axis": height_axis,
                "width_axis": width_axis,
            },
            "raw_dtype": self.variables_info[variable_name]["dtype"],
            "value_interpretation": unit_note,
            "calibration_status": calibration_status,
            "min_value": min_val,
            "max_value": max_val,
            "mean_value": mean_val,
            "nan_count": nan_count,
            "inf_count": posinf_count + neginf_count,
            "bad_value_count": bad_value_count,
            "bad_value_pct": round(bad_value_pct, 4),
            "bad_pixel_count": int(bad_pixel_mask.sum()),
            "consistency": consistency,
            "embedded": embedded,
        }

        return ThermalSequence(
            data=standardized_data,
            time=time_vec,
            fps=fps,
            variable_name=variable_name,
            file_path=self.file_path,
            spatial_pitch_mm=effective_pitch,
            metadata=metadata
        )

    def _load_variable(self, var_name: str) -> np.ndarray:
        """Internal helper to load a variable in native MATLAB axis order regardless of MAT format."""
        if self.is_v73:
            with h5py.File(self.file_path, "r") as f:
                val = f[var_name][()]
                # HDF5 stores in C-order (reversed axes compared to MATLAB Fortran order)
                return np.transpose(val) if val.ndim >= 2 else val
        else:
            mat_dict = sio.loadmat(self.file_path, variable_names=[var_name], squeeze_me=False)
            return mat_dict[var_name]
