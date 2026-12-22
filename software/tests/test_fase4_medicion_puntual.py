import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from python.scripts.fase4_medicion_puntual import (
    DEFAULT_PROFILE,
    add_reference_comparison,
    acquire_data_engine_window,
    build_measurement_record,
    choose_potentiometer,
    load_profile,
    save_profile,
)
from python.scripts.medir_puntual import assess_stability, estimate_value
from python.scripts.capturar_ventana import load_channel


class TestPhase4Orchestrator(unittest.TestCase):
    def test_random_selection_is_reproducible(self):
        config = Path("software/sensors_config.yaml")
        first, seed = choose_potentiometer(config, "random", 123)
        second, _ = choose_potentiometer(config, "random", seed)
        self.assertEqual(first, second)

    def test_profile_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            profile_path = Path(directory) / "profile.yaml"
            profile = {"samples": 50, "data_mode": "replace"}
            save_profile(profile_path, profile)
            self.assertEqual(load_profile(profile_path), profile)

    def test_loads_recommended_experimental_profile(self):
        profile = load_profile(DEFAULT_PROFILE)

        self.assertEqual(profile["rate"], 1000.0)
        self.assertEqual(profile["samples"], 250)
        self.assertEqual(profile["estimator"], "iqr_filtered_mean")
        self.assertGreater(profile["stability"]["max_std_v"], 0)

    def test_loads_recommended_experimental_profile(self):
        profile = load_profile(DEFAULT_PROFILE)

        self.assertEqual(profile["rate"], 1000.0)
        self.assertEqual(profile["samples"], 250)
        self.assertEqual(profile["estimator"], "iqr_filtered_mean")
        self.assertGreater(profile["stability"]["max_std_v"], 0)

    def test_manual_selection_must_be_potentiometer(self):
        with self.assertRaises(ValueError):
            choose_potentiometer(
                Path("software/sensors_config.yaml"),
                "CH01",
                None,
            )

    def test_live_window_uses_data_engine_and_profile_rate(self):
        loader = Mock()
        loader.channels = [SimpleNamespace(id="CH01"), SimpleNamespace(id="CH02")]
        manager = Mock()
        engine = Mock()
        engine.buffer.available_samples = 4
        engine.buffer.dropped_samples = 0
        engine.read.return_value = np.array(
            [[1.0, 1.1, 1.2, 1.3], [2.0, 2.1, 2.2, 2.3]]
        )

        with (
            patch(
                "python.scripts.fase4_medicion_puntual.ConfigLoader",
                return_value=loader,
            ),
            patch(
                "python.scripts.fase4_medicion_puntual.DeviceManager",
                return_value=manager,
            ) as device_manager,
            patch(
                "python.scripts.fase4_medicion_puntual.DataEngine",
                return_value=engine,
            ),
        ):
            result, dropped = acquire_data_engine_window(
                Path("config.yaml"),
                ["CH01", "CH02"],
                rate=1000.0,
                samples=4,
                samples_per_read=2,
                read_timeout_s=1.0,
            )

        self.assertEqual(dropped, 0)
        np.testing.assert_array_equal(result["CH01"], [1.0, 1.1, 1.2, 1.3])
        np.testing.assert_array_equal(result["CH02"], [2.0, 2.1, 2.2, 2.3])
        self.assertEqual(
            device_manager.call_args.kwargs["sampling_rate_hz"],
            1000.0,
        )
        engine.close.assert_called_once_with()

    def test_accepts_stable_window(self):
        result = assess_stability(
            np.array([1.0, 1.001, 0.999, 1.0]),
            rate=100.0,
            estimator="mean",
            max_std_v=0.001,
            max_range_v=0.003,
            max_trend_v_per_s=0.1,
        )

        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["reason"], "ok")
        self.assertAlmostEqual(result["final_value_v"], 1.0)

    def test_rejects_multiple_stability_failures(self):
        result = assess_stability(
            np.array([0.0, 1.0, 0.0, 1.0]),
            rate=1.0,
            estimator="median",
            max_std_v=0.1,
            max_range_v=0.5,
            max_trend_v_per_s=0.1,
        )

        self.assertEqual(result["status"], "rejected")
        self.assertIn("std_excede_umbral", result["reason"])
        self.assertIn("rango_excede_umbral", result["reason"])

    def test_robust_estimator_rejects_impulsive_outlier(self):
        values = np.array([1.0] * 99 + [100.0])

        self.assertGreater(estimate_value(values, "mean"), 1.0)
        self.assertAlmostEqual(estimate_value(values, "iqr_filtered_mean"), 1.0)
        self.assertAlmostEqual(estimate_value(values, "mad_filtered_mean"), 1.0)

    def test_rejects_temporal_gap_of_seventy_milliseconds(self):
        times = np.array([0.0, 0.001, 0.002, 0.072, 0.073])
        result = assess_stability(
            np.ones(times.size),
            rate=1000.0,
            estimator="median",
            max_std_v=0.1,
            max_range_v=0.1,
            max_trend_v_per_s=0.1,
            max_iqr_v=0.1,
            max_dt_relative_error=0.25,
            sample_times_s=times,
        )

        self.assertFalse(result["continuous"])
        self.assertEqual(result["status"], "rejected")
        self.assertIn("hueco_temporal_excede_tolerancia", result["reason"])

    def test_measurement_record_preserves_raw_voltage_and_applies_phase3_calibration(self):
        _, channel, _ = load_channel(Path("software/sensors_config.yaml"), "CH01")
        offset = channel["amplifier_offset_v"]
        values = np.array([offset + 0.001, offset + 0.0011, offset + 0.0009])
        result = build_measurement_record(
            "CH01",
            channel,
            values,
            rate=1000.0,
            estimator="median",
            criteria={
                "max_std_v": 1.0,
                "max_iqr_v": 1.0,
                "max_range_v": 1.0,
                "max_trend_v_per_s": 1.0,
                "max_dt_relative_error": 0.25,
            },
            sample_times_s=np.arange(values.size) / 1000.0,
        )

        self.assertAlmostEqual(result["final_value_raw_v"], np.median(values))
        self.assertAlmostEqual(
            result["final_value_engineering"],
            4.0
            * 0.001
            / (
                channel["excitation_voltage_v"]
                * channel["amplifier_gain"]
                * channel["gauge_factor"]
            )
            * 1e6,
        )
        self.assertEqual(result["engineering_unit"], "ue")
        self.assertTrue(result["stable"])

    def test_potentiometer_measurement_records_error_against_reference_mm(self):
        record = {
            "sensor_type": "potentiometer_displacement",
            "final_value_engineering": 12.4,
        }

        result = add_reference_comparison(record, 12.0)

        self.assertEqual(result["reference_displacement_mm"], 12.0)
        self.assertAlmostEqual(result["reference_error_mm"], 0.4)

    def test_robust_estimator_rejects_impulsive_outlier(self):
        values = np.array([1.0] * 99 + [100.0])

        self.assertGreater(estimate_value(values, "mean"), 1.0)
        self.assertAlmostEqual(estimate_value(values, "iqr_filtered_mean"), 1.0)
        self.assertAlmostEqual(estimate_value(values, "mad_filtered_mean"), 1.0)

    def test_rejects_temporal_gap_of_seventy_milliseconds(self):
        times = np.array([0.0, 0.001, 0.002, 0.072, 0.073])
        result = assess_stability(
            np.ones(times.size),
            rate=1000.0,
            estimator="median",
            max_std_v=0.1,
            max_range_v=0.1,
            max_trend_v_per_s=0.1,
            max_iqr_v=0.1,
            max_dt_relative_error=0.25,
            sample_times_s=times,
        )

        self.assertFalse(result["continuous"])
        self.assertEqual(result["status"], "rejected")
        self.assertIn("hueco_temporal_excede_tolerancia", result["reason"])

    def test_measurement_record_preserves_raw_voltage_and_applies_phase3_calibration(self):
        _, channel, _ = load_channel(Path("software/sensors_config.yaml"), "CH01")
        offset = channel["amplifier_offset_v"]
        values = np.array([offset + 0.001, offset + 0.0011, offset + 0.0009])
        result = build_measurement_record(
            "CH01",
            channel,
            values,
            rate=1000.0,
            estimator="median",
            criteria={
                "max_std_v": 1.0,
                "max_iqr_v": 1.0,
                "max_range_v": 1.0,
                "max_trend_v_per_s": 1.0,
                "max_dt_relative_error": 0.25,
            },
            sample_times_s=np.arange(values.size) / 1000.0,
        )

        self.assertAlmostEqual(result["final_value_raw_v"], np.median(values))
        self.assertAlmostEqual(
            result["final_value_engineering"],
            4.0 * 0.001 / (
                channel["excitation_voltage_v"]
                * channel["amplifier_gain"]
                * channel["gauge_factor"]
            )
            * 1e6,
        )
        self.assertEqual(result["engineering_unit"], "ue")
        self.assertTrue(result["stable"])

    def test_rejects_invalid_stability_threshold(self):
        with self.assertRaises(ValueError):
            assess_stability(
                np.ones(4),
                rate=100.0,
                estimator="mean",
                max_std_v=-0.1,
                max_range_v=0.1,
                max_trend_v_per_s=0.1,
            )


if __name__ == "__main__":
    unittest.main()
