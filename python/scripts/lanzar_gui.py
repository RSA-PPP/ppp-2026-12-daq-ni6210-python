"""Abre la interfaz gráfica del proyecto (equivale a ``python -m software.gui``)."""

import sys
from pathlib import Path

RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

from software.gui.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
