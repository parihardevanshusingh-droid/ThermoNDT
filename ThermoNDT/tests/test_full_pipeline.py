"""
ThermoNDT Full Pipeline Integration & Unit Test Suite
Tests Phase 2 (Preprocessing), Phase 3 (TSR, PPT, PCT, PLSR, HOS),
Phase 4 (Segmentation, Localization, Sizing), Phase 5-7 (ML, DL Autoencoder, PINN, Depth),
and Phase 8 (Reporting Exports).
"""

import os
import sys
import unittest
import numpy as np

current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.abspath(os.path.join(current_dir, ".."))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from ingestion.mat_reader import MatReader
from ingestion.metadata_extractor import STANDARD_MATERIALS
from data.generate_demo_data import generate_synthetic_pulsed_thermography_dataset

from preprocessing import ThermalDenoiser, ThermalNormalizer, BackgroundCorrector, ContrastEnhancer
from thermography import TSRProcessor, PPTProcessor, PCTProcessor, PLSRProcessor, ThermalFeatureExtractor
from computer_vision import DefectSegmenter, ContourDetector, DefectLocalizer, DefectGeometryMeasurer
from machine_learning import UnsupervisedAnomalyDetector, DefectClassifier, DefectFeatureBuilder
from deep_learning import ConvAutoencoder
from physics_informed import ThermalPINN, PhysicsDepthEstimator
from reporting import measurements_to_dataframe, export_csv_bytes, export_excel_bytes, export_pdf_bytes


