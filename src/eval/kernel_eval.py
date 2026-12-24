#!/usr/bin/env python3
"""Shared KernelBench smoke/full evaluator.

Smoke is diagnostic; only full is authoritative. The CLI prints the feedback
returned by evaluate() and optionally appends it to a JSONL file.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Iterator

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.npu_pool import (  # noqa: E402
    install_sigterm_exit,
    is_auto_device,
    kill_process_group,
    mark_card_cooldown,
    npu_lease,
)
from eval.task_config import ensure_task_config  # noqa: E402

SCHEMA = "kernelbench.feedback.v1"


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def resolve_eval_timeouts(
    mode: str,
    timeout: int = 0,
    workload_timeout: int = 0,
    compile_timeout: int = 0,
) -> tuple[int, int, int]:
    """Resolve (suite_timeout, workload_timeout, compile_timeout) cleanly.

    Decouples per-workload wait timeout (passed to ``npu-kernelbench eval --timeout``)
    from the outer suite timeout so raising ``--timeout`` for large L4 suites (e.g. 7200s)
    does not inflate single-workload hangs to 5400s.
    """
    if timeout and timeout > 0:
        suite_timeout = int(timeout)
    elif mode == "full":
        suite_timeout = _env_int("SEAM_FULL_TIMEOUT", 2400)
    else:
        suite_timeout = _env_int("SEAM_SMOKE_TIMEOUT", 900)

    if workload_timeout and workload_timeout > 0:
        per_workload = int(workload_timeout)
    elif mode == "full":
        per_workload = _env_int("SEAM_WORKLOAD_TIMEOUT", 900)
    else:
        per_workload = _env_int("SEAM_SMOKE_WORKLOAD_TIMEOUT", 300)
    per_workload = max(10, min(per_workload, suite_timeout))

    if compile_timeout and compile_timeout > 0:
        compile_t = int(compile_timeout)
    else:
        compile_t = _env_int("SEAM_COMPILE_TIMEOUT", 600)
    compile_t = max(30, compile_t)
    return suite_timeout, per_workload, compile_t


@contextlib.contextmanager
def workspace_full_lock(
    task: Path,
    enabled: bool = True,
    wait_timeout: float | None = None,
    owner: str = "",
) -> Iterator[float]:
    """Serialize authoritative ``full`` evaluations per workspace via flock.

    Must be acquired BEFORE ``npu_lease`` so a waiting ``full`` does not hold an NPU
    card idle while another ``full`` on the same workspace is running.
    Yields the number of seconds spent waiting for the lock.
    """
    if not enabled:
        yield 0.0
        return

    lock_path = task / ".kernel_eval_full.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    timeout_s = (
        float(wait_timeout)
        if wait_timeout is not None
        else float(_env_int("SEAM_FULL_LOCK_WAIT_TIMEOUT", 3600))
    )
    started = time.time()
    deadline = started + max(0.1, timeout_s)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o666)
    acquired = False
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                if time.time() >= deadline:
                    holder = ""
                    try:
                        holder = lock_path.read_text(encoding="utf-8", errors="replace").strip()[:240]
                    except OSError:
                        pass
                    raise TimeoutError(
                        f"Timed out after {timeout_s:.0f}s waiting for workspace full lock {lock_path}"
                        + (f" (held by: {holder})" if holder else "")
                    )
                time.sleep(0.5)

        wait_s = round(time.time() - started, 2)
        try:
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            meta = json.dumps({
                "pid": os.getpid(),
                "owner": owner,
                "acquired_at": time.strftime("%F %T"),
                "wait_s": wait_s,
            })
            os.write(fd, (meta + "\n").encode("utf-8"))
        except OSError:
            pass
        yield wait_s
    finally:
        if acquired:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass


def sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_expected(task_dir: Path) -> int:
    path = task_dir / "workload.jsonl"
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def iter_jsonl(path: Path) -> Iterator[dict]:
    """A stopped runner may leave no trace or an unfinished last record."""
    if not path.is_file():
        return
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                yield item


def trace_status(trace: dict) -> str:
    return str((trace.get("evaluation") or {}).get("status") or "UNKNOWN")


def summarize_traces(traces: Path) -> tuple[Counter, list[dict], dict, dict[str, dict]]:
    statuses: Counter = Counter()
    failures: list[dict] = []
    tested: dict[str, dict] = {}
    max_abs = 0.0
    max_rel = 0.0
    for item in iter_jsonl(traces):
        workload = item.get("workload") or {}
        uuid = str(workload.get("uuid") or item.get("uuid") or "unknown")
        tested[uuid] = workload
        evaluation = item.get("evaluation") or {}
        status = trace_status(item)
        statuses[status] += 1
        correctness = evaluation.get("correctness") or {}
        try:
            max_abs = max(max_abs, float(correctness.get("max_absolute_error") or 0))
            max_rel = max(max_rel, float(correctness.get("max_relative_error") or 0))
        except (TypeError, ValueError):
            pass
        if status != "PASSED":
            failures.append({
                "workload": uuid,
                "phase": (
                    "runtime" if status in {"RUNTIME_ERROR", "TIMEOUT", "LAUNCH_ERROR"}
                    else "correctness" if status == "INCORRECT_NUMERICAL"
                    else "compile" if status == "COMPILE_ERROR"
                    else "unknown"
                ),
                "status": status,
                "message": str(evaluation.get("error") or evaluation.get("message") or "")[:1000],
                "max_absolute_error": correctness.get("max_absolute_error"),
                "max_relative_error": correctness.get("max_relative_error"),
                "has_nan": correctness.get("has_nan"),
                "has_inf": correctness.get("has_inf"),
                "shape": (workload.get("inputs") or {}),
                "details_path": str(traces),
            })
    return statuses, failures, {
        "max_abs": max_abs if max_abs else None,
        "max_rel": max_rel if max_rel else None,
    }, tested


def score_traces(passed: int, total: int, expected: int, mode: str) -> dict:
    """Score executed workloads; a partial trace can never pass the suite."""
    complete = expected > 0 and total == expected
    all_passed = complete and passed == total
    return {
        "workload_pass_rate": round(passed / total, 4) if total else 0.0,
        "trace_complete": complete,
        "smoke_passed": mode == "smoke" and all_passed,
        "operator_passed": mode == "full" and all_passed,
    }


def trace_metrics(
    traces: Path, task: Path | None, *, mode: str, limit: int = 2,
) -> tuple[dict, list[dict]]:
    """Apply the same workload count and scoring to live and saved traces."""
    statuses, failures, errors, tested = summarize_traces(traces)
    workloads = list(iter_jsonl(task / "workload.jsonl")) if task else []
    full_expected = len(workloads) or (load_expected(task) if task else 0)
    expected = min(limit, full_expected) if mode == "smoke" and limit > 0 else full_expected
    total = sum(statuses.values())
    passed = statuses["PASSED"]
    return {
        "expected_workloads": expected,
        "full_expected_workloads": full_expected,
        "total_workloads": total,
        "passed_workloads": passed,
        **score_traces(passed, total, expected, mode),
        "statuses": dict(statuses),
        "tested_uuids": list(tested),
        "failure_count": len(failures),
        "failure_uuids": [item["workload"] for item in failures],
        **errors,
        "coverage": coverage_report(workloads[:expected], tested),
    }, failures


def coverage_report(expected: list[dict], tested: dict[str, dict]) -> dict:
    dtypes: set[str] = set()
    ranks: set[int] = set()
    has_tail = False
    has_empty = False
    has_non_last = False
    max_numel = 0
    size_bytes = {
        "float64": 8, "float32": 4, "float16": 2, "bfloat16": 2,
        "int64": 8, "int32": 4, "int16": 2, "int8": 1, "uint8": 1, "bool": 1,
    }
    for workload in tested.values():
        inputs = workload.get("inputs") or {}
        if not isinstance(inputs, dict):
            continue
        for spec in inputs.values():
            if not isinstance(spec, dict):
                continue
            dtype = str(spec.get("dtype") or "")
            shape = spec.get("shape")
            if dtype:
                dtypes.add(dtype)
            if not isinstance(shape, list):
                continue
            ranks.add(len(shape))
            try:
                numel = 1
                for dim in shape:
                    numel *= int(dim)
                max_numel = max(max_numel, numel)
            except (TypeError, ValueError):
                pass
            if any(int(dim) == 0 for dim in shape if isinstance(dim, int)):
                has_empty = True
            if len(shape) >= 2 and any(int(dim) > 1 for dim in shape[:-1] if isinstance(dim, int)):
                has_non_last = True
            if shape:
                try:
                    last = int(shape[-1])
                    width = size_bytes.get(dtype, 4)
                    if last * width % 32 != 0:
                        has_tail = True
                except (TypeError, ValueError):
                    pass
    expected_uuids = [str(item.get("uuid") or "") for item in expected]
    tested_uuids = set(tested)
    missing = [uuid for uuid in expected_uuids if uuid and uuid not in tested_uuids]
    return {
        "tested_workloads": len(tested),
        "expected_workloads": len(expected),
        "missing_workloads": missing,
        "dtypes": sorted(dtypes),
        "ranks": sorted(ranks),
        "has_tail": has_tail,
        "has_empty": has_empty,
        "has_non_last_dim": has_non_last,
        "max_numel": max_numel,
    }


def build_report(statuses: dict[str, int], stderr_text: str, traces: Path) -> dict:
    compile_errors = int(statuses.get("COMPILE_ERROR", 0))
    timeout = bool(re.search(r"(?:cmake )?build timed out", stderr_text, re.IGNORECASE))
    warnings = len(re.findall(r"\bwarning:", stderr_text, re.IGNORECASE))
    errors = len(re.findall(r"\berror:", stderr_text, re.IGNORECASE))
    if timeout:
        status = "timeout"
    elif compile_errors or (errors and not traces.is_file()):
        status = "failed"
    elif traces.is_file():
        status = "success"
    else:
        status = "unknown"
    return {
        "status": status,
        "compile_errors": compile_errors,
        "errors": errors,
        "warnings": warnings,
        "timeout": timeout,
    }


def best_score_path(task: Path) -> Path:
    return task / "best" / "score.json"


def load_best(task: Path) -> dict:
    path = best_score_path(task)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def failure_diff(best: dict, statuses: dict[str, int], failures: list[dict], metrics: dict) -> dict:
    if not best:
        return {}
    current_failures = {item.get("workload") for item in failures if item.get("workload")}
    previous_failures = set(best.get("failure_uuids") or [])
    return {
        "best_candidate_id": best.get("candidate_id"),
        "best_kind": best.get("kind"),
        "best_pass_rate": best.get("workload_pass_rate"),
        "pass_rate_delta": round(
            float(metrics.get("workload_pass_rate") or 0) - float(best.get("workload_pass_rate") or 0), 4
        ),
        "passed_delta": int(metrics.get("passed_workloads") or 0) - int(best.get("passed_workloads") or 0),
        "new_failures": sorted(current_failures - previous_failures),
        "fixed": sorted(previous_failures - current_failures),
        "statuses": dict(statuses),
    }


def update_best(task: Path, solution: Path, envelope: dict) -> None:
    if envelope.get("kind") != "full":
        return
    metrics = envelope.get("metrics") or {}
    if not metrics.get("trace_complete"):
        return
    previous = load_best(task)
    rate = float(metrics.get("workload_pass_rate") or 0)
    passed = int(metrics.get("passed_workloads") or 0)
    if not previous and passed <= 0 and not metrics.get("operator_passed"):
        return
    previous_rate = float(previous.get("workload_pass_rate") or 0)
    previous_passed = int(previous.get("passed_workloads") or 0)
    if previous and not (rate > previous_rate or (rate == previous_rate and passed > previous_passed)):
        return
    best_dir = task / "best"
    best_dir.mkdir(parents=True, exist_ok=True)
    if solution.is_file():
        (best_dir / "solution.json").write_bytes(solution.read_bytes())
    failures = [str(item.get("workload")) for item in envelope.get("failures") or [] if item.get("workload")]
    data = {
        "candidate_id": envelope.get("candidate_id"),
        "kind": "full",
        "status": envelope.get("status"),
        "workload_pass_rate": rate,
        "passed_workloads": passed,
        "total_workloads": int(metrics.get("total_workloads") or 0),
        "failure_uuids": failures,
        "max_abs": metrics.get("max_abs"),
        "max_rel": metrics.get("max_rel"),
        "source_solution": str(solution),
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    best_score_path(task).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

FAULT_KERNEL_RE = re.compile(r"(?:fault\s+)?kernel_name\s*=\s*([A-Za-z0-9_.-]+)", re.IGNORECASE)
CANN_BUILTIN_KERNEL_PREFIXES = (
    "aclnn", "dsarandom", "te_", "statelessrandom", "reducemax", "reducemin",
    "reducesum", "reducemean", "clipbyvalue", "nonzero", "cast_", "mul_", "add_", "sub_",
    "div_", "fill_", "fills_", "broadcastto", "transpose", "axpy", "copy_",
    "dropout", "zeroslike", "oneslike", "equal_", "greater_", "less_",
    "abs_", "square_", "sqrt_", "rsqrt_", "exp_", "log_", "maximum_", "minimum_",
)


def _extract_fault_kernel(text: str) -> str:
    match = FAULT_KERNEL_RE.search(text or "")
    return match.group(1) if match else ""


def _is_candidate_kernel_name(name: str) -> bool:
    return bool(name and not name.lower().startswith(CANN_BUILTIN_KERNEL_PREFIXES))


def classify_failure_origins(
    statuses: dict[str, int], failures: list[dict], stderr: str, passed: int
) -> tuple[dict, str, dict]:
    evidence = stderr.lower()
    stderr_fault_kernel = _extract_fault_kernel(stderr)
    stderr_is_candidate_kernel = _is_candidate_kernel_name(stderr_fault_kernel)
    reference_op = any(marker in evidence for marker in (
        "aclnnreplicationpad", "aclnnuniform", "aclnninplaceuniform",
        "dsarandomuniform", "aclnnsub", "call aclnn", "reference run() failed",
    ))
    device_stream = any(marker in evidence for marker in (
        "rtstreamsynchronizewithtimeout", "acl stream", "device fault",
        "aicore exception", "507014", "507015", "507033", "507034", "507035", "suspect remote error",
    ))
    origins: dict[str, int] = {}
    for failure in failures:
        status = str(failure.get("status") or "")
        msg = str(failure.get("message") or "").lower()
        fail_kernel = _extract_fault_kernel(str(failure.get("message") or "")) or stderr_fault_kernel
        is_candidate_kernel = _is_candidate_kernel_name(fail_kernel)
        msg_ref = any(marker in msg for marker in (
            "aclnninplaceuniform", "dsarandomuniform", "aclnnreplicationpad",
            "reference run() failed", "build_baseline", "gen_inputs",
        ))
        if fail_kernel:
            failure["fault_kernel"] = fail_kernel
        if status == "COMPILE_ERROR":
            origin = "build"
        elif status in {"INCORRECT_NUMERICAL", "INCORRECT_SHAPE", "REWARD_HACK"}:
            origin = "candidate"
        elif status in {"RUNTIME_ERROR", "TIMEOUT", "LAUNCH_ERROR"}:
            if is_candidate_kernel or stderr_is_candidate_kernel:
                origin = "candidate"
            elif msg_ref or (reference_op and not device_stream):
                origin = "reference"
            elif device_stream:
                origin = "environment"
            elif passed > 0:
                origin = "candidate_mixed"
            else:
                origin = "candidate"
        else:
            origin = "unknown"
        failure["origin"] = origin
        origins[origin] = origins.get(origin, 0) + 1
    if not failures:
        return origins, "candidate", {
            "valid_evaluation": bool(statuses),
            "reference_failures": 0,
        }
    if origins.get("build"):
        attribution = "build"
    elif origins.get("candidate") or origins.get("candidate_mixed"):
        attribution = "candidate"
    elif origins.get("reference"):
        attribution = "reference"
    elif origins.get("environment"):
        attribution = "environment"
    else:
        attribution = "harness"
    return origins, attribution, {
        "valid_evaluation": bool(statuses),
        "reference_failures": origins.get("reference", 0),
    }


def attribution(stdout: str, stderr: str, traces: Path) -> str:
    # Kept for callers that only have raw logs; the run path uses per-failure
    # origins and does not trust a whole-run string match.
    evidence = (stdout + "\n" + stderr).lower()
    if any(marker in evidence for marker in (
        "fault kernel_name=", "aicore exception", "device fault", "kernel execute failed",
    )):
        return "candidate"
    if any(marker in evidence for marker in (
        "reference run() failed", "build_baseline", "gen_inputs", "aclnninplaceuniform",
    )) and ("error" in evidence or "runtimeerror" in evidence or "failed" in evidence):
        return "reference"
    if any(marker in evidence for marker in (
        "get device count of npu failed", "invalid device id", "dcmi module initialize failed",
        "drvret", "get platform info failed", "device_count", "no npu",
    )):
        return "environment"
    if "no such file" in evidence or "permission denied" in evidence:
        return "environment"
    if not traces.is_file():
        return "harness"
    return "candidate"


def _write_feedback(out: Path, envelope: dict) -> None:
    (out / "feedback.json").write_text(json.dumps(envelope, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def evaluate(
    *,
    task: Path,
    solution: Path,
    kernelbench_root: Path,
    output_dir: Path,
    device: str,
    mode: str = "full",
    timeout: int = 0,
    workload_timeout: int = 0,
    compile_timeout: int = 0,
    limit: int = 2,
    lock_wait_timeout: int = 0,
    env: dict[str, str] | None = None,
) -> dict:
    """Run one evaluation in output_dir and return its kernelbench.feedback.v1.

    The caller owns signal handling. ``env`` augments only the child environment;
    the leased device takes precedence over inherited or supplied visibility.
    """
    if mode not in {"smoke", "full"}:
        raise ValueError(f"Unknown evaluation mode: {mode}")
    suite_timeout, workload_timeout, compile_timeout = resolve_eval_timeouts(
        mode,
        timeout=timeout,
        workload_timeout=workload_timeout,
        compile_timeout=compile_timeout,
    )

    task = task.expanduser().resolve()
    task_exists = task.is_dir()
    solution = solution.expanduser().resolve()
    root = kernelbench_root.expanduser().resolve()
    out = output_dir.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    traces = out / "traces.jsonl"
    stdout_path = out / "stdout.log"
    stderr_path = out / "stderr.log"
    # Reusing a directory must not score a previous run if the launch fails.
    for path in (traces, stdout_path, stderr_path, out / "feedback.json"):
        path.unlink(missing_ok=True)
    work = out / "work"
    profile = out / "profile"
    work.mkdir(exist_ok=True)
    profile.mkdir(exist_ok=True)

    started = time.time()
    envelope: dict = {
        "schema": SCHEMA,
        "kind": mode,
        "candidate_id": sha256(solution)[:16],
        "status": "failure",
        "command": [],
        "exit_code": None,
        "duration_s": 0,
        "summary": "",
        "metrics": {},
        "failures": [],
        "artifacts": {
            "stdout": str(stdout_path),
            "stderr": str(stderr_path),
            "traces": str(traces),
            "work": str(work),
            "profile": str(profile),
            "solution": str(solution),
        },
        "attribution": "harness",
    }

    if not task_exists or not solution.is_file():
        summary = (
            f"task dir missing: {task}" if not task_exists else f"solution missing: {solution}"
        )
        envelope.update({"status": "blocked", "summary": summary})
        _write_feedback(out, envelope)
        return envelope

    ensure_task_config(task)
    envelope["timeouts"] = {
        "suite_timeout": suite_timeout,
        "workload_timeout": workload_timeout,
        "compile_timeout": compile_timeout,
    }

    lease_kind = "full" if mode == "full" else "fast"
    leased_device: int | None = None
    lock_or_launch_error = ""
    if lock_wait_timeout <= 0:
        lock_wait_timeout = max(suite_timeout, _env_int("SEAM_FULL_LOCK_WAIT_TIMEOUT", 3600))
    try:
        with workspace_full_lock(
            task,
            enabled=(mode == "full"),
            wait_timeout=lock_wait_timeout,
            owner=out.name,
        ) as lock_wait_s:
            if lock_wait_s > 0:
                envelope["lock_wait_s"] = lock_wait_s
            owner = f"kernel_eval:{mode}:{task.name}"
            with npu_lease(device, kind=lease_kind, owner=owner) as actual_device:
                leased_device = actual_device
                command = [
                    "uv", "run", "npu-kernelbench", "eval", str(task),
                    "--solution", str(solution),
                    "--runner", "persistent",
                    "--timeout", str(workload_timeout),
                    "--compile-timeout", str(compile_timeout),
                    "-o", str(traces),
                    "--verbose",
                    "--work-dir", str(work),
                    "--profile-dir", str(profile),
                    "--npu-ids", str(actual_device),
                ]
                if mode == "smoke" and limit > 0:
                    command.extend(["--limit", str(limit)])
                envelope["command"] = command
                envelope["device"] = actual_device

                child_env = {**os.environ, **(env or {})}
                child_env["ASCEND_RT_VISIBLE_DEVICES"] = str(actual_device)
                child_env["PYTHONUNBUFFERED"] = "1"
                if not child_env.get("UV_CACHE_DIR"):
                    uv_cache = task / ".uv-cache"
                    uv_cache.mkdir(parents=True, exist_ok=True)
                    child_env["UV_CACHE_DIR"] = str(uv_cache)
                child_env["UV_NO_PROGRESS"] = "1"
                child_env.pop("NO_PROXY", None)
                child_env.pop("no_proxy", None)

                try:
                    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
                        proc = subprocess.Popen(
                            command, cwd=str(root), env=child_env, stdout=stdout, stderr=stderr,
                            start_new_session=True,
                        )
                        try:
                            rc = proc.wait(timeout=suite_timeout + 60)
                            envelope["exit_code"] = rc
                            envelope["status"] = "completed" if rc == 0 else "failure"
                        except subprocess.TimeoutExpired:
                            kill_process_group(proc, grace_s=15.0)
                            envelope["exit_code"] = 124
                            envelope["status"] = "timeout"
                        except BaseException:
                            if proc.poll() is None:
                                kill_process_group(proc, grace_s=5.0)
                            raise

                except Exception as exc:
                    envelope["status"] = "failure"
                    lock_or_launch_error = f"evaluator launch failed: {exc}"
    except TimeoutError as exc:
        envelope["exit_code"] = 124
        envelope["status"] = "timeout"
        lock_or_launch_error = str(exc)

    envelope["duration_s"] = round(time.time() - started, 1)
    stdout_text = stdout_path.read_text(encoding="utf-8", errors="replace") if stdout_path.is_file() else ""
    stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace") if stderr_path.is_file() else ""
    metrics, failures = trace_metrics(traces, task, mode=mode, limit=limit)
    statuses = metrics["statuses"]
    total = metrics["total_workloads"]
    passed = metrics["passed_workloads"]
    previous_best = load_best(task)
    origins, attribution_value, validity = classify_failure_origins(
        statuses, failures, stderr_text, passed
    )
    if not failures and not statuses:
        if lock_or_launch_error:
            low_err = lock_or_launch_error.lower()
            attribution_value = "environment" if ("npu" in low_err or "card" in low_err or "slot" in low_err) else "harness"
        else:
            attribution_value = attribution(stdout_text, stderr_text, traces)
    if leased_device is not None and is_auto_device(device) and attribution_value == "environment":
        mark_card_cooldown(leased_device, seconds=120, reason="kernel_eval_env_fault")
    metrics["failure_origins"] = origins
    metrics["valid_evaluation"] = validity["valid_evaluation"]
    metrics["reference_failures"] = validity["reference_failures"]
    envelope.update({
        "metrics": metrics,
        "failures": failures,
        "build": build_report(statuses, stderr_text, traces),
        "diff_from_best": failure_diff(previous_best, statuses, failures, metrics),
        "attribution": attribution_value,
        "failure_category": {
            "reference": "invalid_reference",
            "environment": "environment",
            "harness": "harness",
            "build": "build",
            "candidate": "candidate",
        }.get(attribution_value, "candidate"),
    })
    complete = metrics["trace_complete"]
    if lock_or_launch_error:
        envelope["summary"] = lock_or_launch_error
    elif mode == "smoke":
        envelope["summary"] = f"smoke {passed}/{total} passed" + (" (complete)" if complete else " (partial)")
    else:
        envelope["summary"] = f"full {passed}/{total} passed" + (" (complete)" if complete else " (incomplete)")
    update_best(task, solution, envelope)
    _write_feedback(out, envelope)
    return envelope


def main() -> int:
    install_sigterm_exit()
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["smoke", "full"])
    parser.add_argument("--task", required=True, help="operator workspace/task dir")
    parser.add_argument("--solution", default="")
    parser.add_argument("--device", default="0")
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=0,
                        help="outer suite timeout in seconds (0 = SEAM_FULL_TIMEOUT/2400 for full, 900 for smoke)")
    parser.add_argument("--workload-timeout", type=int, default=0,
                        help="per-workload timeout passed to npu-kernelbench eval (0 = SEAM_WORKLOAD_TIMEOUT/900 for full, 300 for smoke)")
    parser.add_argument("--compile-timeout", type=int, default=0,
                        help="compile timeout passed to npu-kernelbench eval (0 = SEAM_COMPILE_TIMEOUT/600)")
    parser.add_argument("--lock-wait-timeout", type=int, default=0,
                        help="max seconds to wait for per-workspace full lock (0 = max(timeout, SEAM_FULL_LOCK_WAIT_TIMEOUT))")
    parser.add_argument("--kernelbench-root", default="/home/yiding/npu-kernelbench")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--feedback", default="")
    args = parser.parse_args()

    task = Path(args.task)
    out_root = Path(args.output_dir) if args.output_dir else task / "evaluations"
    eval_id = f"{args.mode}-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    envelope = evaluate(
        task=task,
        solution=Path(args.solution) if args.solution else task / "solution.json",
        kernelbench_root=Path(args.kernelbench_root),
        output_dir=out_root / eval_id,
        device=args.device,
        mode=args.mode,
        timeout=args.timeout,
        workload_timeout=args.workload_timeout,
        compile_timeout=args.compile_timeout,
        limit=args.limit,
        lock_wait_timeout=args.lock_wait_timeout,
    )
    line = json.dumps(envelope, ensure_ascii=False)
    if args.feedback and envelope["status"] != "blocked":
        feedback_path = Path(args.feedback).expanduser().resolve()
        feedback_path.parent.mkdir(parents=True, exist_ok=True)
        with feedback_path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    print(line)
    if envelope["status"] == "blocked":
        return 2
    return 0 if envelope["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
