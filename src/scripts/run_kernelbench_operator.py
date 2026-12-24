#!/usr/bin/env python3
"""Run one KernelBench operator evaluation and preserve its JSONL traces."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.kernel_eval import evaluate  # noqa: E402
from eval.npu_pool import install_sigterm_exit  # noqa: E402


def main() -> int:
    install_sigterm_exit()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("solution", type=Path)
    parser.add_argument("kernelbench_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--timeout", type=int, default=0, help="per-workload timeout in seconds")
    args = parser.parse_args()

    output = args.output.expanduser().resolve()
    # Keep evaluator artifacts separate from other traces in the output directory.
    result = evaluate(
        task=args.task_dir,
        solution=args.solution,
        kernelbench_root=args.kernelbench_root,
        output_dir=output.with_name(output.name + ".eval"),
        device=(os.environ.get("ASCEND_RT_VISIBLE_DEVICES") or "0").split(",")[0],
        workload_timeout=args.timeout,
    )
    artifacts = result["artifacts"]
    traces = Path(artifacts["traces"])
    if traces.is_file():
        shutil.copyfile(traces, output)
    for name, stream in (("stdout", sys.stdout), ("stderr", sys.stderr)):
        log = Path(artifacts[name])
        if log.is_file():
            with log.open(encoding="utf-8", errors="replace") as source:
                shutil.copyfileobj(source, stream)
    if result["exit_code"] is None:
        print(result["summary"], file=sys.stderr)
        return 2 if result["status"] == "blocked" else 1
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
