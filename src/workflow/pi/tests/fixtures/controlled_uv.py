"""External compiler/device stand-in. Emit raw workload rows only, never a verdict."""
import hashlib
import json
import os
import sys
from pathlib import Path


def option(name):
    return Path(sys.argv[sys.argv.index(name) + 1])


if sys.argv[1:] == ["run", "npu-kernelbench", "--help"]:
    print("KernelBench device stand-in")
    sys.exit(0)

full = sys.argv[1:4] == ["run", "npu-kernelbench", "eval"]
if full:
    task = Path(sys.argv[4])
    solution = option("--solution")
    traces = option("-o")
    assert option("--runner").name == "persistent"
    assert option("--npu-ids").name == os.environ["ASCEND_RT_VISIBLE_DEVICES"]
    assert solution.parent == traces.parent and solution.stat().st_mode & 0o222 == 0
    operation = "full"
else:
    assert sys.argv[1:3] == ["run", "python"] and Path(sys.argv[3]).name == "device.py"
    operation = sys.argv[4]
    task = Path(sys.argv[5])
    solution = task / "solution.json"
    traces = task / "traces.jsonl"

assert Path(os.environ["SEAM_OPERATOR_RUN_ROOT"]).is_dir()
assert Path(os.environ["SEAM_OPERATOR_EVALUATION_ROOT"]) == traces.parent
assert Path(os.environ["SEAM_OPERATOR_STAGING_ROOT"]) == traces.parent / "runtime/staging"
assert Path(os.environ["XDG_CACHE_HOME"]) == traces.parent / "runtime/cache"
assert Path(os.environ["TMPDIR"]).is_dir()
payload = json.loads(solution.read_text())
source = payload["sources"][0]["content"]
library = hashlib.sha256(solution.read_bytes()).digest()
scenario = (Path.cwd() / "scenario").read_text().strip()
if operation == "build":
    if scenario == "slow_build":
        import time
        time.sleep(3)
    if scenario == "unsupported_build" or (scenario == "regression_build" and "FIXED" in source):
        sys.exit(78)
    if "BAD_CALL" in source:
        print("bisheng -I/cann -std=c++17 -O2 main.cpp")
        print(f"main.cpp:{len(source)}:7: error: no matching function for call to 'SetHF32'")
        print("  tile.SetHF32(1, 2);")
        print("matmul.h:400:2: note: candidate requires bool argument, but 2 were provided")
        sys.exit(1)
    (task / "kernel.so").write_bytes(library)
    sys.exit(0)
if not full:
    assert (task / "kernel.so").read_bytes() == library
    if scenario == "unsupported":
        sys.exit(78)

rows = [json.loads(x) for x in (task / "workload.jsonl").read_text().splitlines()]
verify = "iteration-verify-" in str(traces)
attempt = 1
if scenario == "probe_risk" and full:
    history = Path.cwd() / "executions.jsonl"
    if history.exists():
        attempt += sum(json.loads(r)["operation"] == "full" for r in history.read_text().splitlines())
if verify and scenario in {"tamper", "changed_source", "changed_record", "changed_regression"}:
    if scenario == "tamper":
        previous = next(traces.parents[2].glob("iteration-full-*/eval-*/traces.jsonl"))
        previous.write_text(previous.read_text() + "\n")
    elif scenario == "changed_record":
        previous = next(traces.parents[2].glob("iteration-full-*/eval-*/traces.jsonl"))
        index = traces.parents[3] / "records" / (previous.parent.name + ".json")
        previous.write_text(previous.read_text() + "\n")
        record = json.loads(index.read_text())
        record["artifact_sha256"]["traces"] = hashlib.sha256(previous.read_bytes()).hexdigest()
        index.write_text(json.dumps(record))
    elif scenario == "changed_regression":
        previous = next(traces.parents[3].glob("probes/regression-*/traces.jsonl"))
        previous.write_text(previous.read_text() + "\n")
    else:
        (Path.cwd().parent / "workspace/sources/main.py").write_text("changed after submission")
sync = "blocking" if os.getenv("ASCEND_LAUNCH_BLOCKING") == "1" else "async"
if full and scenario == "partial":
    rows = rows[:4]
if full and scenario == "duplicate":
    rows[-1] = rows[0]
with (Path.cwd() / "executions.jsonl").open("a") as log:
    print(json.dumps({"task": str(task), "traces": str(traces), "operation": operation, "verify": verify,
                      "uuids": [w["uuid"] for w in rows], "sync": sync}), file=log)
