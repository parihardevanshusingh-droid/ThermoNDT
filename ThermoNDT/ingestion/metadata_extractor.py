"""
ThermoNDT Ingestion Module: Metadata Extractor & Specification Manager
Handles calibration parameters, material thermophysical properties, and acquisition metadata.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, Optional


@dataclass
class MaterialProperties:
    """Standardized material thermophysical properties for active thermography."""
    name: str = "Generic Material"
    conductivity_k: float = 1.0  # W/(m·K)
    density_rho: float = 1500.0  # kg/m³
    specific_heat_cp: float = 1000.0  # J/(kg·K)
    diffusivity_alpha: Optional[float] = None  # m²/s (derived if None)
    effusivity_e: Optional[float] = None  # W·s^0.5/(m²·K)
    emissivity_eps: float = 0.95  # Surface emissivity

    def __post_init__(self):
        if self.diffusivity_alpha is None:
            self.diffusivity_alpha = self.conductivity_k / (self.density_rho * self.specific_heat_cp)
        if self.effusivity_e is None:
            self.effusivity_e = (self.conductivity_k * self.density_rho * self.specific_heat_cp) ** 0.5


# Predefined material library for standard NDT specimens
STANDARD_MATERIALS: Dict[str, MaterialProperties] = {
    "CFRP": MaterialProperties(
        name="Carbon Fiber Reinforced Polymer (CFRP)",
        conductivity_k=0.75,  # Through-thickness
        density_rho=1550.0,
        specific_heat_cp=1100.0,
        diffusivity_alpha=4.4e-7,
        emissivity_eps=0.92
    ),
    "Mild_Steel": MaterialProperties(
        name="Mild Steel",
        conductivity_k=52.0,
        density_rho=7850.0,
        specific_heat_cp=460.0,
        diffusivity_alpha=1.44e-5,
        emissivity_eps=0.95
    ),
    "Aluminum_6061": MaterialProperties(
        name="Aluminum 6061-T6",
        conductivity_k=167.0,
        density_rho=2700.0,
        specific_heat_cp=896.0,
        diffusivity_alpha=6.9e-5,
        emissivity_eps=0.90
    ),
    "PMMA_Plexiglas": MaterialProperties(
        name="Polymethyl Methacrylate (PMMA / Plexiglas)",
        conductivity_k=0.19,
        density_rho=1190.0,
        specific_heat_cp=1460.0,
        diffusivity_alpha=1.09e-7,
        emissivity_eps=0.96
    ),
    "PVC": MaterialProperties(
        name="Polyvinyl Chloride (PVC)",
        conductivity_k=0.16,
        density_rho=1400.0,
        specific_heat_cp=1050.0,
        diffusivity_alpha=1.08e-7,
        emissivity_eps=0.95
    )
}


@dataclass
class InspectionMetadata:
    """Comprehensive inspection parameters."""
    specimen_id: str = "SAMPLE-001"
    material: MaterialProperties = field(default_factory=lambda: STANDARD_MATERIALS["CFRP"])
    flash_trigger_frame: int = 5  # Frame index marking excitation instant
    flash_energy_kj: float = 6.4  # Electrical energy in kJ
    flash_duration_ms: float = 5.0  # Discharge duration in ms
    pixel_pitch_mm: Optional[float] = None  # Spatial calibration: mm per pixel
    camera_model: str = "Research MWIR/LWIR FPA"
    spectral_band: str = "LWIR (8-14 um)"
    standoff_distance_m: float = 0.6  # Standoff distance in meters
    notes: str = ""

    def validate(self, n_frames: int) -> None:
        """Validate metadata consistency with the reconstructed thermal cube."""
        if self.flash_trigger_frame >= n_frames:
            raise ValueError(
                f"Flash trigger frame index ({self.flash_trigger_frame}) "
                f"exceeds total sequence frames ({n_frames})."
            )
        if self.pixel_pitch_mm is not None and self.pixel_pitch_mm <= 0:
            raise ValueError("Pixel pitch must be strictly positive if provided.")
