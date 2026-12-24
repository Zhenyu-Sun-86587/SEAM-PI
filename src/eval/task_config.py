"""Initialize KernelBench settings once per operator workspace."""
from __future__ import annotations

import json
import os
import sys
from contextlib import suppress
from pathlib import Path


def ensure_task_config(task: Path) -> None:
    path = task / "config.json"
    if path.is_file():
        return
    config = {
        "benchmark_reference": json.loads(os.getenv("SEAM_BENCHMARK_REFERENCE") or "true"),
        "warmup_runs": int(os.getenv("SEAM_WARMUP_RUNS") or 0),
        "iterations": int(os.getenv("SEAM_EVAL_ITERATIONS") or 1),
        "seed": int(os.getenv("SEAM_EVAL_SEED") or 200),
    }
    # A concurrent smoke or full evaluation may already have created the file.
    with suppress(FileExistsError), path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(config, indent=2) + "\n")


if __name__ == "__main__":
    ensure_task_config(Path(sys.argv[1]))
