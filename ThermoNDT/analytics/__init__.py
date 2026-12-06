"""ThermoNDT Analytics Module."""
from typing import Dict, Any
import numpy as np


def compute_sequence_statistics(cube: np.ndarray) -> Dict[str, Any]:
    """Compute overall sequence statistics (mean, min, max, std, frame-wise profiles)."""
    return {
        "global_mean": float(np.mean(cube)),
        "global_min": float(np.min(cube)),
        "global_max": float(np.max(cube)),
        "global_std": float(np.std(cube)),
        "frame_mean_curve": np.mean(cube, axis=(1, 2)),
        "frame_max_curve": np.max(cube, axis=(1, 2)),
        "frame_min_curve": np.min(cube, axis=(1, 2)),
        "frame_std_curve": np.std(cube, axis=(1, 2)),
    }
