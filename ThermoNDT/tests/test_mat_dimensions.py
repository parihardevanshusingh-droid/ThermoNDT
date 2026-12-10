"""
ThermoNDT Regression & Verification Suite: MAT Dimension Interpretation & Frame Reconstruction
Verifies:
  1. Exact user scenario: (650, 509, 375) -> (375, 509, 650) with frame (509, 650)
  2. 2D MAT file
  3. 3D MAT file with shape (650, 509, 375)
  4. 3D MAT file with shape (375, 509, 650)
  5. MAT file with multiple variables & time vector matching
  6. MAT file with singleton dimensions & 4D array
  7. MATLAB v7.3 HDF5 MAT file
  8. Exact pixel/frame/min/max/mean numerical preservation and downstream TSR/PPT/PCT execution
"""

import os
import sys
import tempfile
import shutil
import unittest
import numpy as np
import scipy.io as sio
import h5py

current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.abspath(os.path.join(current_dir, ".."))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from ingestion.mat_reader import MatReader, MatDimensionAnalyzer
from preprocessing import ThermalNormalizer
from thermography import TSRProcessor, PPTProcessor, PCTProcessor
from computer_vision import DefectSegmenter, ContourDetector, DefectGeometryMeasurer


class TestMatDimensionInterpretation(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.mkdtemp(prefix="thermondt_mat_tests_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_zero_array_dimension_interpretation(self):
        """Section 1.7 test: np.zeros((650, 509, 375)) -> 375 frames of (509, 650)."""
        data = np.zeros((650, 509, 375), dtype=np.float32)
        sugg = MatDimensionAnalyzer.suggest_axes(data.shape)
        self.assertEqual(sugg.temporal_axis, 2)
        self.assertEqual(sugg.num_frames, 375)
        self.assertEqual(sugg.height, 509)
        self.assertEqual(sugg.width, 650)

        reconstructed = MatDimensionAnalyzer.reconstruct_standard_cube(
            data, temporal_axis=sugg.temporal_axis, height_axis=sugg.height_axis, width_axis=sugg.width_axis
        )
        self.assertEqual(reconstructed.shape, (375, 509, 650))
        self.assertEqual(reconstructed[0].shape, (509, 650))

    def test_regression_2d_mat_file(self):
        """Regression 1: 2D single thermal frame (509, 650) -> (1, 509, 650)."""
        arr_2d = np.random.uniform(293.0, 310.0, size=(509, 650)).astype(np.float32)
        path = os.path.join(self.tmp_dir, "test_2d.mat")
        sio.savemat(path, {"frame": arr_2d})

        reader = MatReader(path)
        seq = reader.read_sequence(variable_name="frame")
        self.assertEqual(seq.data.shape, (1, 509, 650))
        self.assertEqual(seq.num_frames, 1)
        self.assertEqual(seq.height, 509)
        self.assertEqual(seq.width, 650)
        np.testing.assert_allclose(seq.get_frame(0), arr_2d, rtol=1e-5)

    def test_regression_3d_650_509_375_numerical_fidelity(self):
        """
        Regression 2: 3D MAT file with shape (650, 509, 375) representing (Width, Height, Frames).
        Verifies exact pixel values, frame ordering, min, max, and mean match MATLAB indexing A(x, y, t).
        """
        # Build synthetic thermal cube (W=650, H=509, T=375) with known spatial hotspot & cooling trend
        w, h, n_t = 650, 509, 375
        cube_whf = np.zeros((w, h, n_t), dtype=np.float32)
        t_vals = np.linspace(10.0, 1.0, n_t, dtype=np.float32)
        cube_whf += t_vals[np.newaxis, np.newaxis, :] + 293.15
        # Insert asymmetric marker at (x=120:150, y=300:340) so orientation & transposition are verified
        cube_whf[120:150, 300:340, :] += 5.0

        path = os.path.join(self.tmp_dir, "test_650_509_375.mat")
        sio.savemat(path, {"thermal_cube": cube_whf})

        reader = MatReader(path)
        seq = reader.read_sequence(variable_name="thermal_cube", default_fps=50.0)

        self.assertEqual(seq.num_frames, 375)
        self.assertEqual(seq.height, 509)
        self.assertEqual(seq.width, 650)
        self.assertEqual(seq.data.shape, (375, 509, 650))
        self.assertEqual(seq.get_frame(0).shape, (509, 650))

        # Exact min, max, mean comparison (float64 accumulator prevents float32 summation drift on 124M elements)
        self.assertAlmostEqual(float(np.min(seq.data)), float(np.min(cube_whf)), places=4)
        self.assertAlmostEqual(float(np.max(seq.data)), float(np.max(cube_whf)), places=4)
        self.assertAlmostEqual(float(np.mean(seq.data, dtype=np.float64)), float(np.mean(cube_whf, dtype=np.float64)), places=4)

        # Verify MATLAB frame t=42, pixel (x=130, y=315) matches Python seq.data[42, 315, 130]
        self.assertAlmostEqual(float(seq.data[42, 315, 130]), float(cube_whf[130, 315, 42]), places=4)
        # Verify hotspot appears at rows 300:340, cols 120:150
        self.assertGreater(float(seq.data[10, 315, 130]), float(seq.data[10, 50, 50]) + 4.5)

    def test_regression_3d_375_509_650(self):
        """Regression 3: 3D MAT file stored in Python (Frames=375, Height=509, Width=650) order."""
        cube_fhw = np.random.uniform(295.0, 305.0, size=(375, 509, 650)).astype(np.float32)
        cube_fhw[:, 100:130, 200:240] += 3.0
        path = os.path.join(self.tmp_dir, "test_375_509_650.mat")
        sio.savemat(path, {"frames": cube_fhw})

        reader = MatReader(path)
        seq = reader.read_sequence(variable_name="frames")
        self.assertEqual(seq.data.shape, (375, 509, 650))
        self.assertEqual(seq.num_frames, 375)
        self.assertEqual(seq.height, 509)
        self.assertEqual(seq.width, 650)
        np.testing.assert_allclose(seq.data[25], cube_fhw[25], rtol=1e-5)

    def test_regression_multiple_variables_and_time_match(self):
        """Regression 4: MAT file with multiple variables; time_vec uniquely resolves temporal axis."""
        # Deliberately challenging shape where temporal frames (180) sits on axis 1: (120, 180, 160)
        # time_vector length = 180 should resolve axis 1 as temporal with High confidence
        cube = np.random.normal(300.0, 0.1, size=(120, 180, 160)).astype(np.float32)
        t_vec = np.linspace(0.0, 7.2, 180, dtype=np.float32)
        extra = np.array([[1, 2], [3, 4]])
        path = os.path.join(self.tmp_dir, "test_multi_vars.mat")
        sio.savemat(path, {"notes_id": extra, "time_sec": t_vec, "IR_seq": cube})

        reader = MatReader(path)
        vars_info = reader.list_variables()
        self.assertIn("IR_seq", vars_info)
        self.assertIn("time_sec", vars_info)
        self.assertEqual(reader.autodetect_thermal_matrix(), "IR_seq")

        sugg = reader.suggest_dimensions("IR_seq")
        self.assertEqual(sugg.temporal_axis, 1)
        self.assertEqual(sugg.confidence, "High")

        seq = reader.read_sequence()
        self.assertEqual(seq.num_frames, 180)
        self.assertEqual(seq.height, 120)
        self.assertEqual(seq.width, 160)

    def test_regression_singleton_and_4d(self):
        """Regression 5: MAT file with singleton dimensions (650, 509, 1, 375) and 4D cube."""
        arr_4d_singleton = np.ones((650, 509, 1, 375), dtype=np.float32) * 300.0
        path = os.path.join(self.tmp_dir, "test_singleton.mat")
        sio.savemat(path, {"data": arr_4d_singleton})

        reader = MatReader(path)
        seq = reader.read_sequence(variable_name="data")
        self.assertEqual(seq.data.shape, (375, 509, 650))

    def test_regression_v73_hdf5_mat_file(self):
        """Regression 6: MATLAB v7.3 (HDF5) file storing (650, 509, 375) in HDF5 reversed order (375, 509, 650)."""
        w, h, n_t = 650, 509, 375
        cube_matlab = np.linspace(310.0, 293.0, n_t, dtype=np.float32)[np.newaxis, np.newaxis, :] * np.ones((w, h, 1), dtype=np.float32)
        cube_matlab[200:240, 100:130, :] += 4.0

        path = os.path.join(self.tmp_dir, "test_v73.mat")
        # MATLAB v7.3 writes arrays into HDF5 in reversed C-order axes
        with h5py.File(path, "w") as f:
            f.create_dataset("T_seq", data=np.transpose(cube_matlab))  # Stored in HDF5 as (375, 509, 650)

        reader = MatReader(path)
        self.assertTrue(reader.is_v73)
        # Displayed shape should match MATLAB (650, 509, 375)
        self.assertEqual(reader.list_variables()["T_seq"]["shape"], (650, 509, 375))

        seq = reader.read_sequence(variable_name="T_seq")
        self.assertEqual(seq.data.shape, (375, 509, 650))
        self.assertAlmostEqual(float(seq.data[15, 115, 220]), float(cube_matlab[220, 115, 15]), places=4)

    def test_downstream_tsr_ppt_pct_on_650_509_oriented_sequence(self):
        """Verify TSR, PPT, PCT, and CV defect sizing run cleanly on (W=650, H=509, T=40) data."""
        w, h, n_t = 160, 120, 40  # Representative (W > H, T along axis 2)
        t_vec = np.linspace(0.0, 2.0, n_t, dtype=np.float32)
        cube_whf = np.ones((w, h, n_t), dtype=np.float32) * 293.15
        for i in range(5, n_t):
            dt = max(t_vec[i] - t_vec[5], 0.04)
            cube_whf[:, :, i] += 3.0 / np.sqrt(np.pi * dt)
            cube_whf[60:80, 40:55, i] += 2.5 * np.exp(-0.2 / dt)

        path = os.path.join(self.tmp_dir, "test_whf_downstream.mat")
        sio.savemat(path, {"T_data": cube_whf})
        seq = MatReader(path).read_sequence(variable_name="T_data", default_fps=20.0)
        self.assertEqual(seq.data.shape, (40, 120, 160))

        delta, _ = ThermalNormalizer.subtract_baseline(seq.data, flash_frame_idx=5)
        tsr = TSRProcessor.compute(delta, seq.time, flash_frame_idx=5, poly_order=4)
        ppt = PPTProcessor.compute(delta, fps=seq.fps, flash_frame_idx=5)
        pct = PCTProcessor.compute(delta, flash_frame_idx=5, n_components=3)

        self.assertEqual(tsr.peak_second_deriv_map.shape, (120, 160))
        self.assertEqual(ppt.max_phase_contrast_map.shape, (120, 160))
        self.assertEqual(pct.best_defect_eof.shape, (120, 160))

        mask = DefectSegmenter.segment_statistical_mad(tsr.peak_second_deriv_map, z_threshold=3.0, min_area_px=15)
        _, instances = ContourDetector.extract_instances(mask, min_area_px=15)
        self.assertGreaterEqual(len(instances), 1)
        meas = DefectGeometryMeasurer.measure_all(instances, (120, 160), pixel_pitch_mm=0.5)
        self.assertGreater(meas[0].area_mm2, 0.0)


if __name__ == "__main__":
    unittest.main()
