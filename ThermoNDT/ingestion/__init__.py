"""ThermoNDT: AI-Powered Infrared Thermography Inspection and Defect Characterization System."""
from ingestion.mat_reader import MatReader, ThermalSequence, MatDimensionAnalyzer, AxisSuggestion
from ingestion.image_reader import ImageSequenceReader
from ingestion.video_reader import VideoSequenceReader
from ingestion.seq_reader import SeqReader
from ingestion.metadata_extractor import InspectionMetadata, MaterialProperties, STANDARD_MATERIALS

__version__ = "1.0.0"
__all__ = [
    "MatReader",
    "ThermalSequence",
    "ImageSequenceReader",
    "VideoSequenceReader",
    "SeqReader",
    "InspectionMetadata",
    "MaterialProperties",
    "STANDARD_MATERIALS",
]
