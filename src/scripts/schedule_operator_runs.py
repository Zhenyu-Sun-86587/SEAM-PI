#!/usr/bin/env python3
"""Compatibility entry point for the autonomous operator scheduler."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from autonomous.schedule_operator_runs import main

    raise SystemExit(main())
