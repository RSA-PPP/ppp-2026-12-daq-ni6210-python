import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from python.scripts.analizar_validacion_canales_fase5 import analyze_recording
from python.scripts.capturar_validacion_canales_fase5 import (
    CsvBlockWriter,
    csv_fields,
)
from software.daq_core.config_loader import ConfigLoader


def make_channels():
    return [
        SimpleNamespace(
            id="CH01",
            physical_name="ai0",
            terminal_config="DIFFERENTIAL",
        ),
        SimpleNamespace(
            id="CH02",
            physical_name="ai1",
            terminal_config="DIFFERENTIAL",
        ),
        SimpleNamespace(
            id="CH03_POT1",
            physical_name="ai2",
            terminal_config="RSE",
        ),
        SimpleNamespace(
            id="CH04_POT2",
            physical_name="ai10",
            terminal_config="RSE",
        ),
    ]


class TestPhase5RawValidation(unittest.TestCase):
    def test_project_configuration_produces_the_reference_csv_header(self):
        loader = ConfigLoader("software/sensors_config.yaml")
        loader.load_and_validate()
        self.assertEqual(
            csv_fields(loader.channels),
            [
                "Indice_Muestra",
                "Tiempo_Hardware_s",
                "Voltaje_ai0_DIFF_V",
                "Carga_Instantanea_Ton",
                "ai1_DIFF_V",
                "ai2_RSE_V",
                "ai10_RSE_V",
                "ai3_RSE_V",
                "ai11_RSE_V",
                "ai4_RSE_V",
                "ai12_RSE_V",
                "ai5_RSE_V",
                "ai13_RSE_V",
                "ai6_RSE_V",
                "ai14_RSE_V",
                "ai7_RSE_V",
                "ai15_RSE_V",
            ],
        )

    def test_writer_uses_project_raw_csv_columns_and_persists_load_values(self):
        channels = make_channels()
        fields = csv_fields(channels)
        self.assertEqual(
            fields,
            [
                "Indice_Muestra",
                "Tiempo_Hardware_s",
                "Voltaje_ai0_DIFF_V",
                "Carga_Instantanea_Ton",
                "ai1_DIFF_V",
                "ai2_RSE_V",
                "ai10_RSE_V",
            ],
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "capture.csv"
            writer = CsvBlockWriter(
                output,
                fields,
                [("Frecuencia_Muestreo_Fs_Hz", "1000")],
                channels,
                rate=1000.0,
                load_sensitivity_ton_per_v=20.0,
                replace=False,
            )
            values = np.array(
                [
                    [0.1, 0.2],
                    [-0.1, -0.2],
                    [0.0, 3.0],
                    [5.0, 0.0],
                ]
            )
            writer.enqueue(0, values)
            writer.finish(2)

            with output.open("r", newline="", encoding="utf-8") as file:
                reader = csv.reader(
                    line for line in file if line.strip() and not line.startswith("#")
                )
                header = next(reader)
                rows = list(reader)
            self.assertEqual(header, fields)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][3], "2")
            self.assertEqual(rows[1][3], "4")
            self.assertEqual(writer.samples_written, 2)

    def test_analyzer_reports_continuity_stats_and_generates_plots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "recording.csv"
            output_dir = root / "evidence"
            columns = [
                "Indice_Muestra",
                "Tiempo_Hardware_s",
                "Voltaje_ai0_DIFF_V",
                "Carga_Instantanea_Ton",
                "ai1_DIFFERENTIAL_V",
                "ai2_RSE_V",
                "ai10_RSE_V",
            ]
            with input_path.open("w", newline="", encoding="utf-8") as file:
                file.write("# Frecuencia_Muestreo_Fs_Hz,10\n")
                writer = csv.writer(file)
                writer.writerow(columns)
                for index in range(40):
                    writer.writerow(
                        [
                            index,
                            index / 10,
                            0.1,
                            0,
                            -0.1,
                            [0.0, 3.0, 5.0, 3.0][index % 4],
                            1.0,
                        ]
                    )

            result = analyze_recording(
                input_path,
                output_dir,
                window_seconds=2.0,
            )

            self.assertEqual(result["samples"], 40)
            self.assertTrue(result["sampling_continuity_valid"])
            metrics = json.loads(
                (output_dir / "fase5_validacion_canales_metricas.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(metrics["sample_index_first"], 0)
            self.assertEqual(metrics["sample_index_last"], 39)
            self.assertEqual(metrics["missing_sample_indices"], 0)
            summary = pd.read_csv(
                output_dir / "fase5_validacion_canales_resumen.csv"
            )
            ai2 = summary.loc[summary["channel"] == "ai2"].iloc[0]
            self.assertGreater(ai2["near_three_v_percent"], 0)
            self.assertTrue(
                (output_dir / "fase5_canales_tiempo_completo.png").is_file()
            )
            self.assertTrue(
                (output_dir / "fase5_potenciometros_distribucion.png").is_file()
            )
            self.assertTrue(
                (output_dir / "fase5_potenciometros_timeline.png").is_file()
            )

    def test_analyzer_detects_missing_sample_indices(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "recording.csv"
            output_dir = root / "evidence"
            input_path.write_text(
                "# Frecuencia_Muestreo_Fs_Hz,10\n"
                "Indice_Muestra,Tiempo_Hardware_s,Voltaje_ai0_DIFF_V,ai2_RSE_V\n"
                "0,0,0.1,0\n"
                "2,0.2,0.1,3\n",
                encoding="utf-8",
            )
            result = analyze_recording(input_path, output_dir)
            self.assertFalse(result["sampling_continuity_valid"])
            metrics = json.loads(
                (output_dir / "fase5_validacion_canales_metricas.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(metrics["missing_sample_indices"], 1)

    def test_analyzer_detects_elapsed_time_gap_even_when_indices_are_consecutive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "recording.csv"
            output_dir = root / "evidence"
            input_path.write_text(
                "# Frecuencia_Muestreo_Fs_Hz,10\n"
                "Indice_Muestra,Tiempo_Hardware_s,Voltaje_ai0_DIFF_V,ai2_RSE_V\n"
                "0,0,0.1,0\n"
                "1,0.2,0.1,3\n",
                encoding="utf-8",
            )
            result = analyze_recording(input_path, output_dir)
            self.assertFalse(result["sampling_continuity_valid"])
            metrics = json.loads(
                (output_dir / "fase5_validacion_canales_metricas.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(metrics["missing_sample_indices"], 0)
            self.assertEqual(metrics["irregular_time_steps"], 1)


if __name__ == "__main__":
    unittest.main()
