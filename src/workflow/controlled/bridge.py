"""Controlled-only Python operations. The host supplies the action and frozen version."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import time
from pathlib import Path
from uuid import UUID, uuid4

from eval.npu_pool import (
    acquire_npu, is_auto_device, mark_card_cooldown, parse_cards, run_with_pg_timeout,
)
from workflow.operator_benchmark import _prepare_evaluation_runtime, evaluate_and_summarize_operator

from .artifacts import (
    clean_rebuild, copy_task, freeze, publish, read, rollback, save, version_dir,
)
from .context import changed_branches, select_cases
from .device import validate_markers
from .evidence import compile_error, make_record
from .knowledge import lookup
from .scaffold import create_scaffold


def _stage(frozen: Path, directory: Path) -> None:
    copy_task(frozen, directory)
    shutil.copyfile(frozen / "solution.json", directory / "solution.json")
    for source in read(directory / "solution.json")["sources"]:
        path = directory / "sources" / source["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source["content"], encoding="utf-8")


def _device_process(kb: Path, directory: Path, runtime: Path, action: str,
                    timeout: int, overrides: dict) -> tuple[int, float]:
    cmd = ["uv", "run", "python", str(Path(__file__).with_name("device.py")), action,
           str(directory), str(timeout)]
    start = time.monotonic()
    # Use the same P1.5 toolchain configuration as full Eval. Each build and
    # trial gets its own writable staging, temporary and compiler cache paths.
    _, env = _prepare_evaluation_runtime(directory, runtime)
    env.update(overrides)
    save(directory / "command.json", {"cmd": cmd, "cwd": str(kb), "env": env})
    code, stdout, stderr, _ = run_with_pg_timeout(
        cmd, cwd=kb, env={**os.environ, **env}, timeout=timeout
    )
    (directory / "stdout.log").write_text(stdout, encoding="utf-8")
    (directory / "stderr.log").write_text(stderr, encoding="utf-8")
    return code, time.monotonic() - start


def compile_candidate(root: Path, kb: Path, runtime: Path, version: dict, timeout: int) -> dict:
    frozen = version_dir(root, version)
    directory = root / "builds" / version["id"]
    _stage(frozen, directory)
    code, elapsed = _device_process(kb, directory, runtime, "build", timeout, {"VERBOSE": "1"})
    lib = directory / "kernel.so"
    built = code == 0 and lib.is_file()
    build_id = None
    if built:
        stat = lib.stat()
        build_id = f"{version['id']}:{stat.st_size}:{stat.st_mtime_ns}"
        (directory / "build_id.txt").write_text(build_id, encoding="utf-8")
    logs = [directory / "stderr.log", directory / "stdout.log"]
    logs.extend(
        path for path in directory.rglob("*.log") if path not in logs and not path.is_symlink()
    )
    log = "\n".join(path.read_text(errors="replace") for path in logs)
    record = {
        "mode": "compile",
        "kind": "compile",
        "id": f"compile-{version['id']}",
        "run_id": version["run_id"],
        "version_id": version["id"],
        "candidate_sha256": version["candidate_sha256"],
        "duration_s": elapsed,
        "exit_code": code,
        "status": (
            "completed"
            if built
            else "unsupported" if code in (0, 78) else "failure"
        ),
        "build_id": build_id,
        "diagnostic": (
            compile_error(log, frozen / "solution.json", read(root / "index.json"))
            if code
            else None
        ),
        "artifacts": {
            str(p.relative_to(directory)): str(p) for p in [*logs, directory / "command.json"]
        },
    }
    save(directory / "observation.json", record)
    return record


def _device() -> str:
    return (
        os.getenv("SEAM_ASCEND_DEVICE")
        or os.getenv("ASCEND_RT_VISIBLE_DEVICES", "").split(",")[0]
        or "0"
    )


def _lease(kind: str, owner: str, required_device: int | None = None):
    # Both probes and full runs acquire here, so queue time is measured at
    # the same boundary. Pass the resulting numeric ID to the evaluator.
    device = _device()
    cards = None if is_auto_device(device) else [int(device)]
    if required_device is not None:
        if type(required_device) is not int or required_device not in (cards or parse_cards()):
            raise ValueError(
                f"recorded device {required_device} is outside the configured NPU pool"
            )
        cards = [required_device]
    return acquire_npu(cards=cards, kind=kind, owner=f"controlled:{owner}")


@contextlib.contextmanager
def _timed_lease(root: Path, kind: str, owner: str, *args, notify: bool = False):
    start = time.monotonic()
    acquired = device = None
    try:
        # FD 3 belongs to the private host bridge, never to the candidate
        # subprocess. Only the controller can request the two lease markers.
        if notify:
            os.write(3, b"W")
        with _lease(kind, owner, *args) as device:
            acquired = time.monotonic()
            if notify:
                os.write(3, b"A")
            yield device
    finally:
        end = time.monotonic()
        entry = {"action": owner, "device": device, "ended_at": time.time(),
                 "wait_ms": round(((acquired or end) - start) * 1000),
                 "hold_ms": round((end - acquired) * 1000) if acquired else None}
        with (root / "leases.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")


def run_probes(root: Path, kb: Path, runtime: Path, version: dict, kind: str, params: dict) -> dict:
    card = read(root / "card.json")
    frozen = version_dir(root, version)
    built = root / "builds" / version["id"]
    if not (built / "observation.json").exists():
        return {"unsupported": "no diagnostic build", "records": []}
    build = read(built / "observation.json")
    if build["status"] != "completed":
        return {"unsupported": "diagnostic build unavailable", "records": []}
    if not (built / "kernel.so").is_file():
        return {"unsupported": "diagnostic library missing", "records": []}
    selection = None
    if kind == "fast":
        inferred = changed_branches(card, (frozen / "changes.diff").read_text(encoding="utf-8"))
        selection = select_cases(
            card, [*params["branches"], *inferred], params["failures"], params["passed"]
        )
        selection["inferred"] = inferred
        trials = [{"uuids": selection["selected"], "sync": "async"}]
    elif kind == "independent":
        trials = [{"uuids": card["order"], "sync": "async", "independent": True}]
        if params.get("with_baseline"):
            trials.insert(0, {"uuids": card["order"], "sync": "async"})
    else:
        trials = params.get("trials")
    # Check the entire request before reserving a card or starting any trial.
    if not isinstance(trials, list) or not trials:
        raise ValueError("expected nonempty probe trials")
    for trial in trials:
        keys = trial.get("uuids") if isinstance(trial, dict) else None
        if (not isinstance(keys, list) or not keys
                or any(not isinstance(key, str) or key not in card["cases"] for key in keys)
                or len(set(keys)) != len(keys)):
            raise ValueError("invalid probe UUIDs")
        if trial.get("sync") not in ("blocking", "async"):
            raise ValueError("invalid synchronization mode")
        if kind == "oracle_probe":
            if trial.get("independent") is not True:
                raise ValueError("oracle_probe requires independent inputs")
            if set(trial) - {"uuids", "sync", "independent", "markers"}:
                raise ValueError("unknown oracle_probe trial field")
            if "markers" in trial:
                validate_markers(trial["markers"])
                if len(keys) != 1:
                    raise ValueError("oracle markers require a single UUID")
        elif "markers" in trial:
            raise ValueError("input markers are only supported by oracle_probe")
    records = []
    # Some KernelBench versions select input distributions by the original
    # case index. Filtering or reordering diagnostic trials must not change it.
    indices = {key: i for i, key in enumerate(card["order"])}
    # A comparison owns a single device for all of its sequential subprocesses.
    with _timed_lease(root, "fast", kind, params.get("required_device"),
                      notify=params.get("lease_events", False)) as device:
        for trial in trials:
            keys = trial["uuids"]
            trial_kind = (
                "input_baseline" if kind == "independent" and not trial.get("independent") else kind
            )
            # Fast probes may time out before the bridge returns a directory.
            attempt = UUID(params["attempt"]) if kind == "fast" and "attempt" in params else uuid4()
            directory = root / "probes" / f"{trial_kind}-{attempt.hex}"
            _stage(frozen, directory)
            shutil.copyfile(built / "kernel.so", directory / "kernel.so")
            if (built / "build_id.txt").is_file():
                shutil.copyfile(built / "build_id.txt", directory / "build_id.txt")
            workloads = [card["cases"][key]["original"] for key in keys]
            save(directory / "case_indices.json", {key: indices[key] for key in keys})
            (directory / "workload.jsonl").write_text(
                "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in workloads),
                encoding="utf-8",
            )
            action = "independent" if trial.get("independent") else "probe"
            if trial.get("markers"):
                save(directory / "markers.json", trial["markers"])
                action = "oracle_probe"
            code, elapsed = _device_process(kb, directory, runtime, action, params["timeout"], {
                "ASCEND_RT_VISIBLE_DEVICES": str(device),
                "ASCEND_LAUNCH_BLOCKING": "1" if trial["sync"] == "blocking" else "0",
            })
            feedback = {
                "exit_code": code,
                "duration_s": elapsed,
                "kind": "probe",
                "device": device,
                "markers": trial.get("markers"),
                "status": "completed" if code == 0 else "unsupported" if code == 78 else "failure",
            }
            record = make_record(
                root,
                version,
                directory,
                trial_kind,
                keys,
                feedback,
                sync=trial["sync"],
                selection=selection,
            )
            records.append(record)
            if code:
                break
    return {"records": records, "selection": selection}


def full_eval(root: Path, task: Path, kb: Path, version: dict, kind: str, params: dict,
              constraints: str, runtime: Path) -> dict:
    task_copy = root / "suites" / uuid4().hex
    if kind == "verify":
        clean_rebuild(root, task, version["run_id"], version, task_copy, constraints)
    else:
        copy_task(version_dir(root, version), task_copy)
        shutil.copyfile(version_dir(root, version) / "solution.json", task_copy / "solution.json")
    env_file = task_copy / "suite.env"
    env_file.write_text(runtime.read_text() + "\nASCEND_LAUNCH_BLOCKING=0\n", encoding="utf-8")
    with _timed_lease(root, "full", kind, notify=params.get("lease_events", False)) as device:
        result = evaluate_and_summarize_operator(
            task_copy, task_copy / "solution.json", kb, root, iteration=kind + "-" + version["id"],
            timeout=params["timeout"], runtime_env_file=env_file, leased_device=device,
        )
        # kernel_eval sees a fixed ID, so preserve its automatic cooldown here.
        if is_auto_device(_device()) and result.get("evaluation_scope") == "environment":
            mark_card_cooldown(device, seconds=120, reason="kernel_eval_env_fault")
    folder = Path(result["evaluation_dir"])
    if result.get("evaluated_solution_sha256") != version["candidate_sha256"]:
        raise ValueError("evaluation inputs no longer match the frozen version")
    feedback = read(folder / "feedback.json")
    expected = read(root / "card.json")["order"]
    return make_record(root, version, folder, kind, expected, feedback, sync="async")


def controlled(request: dict) -> dict:
    execution = request["execution"]
    run_id = execution["runId"]
    task = Path(execution["workspace"])
    root = Path(request["output_dir"]) / "controlled"
    context = execution["scope"]["context"]
    params = execution["input"]
    action = request["operation"]
    constraints = context.get("OPERATOR_CONSTRAINTS", "")
    if action == "scaffold":
        return create_scaffold(task, read(root / "card.json"), context["TARGET_SOC"])
    if action == "lookup":
        return lookup(read(root / "index.json"), params["mode"], params["query"])
    if action == "pack":
        return freeze(root, task, run_id, constraints, params.get("previous"))
    version = params["version"]
    if version["run_id"] != run_id:
        raise ValueError("snapshot from another run")
    if action == "rollback":
        return rollback(root, task, run_id, version)
    if action == "publish":
        return publish(root, task, run_id, version)
    kb = Path(context["KERNELBENCH_ROOT"])
    runtime = Path(
        execution["scope"]["state"]["phase_1_5_operator_runtime_configure"]["environment_file"]
    )
    if action == "compile":
        return compile_candidate(root, kb, runtime, version, params["timeout"])
    if action in {
        "fast",
        "baseline",
        "diagnose",
        "independent",
        "oracle_probe",
        "compare",
        "replay",
        "regression",
    }:
        return run_probes(root, kb, runtime, version, action, params)
    if action in {"full", "verify"}:
        return full_eval(root, task, kb, version, action, params, constraints, runtime)
    raise ValueError(f"unknown Controlled operation: {action}")
