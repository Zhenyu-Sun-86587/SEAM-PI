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
    assert solution.parent == traces.parent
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
        time.sleep(8)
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
if full:
    history = Path.cwd() / "executions.jsonl"
    if history.exists():
        attempt += sum(json.loads(r)["operation"] == "full" for r in history.read_text().splitlines())
sync = "blocking" if os.getenv("ASCEND_LAUNCH_BLOCKING") == "1" else "async"
if full and (scenario == "partial" or (scenario == "transient_partial" and attempt == 1)):
    rows = rows[:4]
if full and scenario == "duplicate":
    rows[-1] = rows[0]
with (Path.cwd() / "executions.jsonl").open("a") as log:
    print(json.dumps({"task": str(task), "traces": str(traces), "operation": operation, "verify": verify,
                      "uuids": [w["uuid"] for w in rows], "sync": sync}), file=log)
if not full and (scenario == "fast_host_timeout" or (scenario == "fast_and_full_timeout" and "STALL" in source)):
    import time
    if scenario == "fast_and_full_timeout":
        (task / "progress.json").write_text(json.dumps({"uuid": rows[0]["uuid"], "phase": "evaluation"}))
    time.sleep(8)
if full and scenario in ("repeated_host_timeout", "fast_and_full_timeout") and "STALL" in source:
    import time
    time.sleep(8)
if full and attempt == 1:
    if scenario == "transient_crash":
        sys.exit(17)
    if scenario == "environment_failure":
        print("Invalid device id", file=sys.stderr)
        sys.exit(1)
    if scenario == "transient_host_timeout":
        import time
        time.sleep(8)
library_id = f"lib-{hashlib.sha256(library).hexdigest()[:16]}"
if not full and (task / "build_id.txt").is_file():
    library_id = (task / "build_id.txt").read_text().strip()
elif full:
    prefix = "iteration-verify-" if verify else "iteration-full-"
    stage_dir = traces.parents[1].name
    if stage_dir.startswith(prefix):
        version_id = stage_dir[len(prefix):]
        marker = traces.parents[3] / "builds" / version_id / "build_id.txt"
        if marker.is_file():
            library_id = marker.read_text().strip()
        else:
            library_id = version_id
