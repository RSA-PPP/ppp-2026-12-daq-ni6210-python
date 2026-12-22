import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from python.scripts import calibrar_potenciometros
from python.scripts.analizar_diafonia_potenciometros import (
    analyze_trial,
    discover_channel_columns,
    run_analysis,
)
from python.scripts.calibrar_potenciometros import fit_channel, plot_channel
from python.scripts.adquirir_potenciometro import (
    append_raw_samples,
    append_record,
)
from python.scripts.capturar_potenciometros_multicanal import (
    append_phase,
    csv_fields,
    load_potentiometers,
    prepare_output,
    validate_matrix,
)


CHANNEL_IDS = [f"CH{number:02d}_POT{number - 2}" for number in range(3, 15)]


def make_cross_talk_frame() -> pd.DataFrame:
    rows = []
    run_id = "synthetic-run"
    source_id = CHANNEL_IDS[0]
    victim_id = CHANNEL_IDS[1]
    for phase in ("baseline", "movement"):
        for sample_index in range(30):
            source_voltage = (
                1.0 + sample_index / 29.0 if phase == "movement" else 1.0
            )
            row = {
                "run_id": run_id,
                "trial_index": 1,
                "source_channel": source_id,
                "victim_channel_ids": victim_id,
                "phase": phase,
                "phase_started_utc": "2026-12-07T00:00:00+00:00",
                "sampling_rate_hz": 100.0,
                "sample_index": sample_index,
                "time_s": sample_index / 100.0,
            }
            for channel_id in CHANNEL_IDS:
                row[f"{channel_id}_V"] = 1.0
            row[f"{source_id}_V"] = source_voltage
            row[f"{victim_id}_V"] = (
                2.0 + 0.1 * (source_voltage - 1.0)
                if phase == "movement"
                else 2.0
            )
            rows.append(row)
    return pd.DataFrame(rows)


