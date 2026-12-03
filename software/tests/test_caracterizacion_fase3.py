import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from python.scripts.analizar_caracterizacion_fase3 import (
    calculate_experiment4_metrics,
    summarize_time_gaps,
)
from software.daq_core.raw_csv_io import RAW_COLUMNS, read_raw_csv, write_raw_csv


class TestRawCsvIo(unittest.TestCase):
    def _write_preamble_csv(self, path: Path, comment_count: int) -> None:
        with path.open("w", newline="", encoding="utf-8") as file:
            file.write("# SECUENCIA DE MUESTREO REAL EN BRUTO\n")
            for index in range(comment_count - 1):
                file.write(f"# Metadata_{index},valor_{index}\n")
            file.write("\n")
            writer = csv.writer(file)
            writer.writerow(RAW_COLUMNS)
            writer.writerow((0, 0.0, 0.1, 0.2, 0.3, 0.4))

    def test_reads_dynamic_eight_and_ten_comment_preambles(self):
        with tempfile.TemporaryDirectory() as directory:
            for comment_count in (8, 10):
                path = Path(directory) / f"comments_{comment_count}.csv"
                self._write_preamble_csv(path, comment_count)
                dataset = read_raw_csv(path)
                self.assertEqual(len(dataset.samples), 1)
                self.assertEqual(dataset.samples.columns.tolist(), list(RAW_COLUMNS))
                self.assertEqual(dataset.metadata["Metadata_0"], "valor_0")

    def test_writer_emits_canonical_preamble_and_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.csv"
            row = {
                "Indice_Muestra": 0,
                "Tiempo_Hardware_s": 0.0,
                "Voltaje_ai0_DIFF_V": 1.0,
                "Carga_Instantanea_Ton": 2.0,
                "ai1_DIFF_V": 3.0,
                "ai2_RSE_V": 4.0,
            }
            write_raw_csv(
                path,
                [row],
                recording_label="test",
                start_timestamp="2026-12-03T00:00:00",
                sampling_rate_hz=1000.0,
                excitation_voltage_v=8.0,
            )
            text = path.read_text(encoding="utf-8")
            self.assertIn(
                "# Modo_Adquisicion,CONTINUOUS_HARDWARE_TIMED "
                "(Sin huecos entre bloques)",
                text,
            )
            self.assertIn(",".join(RAW_COLUMNS), text)
            dataset = read_raw_csv(path)
            self.assertEqual(dataset.metadata["Frecuencia_Muestreo_Fs_Hz"], "1000")
            self.assertAlmostEqual(
                dataset.samples.loc[0, "Voltaje_ai0_DIFF_V"],
                1.0,
            )


class TestCharacterizationMetrics(unittest.TestCase):
    def test_experiment4_recovers_gain_linearity_offset_and_noise(self):
        input_v = np.array([0.0005, 0.0006, 0.0008, 0.0010])
        gain = 266.0
        offset = -0.035
        output_mean = gain * input_v + offset
        output_std = np.array([0.001, 0.002, 0.003, 0.004])
        rows, metrics = calculate_experiment4_metrics(
            input_v,
            output_mean,
            output_std,
            theoretical_gain=251.0,
        )

        self.assertAlmostEqual(metrics["G_real"], gain)
        self.assertAlmostEqual(metrics["V_offset_V"], offset)
        self.assertAlmostEqual(metrics["R2"], 1.0)
        self.assertAlmostEqual(metrics["NoLinealidad_FS_pct"], 0.0)
        self.assertAlmostEqual(rows[0]["Ruido_RMS_uV"], 1000.0)

    def test_detects_70ms_hardware_time_gap(self):
        stats = summarize_time_gaps(
            np.array([0.0, 0.001, 0.002, 0.072, 0.073]),
            nominal_dt_s=0.001,
        )
        self.assertEqual(stats["gaps_over_50ms"], 1)
        self.assertEqual(stats["gaps_over_1_5x_nominal"], 1)
        self.assertAlmostEqual(stats["max_dt_s"], 0.07)


if __name__ == "__main__":
    unittest.main()
