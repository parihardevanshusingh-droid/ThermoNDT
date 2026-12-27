"""
ThermoNDT Quantitative Validation & False-Positive Rejection Test Suite
Tests:
  1. Actual demo MAT file (all 3 artificial defects vs ground truth: P, R, F1, size error, coords)
  2. Empty defect-free panel with strong non-uniform heating & noise -> 0 false positives
  3. Flat noise-only sequence (no flash) -> 0 false positives
  4. Harsh stress test: real defects + 3-frame transient glare + persistent isolated hot/cold
     pixels + tilted heating gradient + warm border strip -> rejects artefacts, retains defects
  5. Nearby separate defects (closely spaced, weakly bridged) -> NOT merged
  6. Uncalibrated MAT file -> NO fabricated mm sizes, exact depth unavailable message
  7. NaN / Inf / bad pixel tracking in MatReader
  8. CalibratedDepthModel fit / predict / save / load
  9. All 6 diagnostic images match exact original (H, W) coordinate dimensions
"""

import os
import sys
import tempfile
import shutil
import unittest
import numpy as np
import pandas as pd
import scipy.io as sio

current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.abspath(os.path.join(current_dir, ".."))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from ingestion.mat_reader import MatReader
from data.generate_demo_data import generate_synthetic_pulsed_thermography_dataset
from preprocessing.denoising import ThermalDenoiser
from preprocessing.background_correction import BackgroundCorrector
from thermography.pixel_analysis import PixelThermalAnalyzer
from thermography.tsr import TSRProcessor
from thermography.ppt import PPTProcessor
from thermography.pct import PCTProcessor
from computer_vision.defect_pipeline import PixelLevelDefectDetector, DetectionPipelineConfig
from computer_vision.measurement import DefectGeometryMeasurer
from computer_vision.defect_localisation import DefectLocalizer
from physics_informed.depth_estimation import PhysicsDepthEstimator, CalibratedDepthModel, DEPTH_UNAVAILABLE_MSG
from evaluation import compute_segmentation_metrics
from run_inspection import run_mat_inspection


