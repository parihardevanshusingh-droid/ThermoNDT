"""
ThermoNDT Unit Test Suite: Phase 1 Data Ingestion
Validates MAT file reading, TIFF stack loading, auto-detection, variable inspection,
pixel history extraction, and metadata handling.
"""

import os
import sys
import unittest
import numpy as np

# Ensure root of ThermoNDT is in python path
current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.abspath(os.path.join(current_dir, ".."))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from ingestion.mat_reader import MatReader, ThermalSequence
from ingestion.image_reader import ImageSequenceReader
from ingestion.seq_reader import SeqReader
from ingestion.metadata_extractor import InspectionMetadata, STANDARD_MATERIALS
from ingestion.camera_adapters.flir_adapter import FlirCameraAdapter
from data.generate_demo_data import generate_synthetic_pulsed_thermography_dataset


class TestPhase1Ingestion(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """Generate test data in an isolated temp directory (does not overwrite data/raw)."""
        import tempfile
        cls.tmp_dir = tempfile.mkdtemp(prefix="thermondt_phase1_")
        cls.raw_dir = os.path.join(cls.tmp_dir, "raw")
        cls.ann_dir = os.path.join(cls.tmp_dir, "annotations")
        cls.files = generate_synthetic_pulsed_thermography_dataset(
            output_dir=cls.raw_dir,
            annotations_dir=cls.ann_dir,
            height=60,
            width=80,
            num_frames=30,
            fps=20.0
        )
        cls.mat_path = cls.files["mat_file"]
        cls.tiff_path = cls.files["tiff_file"]
        cls.seq_path = cls.files["seq_file"]

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_mat_inspection(self):
        """Test variable inspection without loading entire data."""
        reader = MatReader(self.mat_path)
        vars_info = reader.list_variables()
        self.assertIn("thermal_data", vars_info)
        self.assertIn("time_vector", vars_info)
        self.assertEqual(len(vars_info["thermal_data"]["shape"]), 3)

    def test_mat_auto_detection(self):
        """Test automatic identification of thermal cube and time vector."""
        reader = MatReader(self.mat_path)
        thermal_var = reader.autodetect_thermal_matrix()
        time_var = reader.autodetect_time_vector()
        self.assertEqual(thermal_var, "thermal_data")
        self.assertEqual(time_var, "time_vector")

    def test_mat_sequence_reconstruction(self):
        """Test standardizing to (N_frames, H, W) and metadata integrity."""
        reader = MatReader(self.mat_path)
        seq = reader.read_sequence()

        self.assertIsInstance(seq, ThermalSequence)
        self.assertEqual(seq.num_frames, 30)
        self.assertEqual(seq.height, 60)
        self.assertEqual(seq.width, 80)
        self.assertEqual(seq.data.shape, (30, 60, 80))
        self.assertEqual(len(seq.time), 30)
        self.assertAlmostEqual(seq.fps, 20.0, places=1)
        self.assertTrue(seq.duration_seconds > 1.0)

    def test_pixel_history_and_frame_slice(self):
        """Test extracting 2D frame slices and 1D pixel temporal decay profiles."""
        reader = MatReader(self.mat_path)
        seq = reader.read_sequence()

        frame_0 = seq.get_frame(0)
        self.assertEqual(frame_0.shape, (60, 80))

        t, temp_profile = seq.get_pixel_history(y=20, x=20)
        self.assertEqual(len(t), 30)
        self.assertEqual(len(temp_profile), 30)
        # Verify valid temperature ranges (Kelvin)
        self.assertTrue(np.all(temp_profile > 250.0))
        self.assertTrue(np.all(temp_profile < 400.0))

    def test_tiff_stack_ingestion(self):
        """Test reading multi-page 16-bit radiometric TIFF stacks."""
        seq = ImageSequenceReader.read_tiff_stack(self.tiff_path, fps=20.0)
        self.assertIsInstance(seq, ThermalSequence)
        self.assertEqual(seq.num_frames, 30)
        self.assertEqual(seq.height, 60)
        self.assertEqual(seq.width, 80)
        self.assertEqual(seq.data.shape, (30, 60, 80))

    def test_seq_file_ingestion(self):
        """Test reading thermal sequence container (.SEQ) files."""
        seq = SeqReader.read_seq(self.seq_path, fps=20.0)
        self.assertIsInstance(seq, ThermalSequence)
        self.assertEqual(seq.num_frames, 30)
        self.assertEqual(seq.height, 60)
        self.assertEqual(seq.width, 80)
        self.assertEqual(seq.data.shape, (30, 60, 80))
        # Verify calibrated temperature values
        self.assertTrue(np.all(seq.data > 250.0))
        self.assertTrue(np.all(seq.data < 400.0))

        # Test FLIR adapter delegation to SEQ
        adapter = FlirCameraAdapter()
        seq_adapter = adapter.read_radiometric_export(self.seq_path, fps=20.0)
        self.assertEqual(seq_adapter.num_frames, 30)
        self.assertEqual(seq_adapter.metadata.get("camera_manufacturer"), "FLIR Systems")

    def test_metadata_validation(self):
        """Test metadata checks and out-of-bounds trigger frame handling."""
        meta = InspectionMetadata(
            specimen_id="CFRP-PANEL-01",
            material=STANDARD_MATERIALS["CFRP"],
            flash_trigger_frame=5,
            pixel_pitch_mm=0.5
        )
        meta.validate(n_frames=30)  # Valid

        invalid_meta = InspectionMetadata(flash_trigger_frame=50)
        with self.assertRaises(ValueError):
            invalid_meta.validate(n_frames=30)  # Trigger exceeds frames

    def test_camera_adapter(self):
        """Test FlirCameraAdapter integration."""
        adapter = FlirCameraAdapter()
        seq = adapter.read_radiometric_export(self.tiff_path)
        self.assertEqual(seq.metadata.get("camera_manufacturer"), "FLIR Systems")
        calib = adapter.extract_calibration_constants(self.tiff_path)
        self.assertIn("Planck_R1", calib)


if __name__ == "__main__":
    unittest.main()
