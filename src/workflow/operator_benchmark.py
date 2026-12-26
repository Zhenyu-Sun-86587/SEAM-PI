"""Workflow candidate checks, runtime configuration and KernelBench repair evidence."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from core.atomic_file import atomic_write_bytes
from core.operator_solution import solution_payload_errors
from eval import kernel_eval


SUPPORTED_SOLUTION_TYPES = {"ascendc"}


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return _sha256_bytes(payload)


def _load_solution(solution_path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    try:
        loaded = json.loads(solution_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"solution.json cannot be loaded: {exc}"]
    if not isinstance(loaded, dict):
        return None, ["solution.json must contain an object"]
    sources = loaded.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("solution.json must declare a non-empty sources list")
    return loaded, errors


def build_candidate_manifest(
    solution: str | Path,
    *,
    manifest_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build a hashable description of the candidate actually being evaluated."""
    solution_path = Path(solution).expanduser().resolve()
    solution_bytes = solution_path.read_bytes() if solution_path.is_file() else b""
    loaded, errors = _load_solution(solution_path) if solution_path.is_file() else (
        None,
        ["solution.json is missing"],
    )
    sources = loaded.get("sources", []) if isinstance(loaded, dict) else []
    source_entries: list[dict[str, Any]] = []
    materialized_entries: list[dict[str, Any]] = []
    for source in sources if isinstance(sources, list) else []:
        if not isinstance(source, dict):
            errors.append("sources must contain objects")
            continue
        relative_path = source.get("path")
        content = source.get("content")
        if not isinstance(relative_path, str) or not relative_path:
            errors.append("each source must have a non-empty path")
            continue
        if not isinstance(content, str):
            errors.append(f"source content must be a string: {relative_path}")
            continue
        relative = Path(relative_path)
        if relative.is_absolute() or ".." in relative.parts:
            errors.append(f"source path escapes candidate root: {relative_path}")
            continue
        source_entry = {
            "path": relative_path,
            "content_sha256": _sha256_bytes(content.encode("utf-8")),
            "content_present": True,
        }
        source_entries.append(source_entry)
        materialized_path = next(
            (
                candidate
                for candidate in (
                    solution_path.parent / relative,
                    solution_path.parent / "sources" / relative,
                )
                if candidate.is_file()
            ),
            None,
        )
        if materialized_path is not None:
            materialized_entries.append(
                {
                    "path": relative_path,
                    "sha256": _sha256_bytes(materialized_path.read_bytes()),
                    "matches_embedded": source_entry["content_sha256"]
                    == _sha256_bytes(materialized_path.read_bytes()),
                }
            )

    embedded_source_hash = _canonical_sha256(source_entries)
    materialized_source_hash = _canonical_sha256(materialized_entries)
    mismatches = [
        entry["path"]
        for entry in materialized_entries
        if entry.get("matches_embedded") is False
    ]
    manifest = {
        "manifest_version": 1,
        "solution_path": str(solution_path),
        "solution_sha256": _sha256_bytes(solution_bytes),
        "embedded_source_sha256": embedded_source_hash,
        "materialized_source_sha256": materialized_source_hash,
        "source_count": len(source_entries),
        "materialized_source_count": len(materialized_entries),
        "source_entries": source_entries,
        "materialized_entries": materialized_entries,
        "writeback_status": "mismatch" if mismatches else "consistent",
        "writeback_mismatches": mismatches,
        "errors": errors,
        "candidate_evaluable": not errors and not mismatches,
    }
    if manifest_path is not None:
        destination = Path(manifest_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        manifest["manifest_path"] = str(destination)
    return manifest


def _resource_snapshot(path: Path) -> dict[str, Any]:
    """Capture disk and inode availability without making policy decisions."""
    try:
        usage = shutil.disk_usage(path)
        stat = os.statvfs(path)
        return {
            "path": str(path),
            "free_bytes": usage.free,
            "total_bytes": usage.total,
            "free_inodes": stat.f_bavail,
            "total_inodes": stat.f_files,
        }
    except OSError as exc:
        return {"path": str(path), "error": str(exc)}


def _classify_timeout(trace_count: int, stdout: str, stderr: str) -> str:
    evidence = f"{stdout}\n{stderr}".lower()
    if any(marker in evidence for marker in ("segmentation fault", "sigsegv", "core dumped")):
        return "host_crash"
    if any(
        marker in evidence for marker in ("devmm", "507035", "vector core", "page fault", "aivec")
    ):
        return "device_memory_fault"
    if any(marker in evidence for marker in ("setflag", "waitflag", "synchronize", "device hang")):
        return "device_sync_hang"
    if "no space left on device" in evidence or "cannot allocate memory" in evidence:
        return "resource_exhausted"
    return "partial_trace_timeout" if trace_count else "no_trace_timeout"


def evaluate_and_summarize_operator(
    task_dir: str | Path,
    solution: str | Path,
    kernelbench_root: str | Path,
    output_dir: str | Path,
    *,
    iteration: str = "0",
    timeout: int = 0,
    runtime_env_file: str | Path | None = None,
    leased_device: int | None = None,
) -> dict[str, Any]:
    """Freeze the packed candidate, run the shared full eval, and attach repair evidence."""
    task = Path(task_dir).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    evaluation_id = f"eval-{uuid.uuid4().hex}"
    evaluation_dir = output / "evaluations" / f"iteration-{iteration}" / evaluation_id
    evaluation_dir.mkdir(parents=True)
    candidate_manifest = build_candidate_manifest(
        solution, manifest_path=evaluation_dir / "candidate_manifest.json"
    )
    result: dict[str, Any] = {
        "evaluation_id": evaluation_id,
        "iteration": str(iteration),
        "evaluation_dir": str(evaluation_dir),
        "candidate_manifest_path": candidate_manifest["manifest_path"],
        "candidate_manifest": candidate_manifest,
    }
    if not candidate_manifest["candidate_evaluable"]:
        result.update({
            "evaluation_status": "blocked",
            "failure_category": "artifact_writeback_failed"
            if candidate_manifest["writeback_mismatches"] else "candidate_invalid",
            "operator_passed": False,
            "evaluation_valid": False,
        })
        return _record_evaluation(result, output, solution)

    evaluation_env_file, env = _prepare_evaluation_runtime(
        evaluation_dir, runtime_env_file
    )
    snapshot_path = evaluation_dir / "solution.json"
    snapshot_bytes = Path(candidate_manifest["solution_path"]).read_bytes()
    if _sha256_bytes(snapshot_bytes) != candidate_manifest["solution_sha256"]:
        raise ValueError("candidate changed before evaluation snapshot")
    atomic_write_bytes(snapshot_path, snapshot_bytes)
    snapshot_path.chmod(0o444)

    visible = env.get("ASCEND_RT_VISIBLE_DEVICES") or os.getenv("ASCEND_RT_VISIBLE_DEVICES", "")
    device = os.getenv("SEAM_ASCEND_DEVICE") or visible.partition(",")[0].strip() or "0"
    if leased_device is not None:
        device = str(leased_device)
    resource_before = _resource_snapshot(evaluation_dir)
    feedback = kernel_eval.evaluate(
        task=task, solution=snapshot_path, kernelbench_root=Path(kernelbench_root),
        output_dir=evaluation_dir, device=device, mode="full", timeout=timeout, env=env,
    )
    result.update({
        "evaluation_status": feedback["status"],
        "summary": feedback["summary"],
        "feedback_path": str(evaluation_dir / "feedback.json"),
        "evaluation_runtime_env_file": str(evaluation_env_file),
        "evaluated_solution_path": str(snapshot_path),
        "evaluated_solution_sha256": candidate_manifest["solution_sha256"],
        "evaluation_scope": feedback["attribution"],
        "failure_category": feedback.get("failure_category", ""),
    })
    if feedback["status"] == "blocked":
        result.update(operator_passed=False, evaluation_valid=False)
        return _record_evaluation(result, output, snapshot_path)

    metrics = feedback["metrics"]
    artifacts = feedback["artifacts"]
    traces_path = Path(artifacts["traces"])
    traces = list(kernel_eval.iter_jsonl(traces_path))
    result.update(_workflow_summary(
        metrics, traces, traces_path, task.name,
        evaluation_dir / f"summary.iteration-{iteration}.json",
    ))
    if result["operator_passed"]:
        result["failure_category"] = ""
    result["evaluation_valid"] = metrics["valid_evaluation"]
    result["failure_origins"] = metrics["failure_origins"]
    result["reference_invalid"] = feedback["attribution"] == "reference"
    if result["reference_invalid"]:
        result["evaluation_completeness"] = "reference_failed"
    elif metrics["trace_complete"]:
        result["evaluation_completeness"] = "complete"
    else:
        result["evaluation_completeness"] = "partial" if traces else "no_trace"

    command = feedback["command"]
    npu_ids = [str(feedback["device"])] if "device" in feedback else []
    process = {
        "command": command,
        "exit_code": feedback["exit_code"],
        "duration_s": feedback["duration_s"],
        "timeouts": feedback["timeouts"],
        "runner_mode": command[command.index("--runner") + 1] if "--runner" in command else "",
        "npu_ids": npu_ids,
        "runner_worker_count": len(npu_ids),
        "visible_device": ",".join(npu_ids),
        "stdout_path": artifacts["stdout"],
        "stderr_path": artifacts["stderr"],
        "work_dir": artifacts["work"],
        "profile_dir": artifacts["profile"],
        "resource_before": resource_before,
        "resource_after": _resource_snapshot(evaluation_dir),
    }
    process_path = evaluation_dir / "process.json"
    process_path.write_text(
        json.dumps(process, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    result.update(process, process_metadata_path=str(process_path))

    result["executed_count"] = metrics["total_workloads"]
    result["not_run_count"] = max(0, metrics["expected_workloads"] - metrics["total_workloads"])
    result["trace_sequence"], result["trace_sequence_omitted_count"] = _trace_sequence_digest(
        traces, task / "workload.jsonl",
    )
    failing, failure_count = _failing_workload_digest(traces)
    result["failing_workloads"] = failing
    result["failing_workload_count"] = failure_count
    result["first_failure_workload"] = failing[0]["uuid"] if failing else ""
    result["cascade_failure_count"] = max(0, failure_count - 1)
    result["timeout_trace_count"] = sum(
        count for status, count in metrics["statuses"].items()
        if status.upper() in {"TIMEOUT", "TIMED_OUT", "TIMEOUT_ERROR"}
    )
    if feedback["status"] == "timeout" and command:
        result["timeout_classification"] = _classify_timeout(
            metrics["total_workloads"],
            Path(artifacts["stdout"]).read_text(encoding="utf-8", errors="replace"),
            Path(artifacts["stderr"]).read_text(encoding="utf-8", errors="replace"),
        )
    elif result["timeout_trace_count"]:
        result["timeout_classification"] = "runner_workload_timeout"
    result["timeout_workload"] = _select_timeout_workload(
        task / "workload.jsonl", traces,
        timed_out=bool(result.get("timeout_classification")),
        runner_mode=process["runner_mode"], runner_worker_count=len(npu_ids),
    )
    artifact_index = _index_diagnostic_artifacts(
        evaluation_dir,
        timeout_workload=result.get("timeout_workload"),
    )
    artifact_index_path = evaluation_dir / "diagnostic_artifacts.json"
    artifact_index_path.write_text(
        json.dumps(artifact_index, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    result["diagnostic_artifacts_path"] = str(artifact_index_path)
    result["profile_file_count"] = artifact_index["directories"]["profile"]["file_count"]
    result["work_file_count"] = artifact_index["directories"]["work"]["file_count"]
    return _record_evaluation(result, output, snapshot_path)


def _record_evaluation(
    result: dict[str, Any], output: Path, solution: str | Path,
) -> dict[str, Any]:
    evaluation_dir = Path(result["evaluation_dir"])
    manifest = build_failure_manifest(result, evaluation_dir / "traces.jsonl", solution)
    manifest["candidate_manifest"] = result["candidate_manifest"]
    manifest_path = evaluation_dir / "failure_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    result["failure_manifest_path"] = str(manifest_path)
    history_path = output / "iteration_history.json"
    history = []
    if history_path.is_file():
        try:
            loaded = json.loads(history_path.read_text(encoding="utf-8"))
            history = loaded if isinstance(loaded, list) else []
        except json.JSONDecodeError:
            history = []
    history.append(manifest)
    history_path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    result["iteration_history_path"] = str(history_path)
    return result


def _prepare_evaluation_runtime(
    evaluation_dir: Path, base_env_file: str | Path | None
) -> tuple[Path, dict[str, str]]:
    """Create an evaluation-owned temp/cache/staging namespace.

    KernelBench may create internal staging through ``tempfile`` or toolkit
    cache variables. Keeping these directories evaluation-scoped prevents a
    timed-out evaluator or another run from deleting a still-active
    candidate's sources. The temp directory is relocated to a short path when
    the nested evaluation path would exceed the Ascend compiler's AF_UNIX
    socket limit.
    """
    runtime_root = evaluation_dir / "runtime"
    cache_dir = runtime_root / "cache"
    staging_dir = runtime_root / "staging"
    env: dict[str, str] = {}
    if base_env_file:
        path = Path(base_env_file).expanduser().resolve()
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
    short_tmp_root = env.get("SEAM_OPERATOR_SHORT_TMP_ROOT") or os.environ.get(
        "SEAM_OPERATOR_SHORT_TMP_ROOT"
    )
    tmp_dir = runtime_root / "tmp"
    if short_tmp_root:
        # Ascend TBE/AOE opens AF_UNIX sockets below TMPDIR, whose sun_path is
        # capped at ~107 bytes; the nested evaluation path is too long for it.
        tmp_dir = Path(short_tmp_root).expanduser() / evaluation_dir.name[:60]
    if len(str(tmp_dir)) > 70:
        tmp_dir = Path(tempfile.gettempdir()) / "seam-kb" / evaluation_dir.name[:60]
    for directory in (tmp_dir, cache_dir, staging_dir):
        directory.mkdir(parents=True, exist_ok=True)
    env.update(
        {
            "SEAM_OPERATOR_EVALUATION_ROOT": str(evaluation_dir),
            "SEAM_OPERATOR_STAGING_ROOT": str(staging_dir),
            "TMPDIR": str(tmp_dir),
            "TMP": str(tmp_dir),
            "TEMP": str(tmp_dir),
            "XDG_CACHE_HOME": str(cache_dir),
        }
    )
    env_file = evaluation_dir / "runtime.env"
    env_file.write_text(
        "".join(f"{key}={value}\n" for key, value in sorted(env.items())),
        encoding="utf-8",
    )
    ownership = {
        "evaluation_dir": str(evaluation_dir),
        "staging_root": str(staging_dir),
        "owner": "seam.operator_benchmark",
    }
    (runtime_root / "ownership.json").write_text(
        json.dumps(ownership, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return env_file, env


def build_failure_manifest(
    result: dict[str, Any], traces_path: Path, solution: str | Path
) -> dict[str, Any]:
    """Build a prompt-friendly, validity-aware summary for one evaluation."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for trace in kernel_eval.iter_jsonl(traces_path):
        status = kernel_eval.trace_status(trace)
        if status != "PASSED":
            grouped.setdefault(status, []).append(trace)
    failures = []
    for status, rows in grouped.items():
        failures.append(
            {
                "category": status.lower(),
                "count": len(rows),
                "representative_workloads": [
                    str((row.get("workload") or {}).get("uuid") or row.get("uuid")
                        or row.get("workload_id") or "")
                    for row in rows[:5]
                ],
            }
        )
    solution_path = Path(solution).expanduser().resolve()
    solution_hash = ""
    if solution_path.is_file():
        solution_hash = hashlib.sha256(solution_path.read_bytes()).hexdigest()
    return {
        "iteration": str(result.get("iteration", "0")),
        "evaluation_id": result.get("evaluation_id", ""),
        "evaluation_valid": bool(result.get("evaluation_valid")),
        "evaluation_status": result.get("evaluation_status", ""),
        "failure_category": result.get("failure_category", ""),
        "exit_code": result.get("exit_code"),
        "timeout_classification": result.get("timeout_classification", ""),
        "timeout_trace_count": result.get("timeout_trace_count", 0),
        "runner_mode": result.get("runner_mode", ""),
        "npu_ids": result.get("npu_ids", []),
        "runner_worker_count": result.get("runner_worker_count", 0),
        "cleanup_status": result.get("cleanup_status", ""),
        "visible_device": result.get("visible_device", ""),
        "resource_before": result.get("resource_before", {}),
        "resource_after": result.get("resource_after", {}),
        "work_dir": result.get("work_dir", ""),
        "profile_dir": result.get("profile_dir", ""),
        "process_metadata_path": result.get("process_metadata_path", ""),
        "diagnostic_artifacts_path": result.get("diagnostic_artifacts_path", ""),
        "profile_file_count": result.get("profile_file_count", 0),
        "work_file_count": result.get("work_file_count", 0),
        "solution_sha256": solution_hash,
        "evaluated_solution_path": result.get("evaluated_solution_path", ""),
        "evaluated_solution_sha256": result.get("evaluated_solution_sha256", ""),
        "candidate_manifest_path": result.get("candidate_manifest_path", ""),
        "embedded_source_sha256": result.get("candidate_manifest", {}).get(
            "embedded_source_sha256", ""
        ),
        "materialized_source_sha256": result.get("candidate_manifest", {}).get(
            "materialized_source_sha256", ""
        ),
        "writeback_status": result.get("candidate_manifest", {}).get("writeback_status", ""),
        "total": result.get("total_workloads", 0),
        "passed": result.get("passed_workloads", 0),
        "executed_count": result.get("executed_count", 0),
        "not_run_count": result.get("not_run_count", 0),
        "statuses": result.get("statuses", {}),
        "failure_groups": failures,
        "failure_origins": result.get("failure_origins", {}),
        "feedback_path": result.get("feedback_path", ""),
        "trace_complete": bool(result.get("trace_complete")),
        "invalid_reason": (
            ""
            if result.get("evaluation_valid")
            else result.get("failure_category")
            or result.get("evaluation_status", "incomplete_traces")
        ),
        "traces_path": str(traces_path),
        "evaluation_scope": result.get("evaluation_scope", "unknown"),
        "evaluation_completeness": result.get("evaluation_completeness", "unknown"),
        "first_failure_workload": result.get("first_failure_workload", ""),
        "timeout_workload": result.get("timeout_workload"),
        "trace_sequence": result.get("trace_sequence", []),
        "trace_sequence_omitted_count": result.get("trace_sequence_omitted_count", 0),
        "cascade_failure_count": result.get("cascade_failure_count", 0),
    }


def classify_operator_evaluation(result: dict[str, Any]) -> dict[str, Any]:
    """Map evaluator evidence to a deterministic repair role."""
    category = str(result.get("failure_category") or "")
    scope = str(result.get("evaluation_scope") or "unknown")
    completeness = str(result.get("evaluation_completeness") or "unknown")
    if result.get("operator_passed") is True:
        return {
            "category": "passed",
            "repair_role": "none",
            "evaluation_completeness": completeness,
            "requires_single_workload_debug": False,
        }
    if category in {"artifact_writeback_failed", "candidate_invalid", "stale_candidate"}:
        return {
            "category": category,
            "repair_role": "artifact_repair",
            "evaluation_completeness": "not_evaluated",
            "requires_single_workload_debug": False,
        }
    if (
        str(result.get("evaluation_status") or "") == "timeout"
        or result.get("timeout_trace_count")
        or category in {"timeout", "device_sync_hang", "no_trace_timeout", "partial_trace_timeout"}
    ):
        executed = int(result.get("executed_count") or 0)
        timeout_workload = result.get("timeout_workload")
        if not isinstance(timeout_workload, dict):
            failing = result.get("failing_workloads") or []
            timeout_workload = next(
                (
                    row
                    for row in failing
                    if isinstance(row, dict)
                    and str(row.get("status") or "").upper()
                    in {"TIMEOUT", "TIMED_OUT", "TIMEOUT_ERROR"}
                ),
                None,
            )
        timeout_index = (
            timeout_workload.get("index")
            if isinstance(timeout_workload, dict)
            else None
        )
        try:
            timeout_index = int(timeout_index)
        except (TypeError, ValueError):
            timeout_index = None
        selection_basis = (
            str(timeout_workload.get("selection_basis") or "")
            if isinstance(timeout_workload, dict)
            else ""
        )
        timeout_kind = (
            "post_workload_cleanup"
            if selection_basis == "outer_timeout_after_all_workload_traces"
            else "first_workload"
            if timeout_index == 0
            else "no_trace"
            if executed == 0 and timeout_index is None
            else "partial_trace"
        )
        workload_is_identified = (
            isinstance(timeout_workload, dict)
            and timeout_workload.get("index") is not None
            and bool(timeout_workload.get("uuid"))
        )
        return {
            "category": "timeout",
            "timeout_kind": timeout_kind,
            "timeout_classification": result.get("timeout_classification") or category or "timeout",
            "repair_role": "timeout_analyzer",
            "evaluation_completeness": completeness,
            "requires_single_workload_debug": workload_is_identified,
            "requires_instrumented_probe": True,
            "first_failure_workload": result.get("first_failure_workload", ""),
            "timeout_workload": timeout_workload,
        }
    if category in {"environment", "resource_exhausted", "staging_missing", "cleanup_failed"}:
        return {
            "category": category,
            "repair_role": "operator_environment_fixer",
            "evaluation_completeness": completeness,
            "requires_single_workload_debug": False,
        }
    if scope == "reference" or completeness == "reference_failed":
        return {
            "category": "reference_unavailable",
            "repair_role": "operator_environment_fixer",
            "evaluation_completeness": "reference_failed",
            "requires_single_workload_debug": False,
        }
    if category in {
        "device_memory_fault",
        "host_crash",
    }:
        return {
            "category": category,
            "repair_role": "operator_fixer",
            "evaluation_completeness": completeness,
            "requires_single_workload_debug": True,
            "first_failure_workload": result.get("first_failure_workload", ""),
        }
    if category in {"build", "compile_error", "incomplete_trace"}:
        return {
            "category": category,
            "repair_role": "operator_fixer",
            "evaluation_completeness": completeness,
            "requires_single_workload_debug": False,
        }
    return {
        "category": category or "inconclusive",
        "repair_role": "operator_fixer" if scope == "candidate" else "none",
        "evaluation_completeness": completeness,
        "requires_single_workload_debug": False,
    }


def detect_operator_runtime(
    *,
    kernelbench_root: str | Path,
    target_soc: str,
    probe_in_root: bool = False,
) -> dict[str, Any]:
    """Collect deterministic runtime facts before an operator is generated."""
    root = Path(kernelbench_root).expanduser().resolve()
    python_candidates = []
    configured_python = os.environ.get("PYTHON")
    if configured_python:
        python_candidates.append(configured_python)
    python_candidates.extend([str(root / ".venv/bin/python"), sys.executable])
    python_executable = next(
        (candidate for candidate in python_candidates if Path(candidate).exists()),
        sys.executable,
    )

    def command_output(command: list[str]) -> tuple[bool, str]:
        try:
            completed = subprocess.run(
                command,
                cwd=root if probe_in_root else None,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        output = (completed.stdout or completed.stderr).strip()
        return completed.returncode == 0, output

    def python_probe(script: str) -> tuple[bool, str]:
        return command_output([python_executable, "-c", script])

    _, python_version = command_output([python_executable, "--version"])
    version_gated_apis = [
        ("npu_grouped_matmul_swiglu_quant_v2", "npu_grouped_matmul_swiglu_quant", "8.5"),
        ("npu_flash_attention_score_v3", "npu_flash_attention_score_v2", "8.5"),
    ]
    # Import torch and the NPU plugin once, in the selected benchmark Python.
    # Availability, version and gated API flags must refer to the same process.
    ok, output = python_probe(f"""
import json, torch, torch_npu
count = torch.npu.device_count()
names = {[entry[0] for entry in version_gated_apis]!r}
print(json.dumps(dict(
    torch_version=torch.__version__,
    torch_npu_version=getattr(torch_npu, "__version__", "unknown"),
    npu_available=bool(torch.npu.is_available()),
    device_count=count,
    device_names=[torch.npu.get_device_name(0)] if count else [],
    apis=[name for name in names if hasattr(torch_npu, name)],
)))
""")
    try:
        facts = json.loads(output.splitlines()[-1]) if ok and output else {}
    except json.JSONDecodeError:
        facts = {}
    if not isinstance(facts, dict):
        facts = {}
    deps: dict[str, bool] = {}
    for package in ("decorator", "scipy", "attrs", "psutil"):
        ok, _ = python_probe(f"import {package}")
        deps[package] = ok
    smi_ok, smi_data = command_output(["npu-smi", "info"])
    kernelbench_ok, kernelbench_data = command_output(
        ["uv", "run", "npu-kernelbench", "--help"]
    )
    ascend_home = os.environ.get("ASCEND_HOME_PATH", "")
    opp_path = os.environ.get("ASCEND_OPP_PATH", "")
    ascendc_path = (
        Path(ascend_home) / "compiler" if ascend_home else Path("/nonexistent")
    )
    blocking: list[str] = []
    warnings: list[str] = []
    if not facts:
        blocking.append("torch / torch_npu runtime probe failed")
    else:
        if facts.get("npu_available") is not True:
            blocking.append("torch_npu NPU availability check failed")
        if not facts.get("torch_npu_version"):
            blocking.append("torch_npu version unavailable")
        if not facts.get("device_count") or not facts.get("device_names"):
            blocking.append("NPU device probe failed")
    if not smi_ok:
        warnings.append("npu-smi info failed")
    if not kernelbench_ok:
        blocking.append("KernelBench CLI probe failed")
    missing_deps = [package for package, ok in deps.items() if not ok]
    if missing_deps:
        blocking.append(f"missing runtime dependencies: {', '.join(missing_deps)}")
    if not root.is_dir():
        blocking.append(f"KernelBench root does not exist: {root}")

    # Probe CANN API availability
    api_availability: dict[str, dict[str, Any]] = {}
    for v2_api, v1_api, min_version in version_gated_apis:
        available = v2_api in facts.get("apis", [])
        api_availability[v2_api] = {
            "available": available,
            "fallback": v1_api,
            "min_cann_version": min_version,
            "reason": f"Requires CANN >= {min_version}" if not available else "available",
        }

    return {
        "operation": "operator_runtime_detect",
        "phase_id": "phase_1_operator_runtime_detect",
        "runtime_status": "blocked" if blocking else ("warning" if warnings else "ready"),
        "python_executable": python_executable,
        "python_version": python_version,
        "torch_version": facts.get("torch_version", ""),
        "torch_npu_version": facts.get("torch_npu_version", ""),
        "npu_available": facts.get("npu_available") is True,
        "device_count": facts.get("device_count", 0),
        "device_names": facts.get("device_names", []),
        "target_soc": target_soc,
        "driver_version": smi_data[:1000] if smi_ok else "",
        "firmware_version": "",
        "cann_version": os.environ.get("ASCEND_TOOLKIT_HOME", ascend_home),
        "ascendc_available": ascendc_path.is_dir(),
        "opp_path": opp_path,
        "kernelbench_available": kernelbench_ok,
        "dependency_checks": deps,
        "api_availability": api_availability,
        "path_checks": {
            "kernelbench_root": root.is_dir(),
            "ascend_home": bool(ascend_home),
            "opp_path": bool(opp_path),
            "output_writable": os.access(root, os.W_OK),
        },
        "smoke_test": {"status": "not_run", "summary": "runtime facts only"},
        "blocking_issues": blocking,
        "warnings": warnings,
        "evidence": [kernelbench_data[:1000]],
    }


def configure_operator_runtime(
    *, output_dir: str | Path, runtime_report: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Create a run-scoped runtime environment and isolated temp directories."""
    root = Path(output_dir).expanduser().resolve()
    runtime_root = root / "runtime"
    runtime_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = runtime_root / "tmp"
    cache_dir = runtime_root / "cache"
    staging_dir = runtime_root / "staging"
    for directory in (tmp_dir, cache_dir, staging_dir):
        directory.mkdir(parents=True, exist_ok=True)
    env_path = runtime_root / "runtime.env"
    env_values = {
        "SEAM_OPERATOR_RUN_ROOT": str(root),
        "SEAM_OPERATOR_STAGING_ROOT": str(staging_dir),
        "TMPDIR": str(tmp_dir),
        "TEMP": str(tmp_dir),
        "TMP": str(tmp_dir),
        "XDG_CACHE_HOME": str(cache_dir),
    }
    if runtime_report:
        python_executable = runtime_report.get("python_executable")
        if isinstance(python_executable, str) and python_executable:
            env_values["SEAM_OPERATOR_PYTHON"] = python_executable
        opp_path = runtime_report.get("opp_path")
        if isinstance(opp_path, str) and opp_path:
            env_values["ASCEND_OPP_PATH"] = opp_path
    env_path.write_text(
        "".join(f"{key}={value}\n" for key, value in env_values.items()),
        encoding="utf-8",
    )

    # Generate API compatibility mappings based on runtime detection
    api_mappings: dict[str, Any] = {}
    recommended_apis: dict[str, str] = {}
    if runtime_report and isinstance(runtime_report.get("api_availability"), dict):
        api_availability = runtime_report["api_availability"]
        for v2_api, info in api_availability.items():
            if isinstance(info, dict):
                available = info.get("available", False)
                fallback = info.get("fallback", "")
                if not available and fallback:
                    # Map torch_npu function name for easy reference in prompts
                    recommended_apis[v2_api] = fallback
                api_mappings[v2_api] = {
                    "available": available,
                    "fallback": fallback,
                    "reason": info.get("reason", ""),
                    "min_cann_version": info.get("min_cann_version", ""),
                }

    api_config_path = runtime_root / "api_compatibility.json"
    api_config = {
        "cann_version": runtime_report.get("cann_version", "") if runtime_report else "",
        "torch_npu_version": runtime_report.get("torch_npu_version", "") if runtime_report else "",
        "api_compatibility": api_mappings,
        "recommended_apis": recommended_apis,
        "usage_guidance": (
            "When implementing operators, use the 'recommended_apis' mapping. "
            "APIs marked as unavailable should be replaced with their fallback. "
            "Example: if npu_grouped_matmul_swiglu_quant_v2 is unavailable, "
            "use npu_grouped_matmul_swiglu_quant instead."
        ),
    }
    api_config_path.write_text(
        json.dumps(api_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    result = {
        "operation": "operator_runtime_configure",
        "phase_id": "phase_1_5_operator_runtime_configure",
        "configuration_status": "ready",
        "environment_file": str(env_path),
        "api_compatibility_file": str(api_config_path),
        "staging_root": str(staging_dir),
        "changes": [
            f"created {directory}" for directory in (tmp_dir, cache_dir, staging_dir)
        ] + ["created api_compatibility.json"],
        "verified_checks": [
            "runtime.env written",
            "run-scoped tmp/cache/staging created",
            "API compatibility mappings generated",
        ],
        "remaining_blocking_issues": [],
        "handoff_role": "",
        "summary": (
            f"Created run-scoped runtime configuration. "
            f"{len(recommended_apis)} version-gated APIs mapped to fallbacks."
        ),
    }
    (runtime_root / "configuration.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result
def _workload_shape(spec: Any) -> list[int]:
    if not isinstance(spec, dict):
        return []
    shape = spec.get("shape")
    if not isinstance(shape, list):
        return []
    out: list[int] = []
    for value in shape:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
            return []
        out.append(int(value))
    return out


def _workload_numel(shape: list[int]) -> int:
    total = 1
    for value in shape:
        total *= value
    return total


def _scalar_value(inputs: dict[str, Any], name: str) -> Any:
    spec = inputs.get(name)
    return spec.get("value") if isinstance(spec, dict) and spec.get("type") == "scalar" else None


def summarize_workloads(operator_name: str, workloads: list[dict[str, Any]]) -> dict[str, Any]:
    """Compact description of the workload space, plus clearly invalid cases.

    The model sees this before writing the kernel, so branch-heavy operators
    (largest=false, dim=0, tiny/huge shapes) are known up front instead of only
    after evaluation.
    """
    dtypes: dict[str, int] = {}
    rank_counts: dict[int, int] = {}
    per_rank: dict[int, dict[str, int]] = {}
    scalar_values: dict[str, set[str]] = {}
    tiny: list[int] = []
    huge: list[int] = []
    non_last_dim: list[int] = []
    largest_false: list[int] = []
    invalid: list[dict[str, Any]] = []

    for index, workload in enumerate(workloads):
        inputs = workload.get("inputs") if isinstance(workload, dict) else None
        if not isinstance(inputs, dict):
            continue
        for name, spec in inputs.items():
            if not isinstance(spec, dict):
                continue
            dtype = spec.get("dtype")
            if isinstance(dtype, str):
                dtypes[dtype] = dtypes.get(dtype, 0) + 1
            shape = _workload_shape(spec)
            if shape:
                rank = len(shape)
                rank_counts[rank] = rank_counts.get(rank, 0) + 1
                numel = _workload_numel(shape)
                bucket = per_rank.setdefault(rank, {"min": numel, "max": numel})
                bucket["min"] = min(bucket["min"], numel)
                bucket["max"] = max(bucket["max"], numel)
                if numel <= 1:
                    tiny.append(index)
                if numel >= 100_000_000:
                    huge.append(index)
            if spec.get("type") == "scalar" and "value" in spec:
                scalar_values.setdefault(name, set()).add(
                    json.dumps(spec["value"], sort_keys=True)
                )
        dim = _scalar_value(inputs, "dim")
        if isinstance(dim, int) and dim != -1:
            non_last_dim.append(index)
        if operator_name == "TopK" and _scalar_value(inputs, "largest") is False:
            largest_false.append(index)

    lowered = operator_name.lower()
    for index, workload in enumerate(workloads):
        inputs = workload.get("inputs") if isinstance(workload, dict) else None
        if not isinstance(inputs, dict):
            continue
        dim = _scalar_value(inputs, "dim")
        if lowered == "topk":
            x_shape = _workload_shape(inputs.get("x", {}))
            k = _scalar_value(inputs, "k")
            if x_shape and isinstance(k, int):
                axis = (
                    dim
                    if isinstance(dim, int) and dim < 0
                    else (dim if isinstance(dim, int) else len(x_shape) - 1)
                )
                axis = axis + len(x_shape) if axis < 0 else axis
                if 0 <= axis < len(x_shape) and k > x_shape[axis]:
                    invalid.append(
                        {"index": index, "reason": f"k={k} exceeds x.shape[{axis}]={x_shape[axis]}"}
                    )
        elif lowered == "scatter":
            x_shape = _workload_shape(inputs.get("x", {}))
            index_spec = inputs.get("index", {})
            index_range = index_spec.get("range") if isinstance(index_spec, dict) else None
            if (
                x_shape
                and isinstance(dim, int)
                and isinstance(index_range, list)
                and len(index_range) == 2
            ):
                axis = dim + len(x_shape) if dim < 0 else dim
                low, high = index_range
                if 0 <= axis < len(x_shape) and isinstance(high, int) and isinstance(low, int):
                    if high > x_shape[axis] or low < -x_shape[axis]:
                        invalid.append(
                            {
                                "index": index,
                                "reason": (
                                    f"index range [{low},{high}) exceeds "
                                    f"x.shape[{axis}]={x_shape[axis]}"
                                ),
                            }
                        )

    summary = {
        "workload_count": len(workloads),
        "dtypes": dtypes,
        "rank_counts": {str(key): value for key, value in sorted(rank_counts.items())},
        "numel_by_rank": {str(key): value for key, value in sorted(per_rank.items())},
        "scalar_values": {key: sorted(values) for key, values in sorted(scalar_values.items())},
        "edge_cases": {
            "tiny_workloads": sorted(set(tiny)),
            "huge_workloads": sorted(set(huge)),
            "non_last_dim_workloads": sorted(set(non_last_dim)),
            "largest_false_workloads": sorted(set(largest_false)),
        },
        "invalid_workloads": invalid,
    }
    return summary


def validate_operator_task(task_dir: str | Path) -> dict[str, Any]:
    """Validate the minimum files required for one KernelBench operator task."""
    root = Path(task_dir).expanduser().resolve()
    definition_path = root / "definition.json"
    workload_path = root / "workload.jsonl"
    errors: list[str] = []
    definition: dict[str, Any] = {}
    workloads: list[dict[str, Any]] = []

    if not root.is_dir():
        errors.append(f"operator task directory does not exist: {root}")
    if not definition_path.is_file():
        errors.append("definition.json is missing")
    else:
        try:
            loaded = json.loads(definition_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                errors.append("definition.json must contain an object")
            else:
                definition = loaded
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"definition.json cannot be loaded: {exc}")
    if not workload_path.is_file():
        errors.append("workload.jsonl is missing")
    else:
        try:
            for line_number, line in enumerate(
                workload_path.read_text(encoding="utf-8").splitlines(), 1
            ):
                if not line.strip():
                    continue
                loaded = json.loads(line)
                if not isinstance(loaded, dict):
                    errors.append(f"workload.jsonl:{line_number} must contain an object")
                else:
                    workloads.append(loaded)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"workload.jsonl cannot be loaded: {exc}")

    operator_name = str(definition.get("name", "")).strip()
    if not operator_name:
        errors.append("definition.name must be a non-empty string")
    if not isinstance(definition.get("reference"), str) or not definition[
        "reference"
    ].strip():
        errors.append("definition.reference must be a non-empty string")
    if not workloads:
        errors.append("workload.jsonl must contain at least one workload")
    level = root.parent.name if root.parent.name.startswith("level") else ""
    _workload_summary = summarize_workloads(operator_name, workloads)

    return {
        "validation_passed": not errors,
        "errors": errors,
        "operator_task_dir": str(root),
        "operator_name": operator_name,
        "level": level,
        "definition_path": str(definition_path),
        "workload_path": str(workload_path),
        "workload_count": len(workloads),
        "definition": definition,
        "workload_summary": _workload_summary,
        "invalid_workloads": _workload_summary["invalid_workloads"],
    }


def validate_operator_artifact(
    solution: str | Path,
    task_dir: str | Path,
    *,
    baseline_sha256: str = "",
    require_changed: bool = False,
) -> dict[str, Any]:
    """Check whether the current candidate can be evaluated safely."""
    solution_path = Path(solution).expanduser().resolve()
    task_root = Path(task_dir).expanduser().resolve()
    candidate_manifest = build_candidate_manifest(solution_path)
    errors = list(candidate_manifest["errors"])
    loaded_solution, _ = _load_solution(solution_path) if solution_path.is_file() else (None, [])
    if isinstance(loaded_solution, dict) and any(
        field in loaded_solution for field in ("spec", "operator", "solution_type")
    ):
        errors.extend(solution_payload_errors(loaded_solution))
    source_dir = solution_path.parent / "sources"
    artifact_complete = solution_path.is_file() and solution_path.stat().st_size > 0
    if source_dir.exists() and not source_dir.is_dir():
        errors.append("sources exists but is not a directory")
        artifact_complete = False
    if candidate_manifest["writeback_status"] == "mismatch":
        errors.append("embedded source content differs from materialized source")
    solution_sha256 = candidate_manifest["solution_sha256"]
    candidate_changed = bool(solution_sha256 and solution_sha256 != baseline_sha256)
    # A rebuild that is a byte-identical no-op over an already-complete
    # candidate is legitimate: the builder stages sources from the embedded
    # content, so an unchanged solution.json still evaluates safely. Only
    # flag staleness when the artifact set is not fully materialized and
    # hash-consistent on disk.
    fully_materialized = (
        not candidate_manifest["errors"]
        and candidate_manifest["writeback_status"] == "consistent"
        and candidate_manifest["materialized_source_count"]
        == candidate_manifest["source_count"]
    )
    stale_error = (
        "solution.json did not change after a rebuild attempt"
        if (
            require_changed
            and not candidate_changed
            and not errors
            and not fully_materialized
        )
        else ""
    )
    if stale_error:
        errors.append(stale_error)
    candidate_evaluable = not errors
    return {
        "operation": "operator_artifact_validate",
        "solution_path": str(solution_path),
        "task_dir": str(task_root),
        "solution_ready": not errors,
        "artifact_complete": artifact_complete and not errors,
        "candidate_evaluable": candidate_evaluable,
        "candidate_changed": candidate_changed,
        "stale_candidate": stale_error != "",
        "rebuild_required": bool(candidate_manifest["errors"] or not artifact_complete),
        "pack_required": candidate_manifest["writeback_status"] == "mismatch",
        "errors": errors,
        "solution_sha256": solution_sha256,
        "candidate_manifest": candidate_manifest,
        "embedded_source_sha256": candidate_manifest["embedded_source_sha256"],
        "materialized_source_sha256": candidate_manifest["materialized_source_sha256"],
        "writeback_status": candidate_manifest["writeback_status"],
    }


def _workload_input_summary(workload: Any) -> dict[str, Any]:
    if not isinstance(workload, dict):
        return {}
    inputs = workload.get("inputs") or {}
    if not isinstance(inputs, dict):
        return {}
    summary: dict[str, Any] = {}
    for name, spec in inputs.items():
        if not isinstance(spec, dict):
            continue
        if spec.get("shape"):
            summary[str(name)] = {
                "shape": spec.get("shape"),
                "dtype": spec.get("dtype"),
            }
        elif spec.get("type") == "scalar":
            summary[str(name)] = spec.get("value")
    return summary


def _select_timeout_workload(
    workload_path: Path,
    traces: list[dict[str, Any]],
    *,
    timed_out: bool,
    runner_mode: str = "unknown",
    runner_worker_count: int = 0,
) -> dict[str, Any] | None:
    workloads = list(kernel_eval.iter_jsonl(workload_path))
    timeout_traces: list[tuple[int, dict[str, Any], dict[str, Any], str]] = []
    for index, trace in enumerate(traces):
        status = kernel_eval.trace_status(trace).upper()
        if status not in {"TIMEOUT", "TIMED_OUT", "TIMEOUT_ERROR"}:
            continue
        workload = trace.get("workload")
        if not isinstance(workload, dict) and index < len(workloads):
            workload = workloads[index]
        if not isinstance(workload, dict):
            workload = {}
        evaluation = trace.get("evaluation")
        log = str(evaluation.get("log") or "") if isinstance(evaluation, dict) else ""
        timeout_traces.append((index, trace, workload, log))

    def workload_record(
        index: int, trace: dict[str, Any], workload: dict[str, Any], status: str
    ) -> dict[str, Any]:
        return {
            "index": index,
            "uuid": workload.get("uuid") or trace.get("uuid") or trace.get("workload_id", ""),
            "inputs": _workload_input_summary(workload),
            "status": status,
        }

    synthetic_timeouts = [
        (index, trace, workload, log)
        for index, trace, workload, log in timeout_traces
        if "(or worker crashed)" in log.lower()
    ]
    if synthetic_timeouts:
        if runner_mode == "persistent" and runner_worker_count == 1:
            index, trace, workload, log = synthetic_timeouts[0]
            selected = workload_record(index, trace, workload, "TIMEOUT")
            return {
                **selected,
                "selection_basis": "first_unreturned_single_worker_batch",
                "is_inferred": True,
                "is_ambiguous": False,
                "trace_status_is_synthetic": True,
                "inference_evidence": log[:240],
                "synthetic_timeout_count": len(synthetic_timeouts),
            }

        worker_count = max(1, runner_worker_count)
        first_by_worker: dict[int, tuple[int, dict[str, Any], dict[str, Any], str]] = {}
        for item in synthetic_timeouts:
            first_by_worker.setdefault(item[0] % worker_count, item)
        candidates = [
            workload_record(index, trace, workload, "TIMEOUT")
            for index, trace, workload, _ in sorted(first_by_worker.values())
        ]
        first = candidates[0]
        return {
            **first,
            "selection_basis": "first_unreturned_parallel_worker_batches",
            "is_inferred": True,
            "is_ambiguous": len(candidates) > 1 or runner_mode != "persistent",
            "trace_status_is_synthetic": True,
            "candidate_workloads": candidates,
            "synthetic_timeout_count": len(synthetic_timeouts),
        }

    if timeout_traces:
        index, trace, workload, _ = timeout_traces[0]
        return {
            **workload_record(index, trace, workload, kernel_eval.trace_status(trace).upper()),
            "selection_basis": "timeout_trace",
            "is_inferred": False,
            "is_ambiguous": False,
            "trace_status_is_synthetic": False,
        }

    if not timed_out:
        return None
    if not traces:
        return {
            "index": None,
            "uuid": "",
            "inputs": {},
            "status": "UNKNOWN_NO_TRACE",
            "selection_basis": "outer_timeout_before_any_trace",
            "is_inferred": True,
            "is_ambiguous": True,
            "trace_status_is_synthetic": False,
        }
    if len(traces) >= len(workloads):
        return {
            "index": None,
            "uuid": "",
            "inputs": {},
            "status": "ALL_WORKLOADS_RECORDED_BEFORE_TIMEOUT",
            "selection_basis": "outer_timeout_after_all_workload_traces",
            "is_inferred": True,
            "is_ambiguous": True,
            "trace_status_is_synthetic": False,
        }
    index = len(traces)
    workload = workloads[index]
    return {
        "index": index,
        "uuid": workload.get("uuid", ""),
        "inputs": _workload_input_summary(workload),
        "status": "NOT_RECORDED_AT_TIMEOUT",
        "selection_basis": "next_unrecorded_workload",
        "is_inferred": True,
        "is_ambiguous": runner_mode != "persistent" or runner_worker_count > 1,
        "trace_status_is_synthetic": False,
    }


def _trace_sequence_digest(
    traces: list[dict[str, Any]], workload_path: Path, *, max_entries: int = 200
) -> tuple[list[dict[str, Any]], int]:
    """Keep workload ordering visible without copying full trace payloads."""
    workloads = list(kernel_eval.iter_jsonl(workload_path))
    sequence: list[dict[str, Any]] = []
    for index, trace in enumerate(traces[:max_entries]):
        workload = trace.get("workload")
        if not isinstance(workload, dict) and index < len(workloads):
            workload = workloads[index]
        if not isinstance(workload, dict):
            workload = {}
        evaluation = trace.get("evaluation")
        if not isinstance(evaluation, dict):
            evaluation = {}
        log = str(evaluation.get("log") or evaluation.get("error") or "")
        sequence.append(
            {
                "index": index,
                "uuid": workload.get("uuid") or trace.get("uuid") or trace.get("workload_id", ""),
                "status": kernel_eval.trace_status(trace).upper(),
                "inputs": _workload_input_summary(workload),
                "trace_status_is_synthetic": "(or worker crashed)" in log.lower(),
                "log_excerpt": log[:400],
            }
        )
    return sequence, max(0, len(traces) - len(sequence))


def _index_diagnostic_artifacts(
    evaluation_dir: Path,
    *,
    max_files_per_directory: int = 1000,
    timeout_workload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Index saved evaluator/profile files without copying potentially large data."""
    files: list[dict[str, Any]] = []
    directories: dict[str, dict[str, Any]] = {}

    for path in sorted(evaluation_dir.iterdir()):
        if path.name == "runtime.env" or path.is_symlink() or not path.is_file():
            continue
        try:
            files.append({
                "kind": "evaluator_artifact",
                "relative_path": str(path.relative_to(evaluation_dir)),
                "path": str(path.resolve()),
                "size_bytes": path.stat().st_size,
            })
        except OSError:
            continue

    profile_count = 0
    profile_bytes = 0
    profile_entries: list[dict[str, Any]] = []
    work_count = 0
    work_bytes = 0
    work_artifact_count = 0
    work_entries: list[dict[str, Any]] = []
    targeted_profile_entries: list[dict[str, Any]] = []
    other_profile_entries: list[dict[str, Any]] = []
    profile_roots: set[str] = set()
    timeout_workload_uuids = {
        str(item.get("uuid"))
        for item in (timeout_workload or {}).get("candidate_workloads", [])
        if isinstance(item, dict) and item.get("uuid")
    }
    if isinstance(timeout_workload, dict) and timeout_workload.get("uuid"):
        timeout_workload_uuids.add(str(timeout_workload["uuid"]))

    def profile_identity(path: Path) -> tuple[str, str, str] | None:
        parts = path.relative_to(evaluation_dir).parts
        if parts[0] == "profile":
            profile_index = 1
        elif parts[0] == "work" and "profile" in parts[1:]:
            profile_index = parts.index("profile", 1) + 1
        else:
            return None
        if profile_index >= len(parts):
            return None
        profile_dir = parts[profile_index]
        if profile_dir.endswith("_sol"):
            return (profile_dir[:-4], "candidate", str(Path(*parts[:profile_index + 1])))
        if profile_dir.endswith("_ref"):
            return (profile_dir[:-4], "reference", str(Path(*parts[:profile_index + 1])))
        return ("", "unknown", str(Path(*parts[:profile_index + 1])))

    for name in ("profile", "work"):
        root = evaluation_dir / name
        if not root.is_dir() or root.is_symlink():
            continue
        for current, child_dirs, child_files in os.walk(root, followlinks=False):
            current_path = Path(current)
            child_dirs[:] = sorted(
                directory
                for directory in child_dirs
                if not (current_path / directory).is_symlink()
            )
            for filename in sorted(child_files):
                path = current_path / filename
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                relative_path = str(path.relative_to(evaluation_dir))
                identity = profile_identity(path)
                if name == "work":
                    work_count += 1
                    work_bytes += size
                if identity:
                    workload_uuid, profile_role, profile_root = identity
                    profile_count += 1
                    profile_bytes += size
                    profile_roots.add(profile_root)
                    entry = {
                        "kind": "profile_artifact",
                        "relative_path": relative_path,
                        "path": str(path.resolve()),
                        "size_bytes": size,
                        "profile_root": profile_root,
                        "profile_role": profile_role,
                    }
                    if workload_uuid:
                        entry["workload_uuid"] = workload_uuid
                    if workload_uuid in timeout_workload_uuids:
                        targeted_profile_entries.append(entry)
                    elif len(other_profile_entries) < max_files_per_directory:
                        other_profile_entries.append(entry)
                elif name == "work":
                    work_artifact_count += 1
                    if len(work_entries) < max_files_per_directory:
                        work_entries.append({
                            "kind": "work_artifact",
                            "relative_path": relative_path,
                            "path": str(path.resolve()),
                            "size_bytes": size,
                        })

    profile_entries = targeted_profile_entries + other_profile_entries
    files.extend(profile_entries)
    files.extend(work_entries)
    profile_root = evaluation_dir / "profile"
    work_root = evaluation_dir / "work"
    directories["profile"] = {
        "path": str(profile_root),
        "discovered_roots": sorted(profile_roots),
        "status": (
            "missing"
            if not profile_root.exists()
            else "populated"
            if profile_count
            else "empty"
        ),
        "file_count": profile_count,
        "total_size_bytes": profile_bytes,
        "indexed_file_count": len(profile_entries),
        "omitted_file_count": max(0, profile_count - len(profile_entries)),
        "timeout_workload_uuids": sorted(timeout_workload_uuids),
    }
    directories["work"] = {
        "path": str(work_root),
        "status": (
            "missing" if not work_root.exists() else "empty" if not work_count else "populated"
        ),
        "file_count": work_count,
        "total_size_bytes": work_bytes,
        "work_artifact_file_count": work_artifact_count,
        "indexed_file_count": len(work_entries),
        "omitted_file_count": max(0, work_artifact_count - len(work_entries)),
    }

    return {
        "schema_version": 1,
        "evaluation_dir": str(evaluation_dir),
        "directories": directories,
        "files": files,
    }


def format_diagnostic_artifacts_context(
    index_path: str | Path,
    *,
    timeout_workload: dict[str, Any] | None = None,
    max_bytes: int = 10000,
) -> str:
    """Render a valid, size-bounded artifact listing with timeout evidence first."""
    path = Path(index_path) if index_path else None
    if path is None or not path.is_file():
        return json.dumps(
            {"index_path": str(index_path or ""), "status": "unavailable"},
            ensure_ascii=False,
        )
    try:
        index = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return json.dumps(
            {"index_path": str(path), "status": "unreadable", "error": str(exc)},
            ensure_ascii=False,
        )
    if not isinstance(index, dict):
        return json.dumps(
            {"index_path": str(path), "status": "invalid_index"},
            ensure_ascii=False,
        )

    directories = index.get("directories")
    if not isinstance(directories, dict):
        directories = {}
    entries = index.get("files")
    if not isinstance(entries, list):
        entries = []
    workload_uuid = (
        str(timeout_workload.get("uuid") or "")
        if isinstance(timeout_workload, dict)
        else ""
    )
    candidate_uuids = {
        str(item.get("uuid") or "")
        for item in timeout_workload.get("candidate_workloads", [])
        if isinstance(item, dict) and item.get("uuid")
    } if isinstance(timeout_workload, dict) else set()
    if workload_uuid:
        candidate_uuids.add(workload_uuid)

    def rank(entry: dict[str, Any]) -> tuple[int, str]:
        kind = str(entry.get("kind") or "")
        relative = str(entry.get("relative_path") or "")
        if kind == "evaluator_artifact" and Path(relative).name in {
            "process.json",
            "traces.jsonl",
            "summary.json",
            "failure_manifest.json",
            "candidate_manifest.json",
        }:
            return (0, relative)
        if candidate_uuids and (
            entry.get("workload_uuid") in candidate_uuids
            or any(candidate_uuid in relative for candidate_uuid in candidate_uuids)
        ):
            return (1, relative)
        if kind == "evaluator_artifact":
            return (2, relative)
        if kind == "profile_artifact":
            return (3, relative)
        if kind == "work_artifact":
            return (4, relative)
        return (5, relative)

    candidates = [item for item in entries if isinstance(item, dict)]
    candidates.sort(key=rank)
    rendered = {
        "status": "available",
        "index_path": str(path.resolve()),
        "evaluation_dir": index.get("evaluation_dir", ""),
        "timeout_workload_uuid": workload_uuid,
        "timeout_workload_uuids": sorted(candidate_uuids),
        "directories": directories,
        "files": [],
        "omitted_from_prompt": 0,
        "full_index_note": (
            "Read index_path for the complete indexed file list; "
            "files on disk may exceed the index cap."
        ),
    }

    for entry in candidates:
        compact_entry = {
            key: entry[key]
            for key in (
                "kind",
                "relative_path",
                "path",
                "size_bytes",
                "workload_uuid",
                "profile_role",
                "profile_root",
            )
            if key in entry
        }
        rendered["files"].append(compact_entry)
        rendered["omitted_from_prompt"] = len(candidates) - len(rendered["files"])
        serialized = json.dumps(rendered, ensure_ascii=False, separators=(",", ":"))
        if len(serialized.encode("utf-8")) > max_bytes:
            rendered["files"].pop()
            rendered["omitted_from_prompt"] = len(candidates) - len(rendered["files"])
            break

    serialized = json.dumps(rendered, ensure_ascii=False, indent=2)
    while len(serialized.encode("utf-8")) > max_bytes and rendered["files"]:
        rendered["files"].pop()
        rendered["omitted_from_prompt"] = len(candidates) - len(rendered["files"])
        serialized = json.dumps(rendered, ensure_ascii=False, indent=2)
    if len(serialized.encode("utf-8")) > max_bytes:
        rendered = {
            "status": "available",
            "index_path": str(path.resolve()),
            "evaluation_dir": index.get("evaluation_dir", ""),
            "timeout_workload_uuid": workload_uuid,
            "timeout_workload_uuids": sorted(candidate_uuids),
            "directories": directories,
            "files": [],
            "omitted_from_prompt": len(candidates),
            "full_index_note": (
                "Read index_path for the complete indexed file list; "
                "files on disk may exceed the index cap."
            ),
        }
        serialized = json.dumps(rendered, ensure_ascii=False, separators=(",", ":"))
    return serialized


def _failing_workload_digest(traces: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Compact failing-case digest used by the repair prompt."""
    failing: list[dict[str, Any]] = []
    for idx, trace in enumerate(traces):
        status = kernel_eval.trace_status(trace)
        if status == "PASSED":
            continue
        evaluation = trace.get("evaluation") or {}
        workload = trace.get("workload") or {}
        detail = _workload_input_summary(workload)
        log = str(evaluation.get("log") or evaluation.get("error") or "")
        failing.append({
            "index": idx,
            "uuid": workload.get("uuid") or trace.get("uuid") or trace.get("workload_id", ""),
            "status": status,
            "inputs": detail,
            "correctness": evaluation.get("correctness"),
            "error": log[:300],
        })
    return failing, len(failing)


def _correctness_values(trace: dict[str, Any]) -> dict[str, Any]:
    evaluation = trace.get("evaluation")
    if not isinstance(evaluation, dict):
        return {}
    correctness = evaluation.get("correctness")
    return correctness if isinstance(correctness, dict) else {}


def summarize_traces(
    traces_path: str | Path,
    *,
    operator_name: str = "",
    task_dir: str | Path | None = None,
    summary_path: str | Path | None = None,
) -> dict[str, Any]:
    """Summarize saved traces without treating an unknown workload count as complete."""
    path = Path(traces_path).expanduser().resolve()
    task = Path(task_dir).expanduser().resolve() if task_dir else None
    metrics, _ = kernel_eval.trace_metrics(path, task, mode="full")
    traces = list(kernel_eval.iter_jsonl(path))
    return _workflow_summary(metrics, traces, path, operator_name, summary_path)


def _workflow_summary(
    metrics: dict[str, Any], traces: list[dict[str, Any]], path: Path,
    operator_name: str, summary_path: str | Path | None,
) -> dict[str, Any]:
    ratios = (_correctness_values(trace).get("matched_ratio") for trace in traces)
    result: dict[str, Any] = {
        "operator_name": operator_name,
        "traces_path": str(path),
        "expected_workloads": metrics["expected_workloads"],
        "total_workloads": metrics["total_workloads"],
        "passed_workloads": metrics["passed_workloads"],
        "workload_pass_rate": metrics["workload_pass_rate"],
        "trace_complete": metrics["trace_complete"],
        "operator_pass_rate": float(metrics["operator_passed"]),
        "operator_passed": metrics["operator_passed"],
        "statuses": metrics["statuses"],
        "max_absolute_error": metrics["max_abs"],
        "max_relative_error": metrics["max_rel"],
        "min_matched_ratio": min((r for r in ratios if isinstance(r, (int, float))), default=None),
        "required_matched_ratio": 0.99,
    }
    if summary_path is not None:
        destination = Path(summary_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["summary_path"] = str(destination)
    return result