class TestDefectDetectionValidation(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.mkdtemp(prefix="thermondt_val_")
        cls.demo_mat = os.path.join(root_dir, "data", "raw", "synthetic_cfrp_pulsed_thermography.mat")
        cls.demo_gt = os.path.join(root_dir, "data", "annotations", "ground_truth_defects.csv")
        if not os.path.exists(cls.demo_mat) or not os.path.exists(cls.demo_gt):
            generate_synthetic_pulsed_thermography_dataset(
                output_dir=os.path.join(root_dir, "data", "raw"),
                annotations_dir=os.path.join(root_dir, "data", "annotations"),
            )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    @staticmethod
    def _run_pipeline(cube, time_vec, fps, flash_idx=None, z_thresh=3.5, min_area_px=15):
        clean = ThermalDenoiser.handle_missing_and_outliers(cube)
        clean = ThermalDenoiser.spatial_median(clean, ksize=3)
        if clean.shape[0] >= 7:
            den = ThermalDenoiser.temporal_savgol(clean, window_length=9, polyorder=3)
        else:
            den = clean
        pix = PixelThermalAnalyzer.analyze(den, time_vec, flash_frame_idx=flash_idx, poly_bg_order=2)
        bg, _ = BackgroundCorrector.polynomial_surface_detrend_cube(pix.delta_t_cube, order=2)
        tsr = TSRProcessor.compute(pix.delta_t_cube, time_vec, flash_frame_idx=pix.flash_frame_idx, poly_order=5)
        ppt = PPTProcessor.compute(bg, fps=fps, flash_frame_idx=pix.flash_frame_idx)
        pct = PCTProcessor.compute(bg, flash_frame_idx=pix.flash_frame_idx, n_components=5)
        det = PixelLevelDefectDetector.detect(
            pix, tsr, ppt, pct, config=DetectionPipelineConfig(z_threshold=z_thresh, min_area_px=min_area_px)
        )
        return pix, det

    def test_01_actual_demo_mat_quantitative_validation(self):
        out_dir = os.path.join(self.tmp_dir, "demo_out")
        res = run_mat_inspection(self.demo_mat, output_dir=out_dir)
        seq = res["sequence"]
        det = res["detection_result"]
        meas = res["measurements"]
        gt = pd.read_csv(self.demo_gt)

        h, w = seq.height, seq.width
        yy, xx = np.mgrid[0:h, 0:w]
        gt_mask = np.zeros((h, w), dtype=bool)
        for _, r in gt.iterrows():
            rad = (r["diameter_mm"] / 0.5) / 2.0
            gt_mask |= ((xx - r["center_x_px"]) ** 2 + (yy - r["center_y_px"]) ** 2) <= rad ** 2

        metrics = compute_segmentation_metrics(det.binary_mask, gt_mask)
        f1 = metrics["dice"]
        print(
            f"\n[DEMO MAT] shape={seq.data.shape} flash={res['pixel_analysis'].flash_frame_idx} "
            f"detected={len(meas)} (confirmed={det.summary['confirmed_count']}, "
            f"potential={det.summary['potential_count']}, rejected={det.summary['rejected_count']}) "
            f"P={metrics['pixel_precision']:.3f} R={metrics['pixel_recall']:.3f} F1={f1:.3f} IoU={metrics['iou']:.3f}"
        )
        # All 3 ground-truth defects must be detected with high precision and no false background detections
        self.assertEqual(len(meas), 3, f"Expected 3 defects on demo MAT; got {len(meas)}")
        self.assertGreater(metrics["pixel_precision"], 0.85)
        self.assertGreater(metrics["pixel_recall"], 0.70)
        self.assertGreater(f1, 0.80)

        # Verify coordinates and sizes match ground truth closely
        for _, r in gt.iterrows():
            best = min(meas, key=lambda m: np.hypot(m.centroid_x_px - r["center_x_px"], m.centroid_y_px - r["center_y_px"]))
            dist_px = float(np.hypot(best.centroid_x_px - r["center_x_px"], best.centroid_y_px - r["center_y_px"]))
            size_err_pct = abs(best.equivalent_diameter_mm - r["diameter_mm"]) / r["diameter_mm"] * 100.0
            print(
                f"  GT#{int(r['defect_id'])} ({r['center_x_px']},{r['center_y_px']}) d={r['diameter_mm']}mm "
                f"<-> D{best.defect_id} ({best.centroid_x_px:.1f},{best.centroid_y_px:.1f}) "
                f"d={best.equivalent_diameter_mm:.2f}mm err={size_err_pct:.1f}% dist={dist_px:.2f}px "
                f"status={best.detection_status} conf={best.confidence_score:.2f} z_est={best.depth_mm}"
            )
            self.assertLess(dist_px, 3.0)
            self.assertLess(size_err_pct, 25.0)

        # Verify all 6 diagnostic images exist and have exact 1:1 original image shape
        self.assertEqual(len(res["diagnostic_images"]), 6)
        for name, img in res["diagnostic_images"].items():
            self.assertEqual(img.shape, (h, w, 3), f"Image '{name}' shape mismatch")

        # Verify intermediate audit files saved
        for key in ("csv_report", "excel_report", "pdf_report", "intermediate_maps_npz", "thermal_curves_npz", "summary_json"):
            self.assertTrue(os.path.exists(res["saved_paths"][key]))

    def test_02_empty_panel_nonuniform_heating_zero_fp(self):
        rng = np.random.default_rng(7)
        h, w, nt = 120, 160, 100
        yy, xx = np.mgrid[0:h, 0:w]
        ill = np.exp(-((yy - 50) ** 2 + (xx - 70) ** 2) / (2 * 90 ** 2))
        ill = 0.65 + 0.35 * (ill / ill.max())
        t_vec = np.arange(nt, dtype=np.float32) / 25.0
        cube = np.ones((nt, h, w), dtype=np.float32) * 293.15
        for i in range(nt):
            if i >= 5:
                tp_s = (i - 4) / 25.0
                cube[i] += (6000.0 / (1130.0 * np.sqrt(np.pi * tp_s))) * ill
            cube[i] += rng.normal(0, 0.03, (h, w)).astype(np.float32)

        _, det = self._run_pipeline(cube, t_vec, 25.0, flash_idx=None)
        print(f"\n[EMPTY NON-UNIFORM HEATING] accepted={len(det.instances)} rejected={len(det.rejected_candidates)} max_prob={det.anomaly_probability_map.max():.3f}")
        self.assertEqual(len(det.instances), 0)

    def test_03_flat_noise_only_zero_fp(self):
        rng = np.random.default_rng(11)
        t_vec = np.arange(60, dtype=np.float32) / 25.0
        flat = 293.15 + rng.normal(0, 0.05, (60, 100, 120)).astype(np.float32)
        _, det = self._run_pipeline(flat, t_vec, 25.0, flash_idx=None)
        print(f"\n[FLAT NOISE ONLY] accepted={len(det.instances)} max_prob={det.anomaly_probability_map.max():.3f}")
        self.assertEqual(len(det.instances), 0)

    def test_04_stress_test_glare_hotpixels_edge_gradient(self):
        seq = MatReader(self.demo_mat).read_sequence()
        gt = pd.read_csv(self.demo_gt)
        h, w = seq.height, seq.width
        yy, xx = np.mgrid[0:h, 0:w]
        gt_mask = np.zeros((h, w), dtype=bool)
        for _, r in gt.iterrows():
            rad = (r["diameter_mm"] / 0.5) / 2.0
            gt_mask |= ((xx - r["center_x_px"]) ** 2 + (yy - r["center_y_px"]) ** 2) <= rad ** 2

        noisy = seq.data.copy()
        grad = (0.3 * (xx / w) + 0.25 * (yy / h)).astype(np.float32)
        for i in range(5, seq.num_frames):
            noisy[i] += grad * (noisy[i].mean() - 293.15) * 0.6
        # 3-frame transient reflection glare
        noisy[20:23, 18:34, 122:142] += 4.5
        # persistent isolated hot & cold pixels
        for (py, px) in [(10, 10), (15, 70), (105, 140), (100, 20)]:
            noisy[:, py, px] += 8.0
        # warm border edge strip
        noisy[5:, 0:4, :] += 1.2

        _, det = self._run_pipeline(noisy, seq.time, seq.fps, flash_idx=5)
        metrics = compute_segmentation_metrics(det.binary_mask, gt_mask)
        print(
            f"\n[STRESS TEST] accepted={len(det.instances)} rejected={len(det.rejected_candidates)} "
            f"P={metrics['pixel_precision']:.3f} R={metrics['pixel_recall']:.3f} F1={metrics['dice']:.3f}"
        )
        for inst in det.instances:
            print(f"  ACCEPTED D{inst['defect_id']} bbox={inst['bbox']} status={inst['detection_status']} conf={inst['confidence_score']:.2f}")
        for rej in det.rejected_candidates:
            print(f"  REJECTED C{rej['candidate_id']} bbox={rej['bbox']} reason={rej['rejection_reasons']}")

        # Glare region must NOT be accepted!
        glare_box = det.binary_mask[18:34, 122:142]
        self.assertEqual(int(glare_box.sum()), 0, "Transient 3-frame glare must be rejected!")
        # Border strip must NOT be accepted!
        self.assertEqual(int(det.binary_mask[0:4, :].sum()), 0, "Border strip must be rejected!")
        # High precision across real defects
        self.assertGreater(metrics["pixel_precision"], 0.80)
        self.assertGreater(metrics["pixel_recall"], 0.65)

    def test_05_nearby_defects_not_merged(self):
        rng = np.random.default_rng(42)
        h, w, nt, fps = 100, 140, 80, 25.0
        t_vec = np.arange(nt, dtype=np.float32) / fps
        yy, xx = np.mgrid[0:h, 0:w]
        d1 = ((xx - 55) ** 2 + (yy - 50) ** 2) <= 9 ** 2
        d2 = ((xx - 75) ** 2 + (yy - 50) ** 2) <= 9 ** 2  # only 2 px gap!
        cube = np.ones((nt, h, w), dtype=np.float32) * 293.15
        for i in range(nt):
            if i >= 5:
                tp_s = (i - 4) / fps
                base = 5.0 / np.sqrt(np.pi * tp_s)
                cube[i] += base
                sig = 1.6 * base * np.exp(-0.15 / tp_s)
                cube[i, d1] += sig
                cube[i, d2] += sig
            cube[i] += rng.normal(0, 0.025, (h, w)).astype(np.float32)

        _, det = self._run_pipeline(cube, t_vec, fps, flash_idx=5)
        print(f"\n[NEARBY DEFECTS] detected={len(det.instances)} (expected 2 separate)")
        self.assertEqual(len(det.instances), 2, f"Nearby defects should stay separate; got {len(det.instances)}")

    def test_06_uncalibrated_mat_never_fabricates_mm_or_depth(self):
        # Create a minimal MAT file with NO calibration metadata
        h, w, nt, fps = 80, 100, 60, 25.0
        t_vec = np.arange(nt, dtype=np.float32) / fps
        yy, xx = np.mgrid[0:h, 0:w]
        d1 = ((xx - 50) ** 2 + (yy - 40) ** 2) <= 8 ** 2
        cube_whf = np.ones((w, h, nt), dtype=np.float32) * 300.0
        for i in range(5, nt):
            tp_s = (i - 4) / fps
            base = 4.0 / np.sqrt(np.pi * tp_s)
            cube_whf[:, :, i] += base
            cube_whf[:, :, i][d1.T] += 1.8 * base * np.exp(-0.15 / tp_s)

        mat_p = os.path.join(self.tmp_dir, "uncalibrated.mat")
        # Include ONLY raw temperature matrix + time vector (no pixel_pitch_mm, no material/diffusivity)
        sio.savemat(mat_p, {"T": cube_whf, "time_sec": t_vec})
        res = run_mat_inspection(mat_p, output_dir=os.path.join(self.tmp_dir, "uncal_out"), default_fps=fps)
        self.assertGreaterEqual(len(res["measurements"]), 1)
        m = res["measurements"][0]
        self.assertFalse(m.is_spatially_calibrated)
        self.assertIsNone(m.area_mm2)
        self.assertIsNone(m.equivalent_diameter_mm)
        self.assertIsNone(m.depth_mm)
        self.assertEqual(m.depth_status, DEPTH_UNAVAILABLE_MSG)
        self.assertEqual(res["depth_estimates"][0].validation_status, DEPTH_UNAVAILABLE_MSG)

    def test_07_nan_inf_reporting_in_mat_reader(self):
        arr = np.ones((30, 40, 20), dtype=np.float32) * 300.0
        arr[5, 6, 3] = np.nan
        arr[10, 11, 4] = np.inf
        arr[12, 13, 5] = -np.inf
        mat_p = os.path.join(self.tmp_dir, "bad_vals.mat")
        sio.savemat(mat_p, {"thermal": arr})
        seq = MatReader(mat_p).read_sequence()
        self.assertEqual(seq.metadata["nan_count"], 1)
        self.assertEqual(seq.metadata["inf_count"], 2)
        self.assertEqual(seq.metadata["bad_value_count"], 3)
        self.assertEqual(seq.metadata["bad_pixel_count"], 3)
        self.assertTrue(np.all(np.isfinite(seq.data)))

    def test_08_calibrated_depth_model_persistence(self):
        feats = [
            {"tsr_peak_time_s": 0.2, "contrast_time_to_peak_s": 0.3, "ppt_dominant_freq_hz": 1.2, "ppt_max_phase_rad": 0.5, "ppt_phase_slope": -0.2, "decay_ratio": 0.4, "max_contrast": 1.5, "mean_contrast": 0.8},
            {"tsr_peak_time_s": 0.8, "contrast_time_to_peak_s": 1.0, "ppt_dominant_freq_hz": 0.6, "ppt_max_phase_rad": 0.4, "ppt_phase_slope": -0.4, "decay_ratio": 0.6, "max_contrast": 1.0, "mean_contrast": 0.5},
            {"tsr_peak_time_s": 1.8, "contrast_time_to_peak_s": 2.1, "ppt_dominant_freq_hz": 0.3, "ppt_max_phase_rad": 0.3, "ppt_phase_slope": -0.7, "decay_ratio": 0.75, "max_contrast": 0.5, "mean_contrast": 0.25},
        ]
        y_true = np.array([0.6, 1.2, 1.8])
        model = CalibratedDepthModel(model_type="ridge")
        model.fit(feats, y_true, metadata={"specimen": "step_wedge"})
        m_path = os.path.join(self.tmp_dir, "depth_model.pkl")
        model.save(m_path)
        loaded = CalibratedDepthModel.load(m_path)
        self.assertTrue(loaded.is_trained)
        pred = loaded.predict(feats[1])
        self.assertAlmostEqual(pred, 1.2, delta=0.25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
