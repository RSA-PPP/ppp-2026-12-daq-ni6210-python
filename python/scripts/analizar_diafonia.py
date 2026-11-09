"""Analyze potentiometer cross-talk from a CSV capture."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calcula diafonia entre un canal excitado y canales victima."
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--source-column", required=True)
    parser.add_argument("--victim-columns", nargs="+", required=True)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def cross_talk_db(source: pd.Series, victim: pd.Series) -> float:
    source_span = float(source.max() - source.min())
    victim_span = float(victim.max() - victim.min())
    if source_span <= 0 or victim_span <= 0:
        raise ValueError("Las señales deben tener variacion medible.")
    return 20.0 * math.log10(victim_span / source_span)


def phase_cross_talk_db(
    frame: pd.DataFrame, source_column: str, victim_column: str
) -> tuple[float, float, float]:
    if "phase" not in frame.columns:
        raise ValueError("El CSV no contiene la columna phase.")
    low = frame[frame["phase"] == "low"]
    high = frame[frame["phase"] == "high"]
    if low.empty or high.empty:
        raise ValueError("Se requieren fases low y high.")
    source_delta = float(high[source_column].mean() - low[source_column].mean())
    victim_delta = float(high[victim_column].mean() - low[victim_column].mean())
    if abs(source_delta) <= 0:
        raise ValueError("El canal fuente no cambio entre fases.")
    value_db = 20.0 * math.log10(abs(victim_delta / source_delta))
    return source_delta, victim_delta, value_db


def main() -> int:
    arguments = parse_arguments()
    try:
        frame = pd.read_csv(arguments.input)
        columns = [arguments.source_column, *arguments.victim_columns]
        missing = [column for column in columns if column not in frame.columns]
        if missing:
            raise ValueError(f"Columnas ausentes: {', '.join(missing)}")
        rows = []
        for victim in arguments.victim_columns:
            if "phase" in frame.columns:
                source_delta, victim_delta, value_db = phase_cross_talk_db(
                    frame, arguments.source_column, victim
                )
                result = {
                    "source_delta_v": source_delta,
                    "victim_delta_v": victim_delta,
                }
            else:
                value_db = cross_talk_db(
                    frame[arguments.source_column].astype(float),
                    frame[victim].astype(float),
                )
                result = {
                    "source_span_v": float(
                        frame[arguments.source_column].max()
                        - frame[arguments.source_column].min()
                    ),
                    "victim_span_v": float(
                        frame[victim].max() - frame[victim].min()
                    ),
                }
            result.update(
                {
                    "source_channel": arguments.source_column,
                    "victim_channel": victim,
                    "cross_talk_db": value_db,
                    "passes_60_db_isolation": value_db <= -60.0,
                }
            )
            rows.append(result)
            print(
                f"{victim}: {value_db:.2f} dB "
                f"({'CONFORME' if value_db <= -60.0 else 'NO CONFORME'})"
            )
        if arguments.output:
            arguments.output.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(rows).to_csv(arguments.output, index=False)
    except (OSError, ValueError, TypeError, ZeroDivisionError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