class TestPhase5PotentiometerTools(unittest.TestCase):
    def test_configuration_contains_twelve_potentiometers_and_unique_csv_columns(self):
        _, rate, channels = load_potentiometers(
            Path("software/sensors_config.yaml")
        )

        self.assertEqual(len(channels), 12)
        self.assertEqual(rate, 100.0)
        self.assertEqual(
            len(csv_fields([str(channel["id"]) for channel in channels])),
            9 + len(channels),
        )

    def test_validates_simultaneous_acquisition_matrix_shape(self):
        values = np.arange(36, dtype=float).reshape(12, 3)

        np.testing.assert_array_equal(validate_matrix(values, 12, 3), values)
        with self.assertRaises(ValueError):
            validate_matrix(np.ones((3, 12)), 12, 3)

    def test_calibration_capture_writes_summary_and_raw_sample_schemas(self):
        values = np.array([1.0, 1.1, 0.9])
        with tempfile.TemporaryDirectory() as directory:
            summary_path = Path(directory) / "summary.csv"
            samples_path = Path(directory) / "samples.csv"
            common = {
                "run_id": "test-run",
                "timestamp": "2026-12-07T00:00:00+00:00",
                "channel_id": "CH03_POT1",
                "physical_name": "ai2",
                "displacement_mm": 5.0,
                "direction": "up",
                "rate": 100.0,
                "values": values,
                "reference_instrument": "graduated knob",
                "reference_resolution_mm": 0.1,
            }

            append_record(summary_path, **common)
            append_raw_samples(samples_path, **common)

            summary = pd.read_csv(summary_path)
            raw_samples = pd.read_csv(samples_path)
            self.assertEqual(len(summary), 1)
            self.assertEqual(len(raw_samples), 3)
            self.assertAlmostEqual(summary.loc[0, "voltage_mean_v"], 1.0)
            self.assertEqual(
                raw_samples["sample_index"].tolist(),
                [0, 1, 2],
            )
            self.assertEqual(raw_samples["voltage_v"].tolist(), values.tolist())

    def test_calibration_fit_reports_linearity_hysteresis_and_repeats(self):
        rows = []
        for displacement_mm in (0.0, 5.0, 10.0):
            voltage = (displacement_mm - 1.0) / 2.0
            for direction in ("up", "down"):
                for offset in (-0.0001, 0.0001):
                    rows.append(
                        {
                            "channel_id": "CH03_POT1",
                            "displacement_mm": displacement_mm,
                            "voltage_mean_v": voltage + offset,
                            "voltage_std_v": 0.00001,
                            "direction": direction,
                        }
                    )

        result = fit_channel(pd.DataFrame(rows), "CH03_POT1")

        self.assertAlmostEqual(result["slope_mm_per_v"], 2.0, places=3)
        self.assertGreater(result["r_squared"], 0.999)
        self.assertLess(result["nonlinearity_percent_full_scale"], 0.01)
        self.assertTrue(result["repeatability_evaluated"])
        self.assertGreater(result["repeatability_groups"], 0)
        self.assertLess(result["hysteresis_percent_full_scale"], 0.01)

    def test_calibration_plot_is_generated_from_summary_csv_columns(self):
        rows = pd.DataFrame(
            [
                {
                    "channel_id": "CH03_POT1",
                    "direction": direction,
                    "voltage_mean_v": voltage,
                    "voltage_std_v": 0.001,
                    "displacement_mm": 2.0 * voltage + 1.0,
                }
                for direction in ("up", "down")
                for voltage in (0.0, 1.0, 2.0)
            ]
        )
        result = fit_channel(rows, "CH03_POT1")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "calibration.png"
            points = plot_channel(rows, result, output)

            self.assertTrue(output.is_file())
            self.assertIn("fitted_displacement_mm", points)
            self.assertIn("residual_mm", points)

    def test_calibration_cli_writes_all_evidence_products_from_summary_csv(self):
        frame = pd.DataFrame(
            [
                {
                    "channel_id": "CH03_POT1",
                    "direction": direction,
                    "displacement_mm": displacement,
                    "voltage_mean_v": displacement / 2.0,
                    "voltage_std_v": 0.001,
                }
                for direction in ("up", "down")
                for displacement in (0.0, 5.0, 10.0)
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "calibration.csv"
            output_json = root / "results.json"
            output_csv = root / "summary.csv"
            points_csv = root / "points.csv"
            frame.to_csv(input_path, index=False)
            with patch(
                "sys.argv",
                [
                    "calibrar_potenciometros.py",
                    "--input",
                    str(input_path),
                    "--output",
                    str(output_json),
                    "--csv-output",
                    str(output_csv),
                    "--points-output",
                    str(points_csv),
                    "--plot-dir",
                    str(root),
                ],
            ):
                exit_code = calibrar_potenciometros.main()

            self.assertEqual(exit_code, 0)
            self.assertTrue(output_json.is_file())
            self.assertTrue(output_csv.is_file())
            self.assertTrue(points_csv.is_file())
            self.assertTrue((root / "ch03_pot1_calibracion.png").is_file())

    def test_crosstalk_capture_csv_stores_all_channels_per_sample(self):
        channel_ids = CHANNEL_IDS
        fields = csv_fields(channel_ids)
        values = np.arange(24, dtype=float).reshape(12, 2)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "capture.csv"
            prepare_output(output, fields, replace=False)

            append_phase(
                output,
                fields,
                channel_ids,
                values,
                run_id="run",
                trial_index=1,
                source_id=channel_ids[0],
                victim_ids=channel_ids[1:],
                phase="baseline",
                rate=100.0,
            )

            frame = pd.read_csv(output)
            self.assertEqual(len(frame), 2)
            self.assertEqual(frame["phase"].unique().tolist(), ["baseline"])
            self.assertEqual(
                frame.loc[0, f"{channel_ids[-1]}_V"],
                values[-1, 0],
            )

    def test_cross_talk_analyzer_finds_known_source_victim_coupling(self):
        frame = make_cross_talk_frame()
        channel_columns = discover_channel_columns(frame)

        results = analyze_trial(frame, channel_columns)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source_channel"], CHANNEL_IDS[0])
        self.assertEqual(results[0]["victim_channel"], CHANNEL_IDS[1])
        self.assertAlmostEqual(results[0]["coupling_slope_v_per_v"], 0.1)
        self.assertAlmostEqual(results[0]["coupling_db"], -20.0)

    def test_cross_talk_pipeline_writes_summary_and_plots_without_hardware(self):
        frame = make_cross_talk_frame()
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "capture.csv"
            output_dir = Path(directory) / "evidence"
            frame.to_csv(input_path, index=False)

            summary = run_analysis(input_path, output_dir)

            self.assertEqual(summary["trials_analyzed"], 1)
            self.assertEqual(summary["source_victim_pairs"], 1)
            self.assertTrue(
                (output_dir / "fase5_diafonia_resumen.csv").is_file()
            )
            self.assertTrue(
                (output_dir / "synthetic-run_ch03_pot1_ensayo1.png").is_file()
            )
            self.assertTrue(
                (output_dir / "synthetic-run_diafonia_acoplamiento.png").is_file()
            )


if __name__ == "__main__":
    unittest.main()
