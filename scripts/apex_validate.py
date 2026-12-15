#!/usr/bin/env python3
"""Executable wrapper for the APEX Independent Scientific Validation CLI."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from apex.validation.cli import main

if __name__ == "__main__":
    sys.exit(main())