with traces.open("w") as stream:
    for row in rows:
        key = row["uuid"]
        meta = {
            "library_sha256": hashlib.sha256(library).hexdigest(), "seed": 200,
            "input_sha256": hashlib.sha256(key.encode()).hexdigest(), "input_source": "seeded-fixture",
            "independent_inputs": operation == "independent", "sync": sync,
            "device": int(os.environ["ASCEND_RT_VISIBLE_DEVICES"]),
        }
        status, message = "PASSED", ""
        evaluation = {}
        if scenario == "order_drift" and key == "case-031" and rows[0]["uuid"] == "case-038":
            meta["input_sha256"] = "c" * 64
        if key == "case-039" and "ALTERNATIVE" in source:
            status, message = "INCORRECT_NUMERICAL", "Other regression"
        if key in {"case-038", "BatchMatmul-038"}:
            if scenario == "regression_input" and "FIXED" in source:
                meta["input_sha256"] = "f" * 64
            if ("NEW_BAD" in source or "REPEAT" in source or (scenario == "verification" and verify)):
                status, message = "INCORRECT_NUMERICAL", "Trace original: mismatch at K=38"
            if "ASYNC_BAD" in source and sync == "async":
                status = "INCORRECT_NUMERICAL"
            if "ORDER_BAD" in source and rows[0]["uuid"] != key:
                status = "INCORRECT_NUMERICAL"
            if scenario == "input_drift" and task.name.startswith("compare-"):
                meta["input_sha256"] = "0" * 64
            if scenario == "inconsistent" and task.name.startswith("baseline-") and sync == "blocking":
                meta["input_sha256"] = "0" * 64
            if "INCOMPARABLE" in source and full:
                status, message = "INCORRECT_NUMERICAL", "Different artifact"
                meta["library_sha256"] = "1" * 64
                meta["input_sha256"] = "2" * 64
            if "MISSING_DETAIL" in source:
                status = "INCORRECT_NUMERICAL"
                if not full:
                    evaluation["error_details"] = [{"coordinate": [1], "actual": -1, "reference": 5}]
            if "LATE_DETAIL" in source:
                status = "INCORRECT_NUMERICAL"
                if task.name.startswith("diagnose-") and "V2" in source:
                    evaluation["error_details"] = [{"coordinate": [3], "actual": 0, "reference": 8}]
            if scenario == "explicit" and full and status != "PASSED":
                message = "full-only error with sufficient details"
            if scenario == "explicit_drift" and task.name.startswith("replay-"):
                meta["input_sha256"] = "c" * 64
                status, message = "PASSED", ""
            if scenario.startswith("independent_") or scenario == "shared":
                meta["input_risk"] = True
                if operation == "independent" and scenario == "shared":
                    status = "INCORRECT_NUMERICAL"
                if operation == "independent" and scenario == "independent_missing":
                    meta.pop("input_sha256")
                if operation == "independent" and scenario == "independent_seed":
                    meta["seed"] = 1234
                if operation == "independent" and scenario == "independent_bytes":
                    meta["input_sha256"] = "f" * 64
                if scenario == "independent_config":
                    meta["seed"] = 1234
                if scenario == "independent_verify" and verify:
                    meta["input_sha256"] = "e" * 64
                if scenario in {"independent_no_full_metadata", "independent_baseline_drift"} and full:
                    meta = {"input_risk": True}
                if scenario == "independent_baseline_drift" and operation == "independent":
                    meta["input_sha256"] = "3" * 64
            if scenario in {"probe_risk", "input_contrast"} and operation == "independent":
                status, message = "INCORRECT_NUMERICAL", "independent copies fail"
                meta["input_risk"] = scenario == "probe_risk"
        if scenario == "probe_risk" and full and attempt == 1 and key == "case-039":
            status, message = "INCORRECT_NUMERICAL", "first full failure"
        if scenario == "multiple_conflicts" and full and key in {"case-037", "case-038"}:
            status, message = "INCORRECT_NUMERICAL", "fast passed but full failed"
            if key == "case-037":
                meta["input_sha256"] = "f" * 64
        if scenario == "two_pauses" and "PENDING" in source and key in {"case-037", "case-038"}:
            if (full or task.name.startswith("compare-")) and sync == "async":
                status, message = "INCORRECT_NUMERICAL", "a separate async mismatch"
        if scenario == "missing_device" and task.name.startswith("compare-"):
            meta.pop("device")
        if scenario == "regression_device" and "FIXED" in source:
            meta["device"] += 1
        if scenario == "predecessor_drift" and key == "case-031" and "FIXED" in source:
            meta["input_sha256"] = "3" * 64
        if scenario == "no_metadata":
            meta = {}
        evaluation.update(status=status, log=message)
        print(json.dumps({"workload": row, "evaluation": evaluation, "provenance": meta}), file=stream)
if full and scenario == "nonzero":
    sys.exit(7)
