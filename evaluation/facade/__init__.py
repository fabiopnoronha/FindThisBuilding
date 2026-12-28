"""Sealed façade benchmark. Run from the repository root, never the public service."""

import sys
from pathlib import Path

# Reuse the same policy checks and encoder in an isolated evaluation process.
BACKEND = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