class TestFullThermoNDTPipeline(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp_dir = tempfile.mkdtemp(prefix="thermondt_full_")
        cls.files = generate_synthetic_pulsed_thermography_dataset(
            output_dir=os.path.join(cls.tmp_dir, "raw"),
            annotations_dir=os.path.join(cls.tmp_dir, "annotations"),
            height=90,
            width=120,
            num_frames=60,
            fps=25.0,
            flash_frame_idx=5
        )
        cls.seq = MatReader(cls.files["mat_file"]).read_sequence()
        cls.alpha = STANDARD_MATERIALS["CFRP"].diffusivity_alpha

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_preprocessing_and_contrast_enhancer(self):
        clean = ThermalDenoiser.handle_missing_and_outliers(self.seq.data)
        clean = ThermalDenoiser.spatial_median(clean, ksize=3)
        clean = ThermalDenoiser.temporal_savgol(clean, window_length=7, polyorder=3)
        delta, baseline = ThermalNormalizer.subtract_baseline(clean, flash_frame_idx=5)
        bg_corr = BackgroundCorrector.spatial_illumination_flattening(delta)
        self.assertEqual(delta.shape, self.seq.data.shape)
        self.assertEqual(baseline.shape, (90, 120))
        clipped, vmin, vmax = ContrastEnhancer.apply_level_span(clean[15])
        self.assertGreater(vmax, vmin)
        self.assertEqual(bg_corr.shape, self.seq.data.shape)

    def test_thermography_signal_processing_and_sizing_and_depth(self):
        delta, _ = ThermalNormalizer.subtract_baseline(self.seq.data, flash_frame_idx=5)
        bg_corr = BackgroundCorrector.spatial_illumination_flattening(delta)

        tsr = TSRProcessor.compute(delta, self.seq.time, flash_frame_idx=5, poly_order=5)
        ppt = PPTProcessor.compute(bg_corr, fps=self.seq.fps, flash_frame_idx=5)
        pct = PCTProcessor.compute(bg_corr, flash_frame_idx=5, n_components=4)
        plsr = PLSRProcessor.compute(bg_corr, self.seq.time, flash_frame_idx=5, n_components=3)
        hos = ThermalFeatureExtractor.compute_hos_maps(delta, flash_frame_idx=5)

        self.assertEqual(tsr.peak_second_deriv_map.shape, (90, 120))
        self.assertEqual(ppt.max_phase_contrast_map.shape, (90, 120))
        self.assertEqual(pct.best_defect_eof.shape, (90, 120))
        self.assertEqual(plsr.defect_contrast_map.shape, (90, 120))
        self.assertIn("skewness", hos)

        # Segment and detect synthetic defects
        mask = DefectSegmenter.segment_statistical_mad(tsr.peak_second_deriv_map, z_threshold=3.0, min_area_px=10)
        labeled, instances = ContourDetector.extract_instances(mask, min_area_px=10)
        self.assertGreaterEqual(len(instances), 1, "Should detect at least one synthetic defect in TSR map.")

        # Measure with spatial calibration
        meas_cal = DefectGeometryMeasurer.measure_all(instances, (90, 120), pixel_pitch_mm=0.5, anomaly_map=tsr.peak_second_deriv_map)
        self.assertTrue(meas_cal[0].is_spatially_calibrated)
        self.assertIsNotNone(meas_cal[0].area_mm2)
        self.assertGreater(meas_cal[0].length_mm, 0.0)

        # Measure without spatial calibration -> mm fields must strictly stay None
        meas_uncal = DefectGeometryMeasurer.measure_all(instances, (90, 120), pixel_pitch_mm=None)
        self.assertFalse(meas_uncal[0].is_spatially_calibrated)
        self.assertIsNone(meas_uncal[0].area_mm2)

        # Untrained classifier must strictly return Unknown Thermal Anomaly
        clf = DefectClassifier()
        feats = DefectFeatureBuilder.extract_for_instances(
            instances, delta, self.seq.time, tsr.peak_second_deriv_map, tsr.peak_time_map, ppt.max_phase_contrast_map, 5
        )
        preds = clf.predict(feats)
        self.assertEqual(preds[0]["predicted_class"], "Unknown Thermal Anomaly")

        # Physics depth estimation
        obs_t = float(self.seq.time[-1] - self.seq.time[5])
        depths = PhysicsDepthEstimator.estimate_for_defects(
            instances, meas_cal, tsr.peak_time_map, ppt.dominant_freq_map, self.alpha, obs_t
        )
        self.assertEqual(len(depths), len(instances))

        # Overlay & Exports
        overlay = DefectLocalizer.render_annotated_overlay(self.seq.data[15], instances, meas_cal)
        self.assertEqual(overlay.shape, (90, 120, 3))
        df = measurements_to_dataframe(meas_cal)
        self.assertGreater(len(export_csv_bytes(df)), 10)
        self.assertGreater(len(export_excel_bytes(df, {"Material": "CFRP"})), 100)
        self.assertGreater(len(export_pdf_bytes(df, {"Material": "CFRP"}, overlay_rgb=overlay)), 500)

    def test_unsupervised_ml_dl_and_pinn(self):
        delta, _ = ThermalNormalizer.subtract_baseline(self.seq.data, flash_frame_idx=5)
        tsr = TSRProcessor.compute(delta, self.seq.time, flash_frame_idx=5, poly_order=4)

        # ConvAutoencoder anomaly scoring
        stack = np.stack([tsr.peak_second_deriv_map, tsr.peak_second_deriv_map], axis=-1)
        ae_map, loss_val = ConvAutoencoder.fit_and_score_anomaly(stack, epochs=10)
        self.assertEqual(ae_map.shape, (90, 120))
        self.assertTrue(np.isfinite(loss_val))

        # PINN inversion
        pinn_res = ThermalPINN.fit_sequence(
            delta, self.seq.time, flash_frame_idx=5, alpha_physical=self.alpha, pixel_pitch_mm=0.5, epochs=15, num_collocation=512
        )
        self.assertEqual(pinn_res.pde_residual_map.shape, (90, 120))
        self.assertEqual(pinn_res.effective_diffusivity_map.shape, (90, 120))
        self.assertTrue(np.all(np.isfinite(pinn_res.effective_diffusivity_map)))


if __name__ == "__main__":
    unittest.main()