with traces.open("w") as stream:
    for row in rows:
        key = row["uuid"]
        meta = {
            "library_id": library_id, "seed": 200,
            "input_fingerprint": f"fp-{key}", "input_source": "seeded-fixture",
            "independent_inputs": operation == "independent", "sync": sync,
            "device": int(os.environ["ASCEND_RT_VISIBLE_DEVICES"]),
        }
        status, message = "PASSED", ""
        evaluation = {}
        if scenario == "order_drift" and key == "case-031" and rows[0]["uuid"] == "case-038":
            meta["input_fingerprint"] = "c" * 16
        if key == "case-039" and "ALTERNATIVE" in source:
            status, message = "INCORRECT_NUMERICAL", "Other regression"
        if key in {"case-038", "BatchMatmul-038"}:
            if scenario == "regression_input" and "FIXED" in source:
                meta["input_fingerprint"] = "f" * 16
            if "NEW_BAD" in source or "REPEAT" in source:
                status, message = "INCORRECT_NUMERICAL", "Trace original: mismatch at K=38"
            if scenario in {"verification", "bare_verify"} and "UNSTABLE" in source:
                if verify or (task.name.startswith("compare-") and sync == "async"):
                    status, message = "INCORRECT_NUMERICAL", "clean rebuild failed at K=38"
            if scenario == "retry_conflict" and full and attempt == 3:
                status, message = "INCORRECT_NUMERICAL", "new counterexample after a process crash"
            if "ASYNC_BAD" in source and sync == "async":
                status = "INCORRECT_NUMERICAL"
            if scenario.startswith("bare_") and "PENDING" in source:
                # Ordinary Eval emits no provenance. The fresh diagnostic pair
                # may disagree in either direction, including a blocking failure.
                reverse = scenario == "bare_reverse"
                if full or (task.name.startswith(("baseline-", "compare-"))
                            and (sync == "blocking") == reverse):
                    status = "INCORRECT_NUMERICAL"
                if scenario == "bare_two_failures" and task.name.startswith("diagnose-"):
                    status, message = "RUNTIME_ERROR", "different candidate error"
            if scenario.startswith("copy_"):
                if operation == "independent":
                    meta["input_source"] = "seeded-fixture:copy"
                if task.name.startswith("compare-") and "ASYNC_BAD" in source:
                    status = "INCORRECT_NUMERICAL" if operation == "independent" else "PASSED"
                    if scenario == "copy_drift":
                        meta["input_fingerprint"] = "d" * 16
                    if scenario == "copy_phase" and operation == "independent":
                        evaluation["stage"] = "candidate"
                if "PARTIAL_REPAIR" in source and operation == "independent" and sync == "async":
                    status = "INCORRECT_NUMERICAL"
            if "ORDER_BAD" in source and rows[0]["uuid"] != key:
                status = "INCORRECT_NUMERICAL"
            if scenario == "input_drift" and task.name.startswith("compare-"):
                meta["input_fingerprint"] = "0" * 16
            if scenario == "inconsistent" and task.name.startswith("baseline-") and sync == "blocking":
                meta["input_fingerprint"] = "0" * 16
            if "INCOMPARABLE" in source and full:
                status, message = "INCORRECT_NUMERICAL", "Different artifact"
                meta["library_id"] = "other-lib"
                meta["input_fingerprint"] = "2" * 16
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
                meta["input_fingerprint"] = "c" * 16
                status, message = "PASSED", ""
            if scenario.startswith("independent_") or scenario == "shared":
                meta["input_risk"] = True
                if operation == "independent" and scenario == "shared":
                    status = "INCORRECT_NUMERICAL"
                if operation == "independent" and scenario == "independent_missing":
                    meta.pop("input_fingerprint")
                if operation == "independent" and scenario == "independent_seed":
                    meta["seed"] = 1234
                if operation == "independent" and scenario == "independent_bytes":
                    meta["input_fingerprint"] = "f" * 16
                if scenario == "independent_config":
                    meta["seed"] = 1234
                if scenario == "independent_verify" and verify:
                    meta["input_fingerprint"] = "e" * 16
                if scenario in {"independent_no_full_metadata", "independent_baseline_drift"} and full:
                    meta = {"input_risk": True}
                if scenario == "independent_baseline_drift" and operation == "independent":
                    meta["input_fingerprint"] = "3" * 16
            if scenario in {"probe_risk", "input_contrast"} and operation == "independent":
                status, message = "INCORRECT_NUMERICAL", "independent copies fail"
                meta["input_risk"] = scenario == "probe_risk"
        if scenario == "probe_risk" and full and attempt == 1 and key == "case-039":
            status, message = "INCORRECT_NUMERICAL", "first full failure"
        if scenario == "multiple_conflicts" and full and key in {"case-037", "case-038"}:
            status, message = "INCORRECT_NUMERICAL", "fast passed but full failed"
            if key == "case-037":
                meta["input_fingerprint"] = "f" * 16
        if scenario == "two_pauses" and "PENDING" in source and key in {"case-037", "case-038"}:
            if (full or task.name.startswith("compare-")) and sync == "async":
                status, message = "INCORRECT_NUMERICAL", "a separate async mismatch"
        if scenario == "missing_device" and task.name.startswith("compare-"):
            meta.pop("device")
        if scenario == "regression_device" and "FIXED" in source:
            meta["device"] += 1
        if scenario == "predecessor_drift" and key == "case-031" and "FIXED" in source:
            meta["input_fingerprint"] = "3" * 16
        if scenario == "no_metadata":
            meta = {}
        if scenario == "independent_legacy_hash" and full:
            meta["input_sha256"] = hashlib.sha256(key.encode()).hexdigest()
            del meta["input_fingerprint"]
        if "STREAM_FAULT" in source and not full:
            if key == rows[0]["uuid"]:
                status, message = "RUNTIME_ERROR", "507035"
                evaluation["stage"] = "candidate"
                if scenario == "stream_drift" and task.name.startswith("diagnose-"):
                    meta["input_fingerprint"] = "different"
            else:
                status, message = "RUNTIME_ERROR", "unusable stream"
                evaluation["stage"] = "reference"
        evaluation.update(status=status, log=message)
        trace = {"workload": row, "evaluation": evaluation}
        if full and scenario.startswith(("bare_", "copy_")):
            trace.update(definition=payload["definition"], solution=payload["name"])
        else:
            trace["provenance"] = meta
        print(json.dumps(trace), file=stream)
if full and scenario == "nonzero":
    sys.exit(7)
if verify and scenario in {"transient_verify", "retry_conflict"} and attempt == 2:
    sys.exit(124)
