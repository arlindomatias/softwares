#!/usr/bin/env python3
"""Start the paludarium: `python run.py` (see --help for headless runs and screenshots)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from aquarium.core.app import main  # noqa: E402

main()
