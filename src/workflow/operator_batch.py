"""Record one Controlled terminal result for run_operator_levels.sh."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def collect(run: Path, code: int) -> dict:
    """Keep launcher failures separate from the controller's benchmark verdict."""
    base = run / "run-root" / run.name
    row = {
        "task": "/".join(run.parts[-3:-1]), "run_id": run.name, "exit_code": code,
        "log": "/".join(run.parts[-3:]) + "/launcher.log",
        "status": "launcher_error", "reason": "missing_state",
        "generated": 0, "reported_generation": 0, "missing_usage": 0,
        "compiles": 0, "fast": [], "full": [], "verify": [], "timeouts": [],
    }
    if not (base / "state.json").exists():
        return row
    try:
        state = json.loads((base / "state.json").read_text())
        meta = state.get("state", {}).get("controlled", {})
        status = state.get("status")
        root = base / "controlled"
        events = root / "decisions.jsonl"
        if events.is_file():
            for line in events.read_text().splitlines():
                event = json.loads(line)
                if event["event"] == "model_request" and event.get("request"):
                    request = event["request"]
                    # A cancelled stream may be charged its entire reservation
                    # before provider usage arrives. Keep the two totals distinct.
                    row["generated"] += request["spent"]
                    row["reported_generation"] += request["output"]
                    row["missing_usage"] += int(request["usageMissing"])
        row["compiles"] = len(list(root.glob("builds/*/observation.json")))
        # A deadline can expire before observation.json is written. Keep
        # these attempts visible without assigning a score to a partial trace.
        for path in sorted(root.glob("records/timeout-*.json")):
            timeout = json.loads(path.read_text())
            row["timeouts"].append({
                "action": timeout["action"], "record": str(path.relative_to(run)),
                "version_id": timeout["version_id"],
                "candidate_sha256": timeout["candidate_sha256"],
            })
        files = [*root.glob("probes/fast-*/observation.json"),
                 *root.glob("evaluations/iteration-*/eval-*/observation.json")]
        for path in sorted(files, key=lambda p: p.stat().st_mtime_ns):
            obs = json.loads(path.read_text())
            if obs["kind"] in ("fast", "full", "verify"):
                row[obs["kind"]].append({
                    "status": obs["status"], "expected": len(obs["expected"]),
                    "passed": sum(item["status"] == "PASSED" for item in obs["rows"]),
                    "observation": str(path.relative_to(run)),
                })
        published = run / "workspace" / "solution.json"
        if state.get("runId") != run.name or state.get("workflow") != "npu_kernelbench_controlled":
            row["reason"] = "unexpected_state"
        elif status not in ("complete", "blocked", "failed"):
            row["reason"] = "incomplete_run"
        elif status == "complete" and (
            code or meta.get("operator_passed") is not True or not published.is_file()
            or hashlib.sha256(published.read_bytes()).hexdigest() != meta.get("candidate_sha256")
        ):
            row["reason"] = "inconsistent_delivery"
        elif status != "complete" and (published.exists() or not code):
            row["reason"] = "inconsistent_failure"
        elif not meta.get("reason"):
            row["reason"] = "missing_controller_outcome"
        else:
            row.update(status=status, reason=meta["reason"])
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        row.update(status="launcher_error", reason="invalid_records", error=type(error).__name__)
    return row


def main(manifest: Path, run: Path, code: int) -> int:
    row = collect(run, code)
    with manifest.open("a", encoding="utf-8") as stream:
        print(json.dumps(row, ensure_ascii=False), file=stream)

    def scores(stage: str) -> str:
        measured = " → ".join(
            f"{o['passed']}/{o['expected']}" if o["status"] == "completed" else o["status"]
            for o in row[stage]
        )
        count = sum(t["action"] == stage for t in row["timeouts"])
        return "，".join(filter(None, (measured, f"宿主超时 × {count}" if count else ""))) or "未评测"

    print(f"| {row['task']} | {row['status']} | {row['reason']} | "
          f"{row['reported_generation']} / {row['generated']} / {row['missing_usage']} | "
          f"{row['compiles']} | {scores('fast')} | {scores('full')} | {scores('verify')} | "
          f"[{code}]({row['log']}) |")
    return int(row["status"] != "complete")


if __name__ == "__main__":
    try:
        result = main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
    except OSError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    sys.exit(result)
