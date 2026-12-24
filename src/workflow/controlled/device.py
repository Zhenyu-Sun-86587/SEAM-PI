"""External KernelBench-environment helper. Diagnostics never populate full scores."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import os
import sys
import traceback
from pathlib import Path


def load(directory: Path, name: str):
    return json.loads((directory / name).read_text(encoding="utf-8"))


def build(directory: Path, definition, solution, timeout: int) -> None:
    from npu_kernelbench.builder.ascendc_builder import AscendCBuilder

    AscendCBuilder().build(definition, solution, work_dir=str(directory), compile_timeout=timeout)
    if not (directory / "kernel.so").is_file():
        raise RuntimeError("AscendCBuilder did not produce kernel.so")


def _tensors(value):
    import torch

    if torch.is_tensor(value):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (tuple, list)):
        return [t for x in value for t in _tensors(x)]
    return []


def _clone(value):
    import torch

    if torch.is_tensor(value):
        return value.detach().clone()
    if isinstance(value, dict):
        return {k: _clone(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return type(value)(_clone(v) for v in value)
    return copy.deepcopy(value)


def _input_digest(value) -> str:
    import torch

    def feed(x):
        if torch.is_tensor(x):
            h.update(str((x.dtype, tuple(x.shape), x.stride())).encode())
            # A byte view handles bfloat16 without converting, rounding or sampling.
            cpu = x.detach().cpu().contiguous().reshape(-1).view(torch.uint8)
            try:
                h.update(memoryview(cpu.numpy()))
            except (ImportError, RuntimeError):
                for part in cpu.split(65536):
                    h.update(bytes(part.tolist()))
        elif isinstance(x, (tuple, list, dict)):
            h.update(str((type(x).__name__, len(x))).encode())
            for item in x.items() if isinstance(x, dict) else x:
                feed(item)
        else:
            h.update(repr((type(x).__name__, x)).encode())
        h.update(b"\x00")

    h = hashlib.sha256()
    feed(value)
    return h.hexdigest()


def _shares(left, right) -> bool:
    ptrs = {(t.device, t.untyped_storage().data_ptr()) for t in _tensors(left) if t.numel()}
    return any(
        (t.device, t.untyped_storage().data_ptr()) in ptrs for t in _tensors(right) if t.numel()
    )


def _number(tensor):
    value = float(tensor)
    return value if math.isfinite(value) else str(value)


def error_details(actual, expected) -> list:
    import torch

    details = []
    for i, (got, want) in enumerate(zip(_tensors(actual), _tensors(expected))):
        if got.shape != want.shape or not got.numel():
            details.append(
                {"output": i, "actual_shape": list(got.shape), "expected_shape": list(want.shape)}
            )
            continue
        delta = (got.cpu().double() - want.cpu().double()).abs()
        flat = int(delta.nan_to_num(nan=float("inf"), posinf=float("inf")).argmax())
        coords = []
        for size in reversed(delta.shape):
            coords.append(flat % size)
            flat //= size
        point = tuple(reversed(coords))
        details.append(
            {
                "output": i,
                "coordinate": list(point),
                "actual": _number(got[point]),
                "reference": _number(want[point]),
                "nonfinite": int((~torch.isfinite(delta)).sum()),
            }
        )
    return details


def _observed_device(npu, visible: str) -> int | None:
    """Resolve the runtime's logical device against the launcher's mapping."""
    try:
        index = npu.current_device()
    except (AttributeError, RuntimeError, TypeError):
        return None
    devices = visible.split(",")
    if type(index) is not int or not 0 <= index < len(devices):
        return None
    card = devices[index].strip()
    return int(card) if card.isdecimal() else None


def probe(directory: Path, definition, solution, independent: bool) -> None:
    import torch
    import torch_npu  # noqa: F401
    from npu_kernelbench.cli.config import BenchmarkConfig
    from npu_kernelbench.data.workload import Workload
    from npu_kernelbench.evaluator.default import DefaultEvaluator, _run_reference
    from npu_kernelbench.evaluator.evaluator import BaselineHandle

    if independent:
        from npu_kernelbench.evaluator.generator import gen_inputs
    # A user-supplied config may rely on the runner's default. Record the
    # resolved value from BenchmarkConfig and never invent a seed for full Eval.
    seed = load(directory, "config.json").get("seed")
    config = BenchmarkConfig(
        benchmark_reference=False,
        warmup_runs=0,
        iterations=1,
        npu_id=0,
        npu_ids=[0],
        enable_anti_hack=[],
        solution_source_dir=str(directory / "sources"),
        **({"seed": seed} if seed is not None else {}),
    )
    visible = os.environ.get("ASCEND_RT_VISIBLE_DEVICES", "")
    library = directory / "kernel.so"
    binary = hashlib.sha256(library.read_bytes()).hexdigest()
    torch.ops.load_library(str(library))
    if binary != hashlib.sha256(library.read_bytes()).hexdigest():
        raise ValueError("library changed during load")
    entry = directory / "sources" / solution.get_entry_path()
    spec = importlib.util.spec_from_file_location("controlled_candidate", entry)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, solution.get_entry_symbol())
    evaluator = DefaultEvaluator()
    for line in (directory / "workload.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        workload = Workload.model_validate(json.loads(line))
        provenance = {
            "library_sha256": binary,
            "seed": config.seed,
            "independent_inputs": independent,
            "sync": "blocking" if os.getenv("ASCEND_LAUNCH_BLOCKING") == "1" else "async",
            "device": None,
            "input_source": (
                "KernelBench.gen_inputs" if independent else "KernelBench.build_baseline"
            ),
        }
        stage = "reference"
        try:
            if independent:
                inputs = gen_inputs(definition, workload, "npu:0", config.seed)
                outputs = _run_reference(
                    definition.reference, list(_clone(inputs)), list(definition.outputs)
                )
                baseline = BaselineHandle(
                    definition_name=definition.name,
                    workload_uuid=workload.uuid,
                    device="npu:0",
                    inputs=list(inputs),
                    outputs=outputs,
                )
            else:
                baseline = evaluator.build_baseline(definition, workload, "npu:0", config)
            torch.npu.synchronize()
            provenance["device"] = _observed_device(torch.npu, visible)
            provenance["input_sha256"] = _input_digest(baseline.inputs)
            provenance["input_risk"] = _shares(baseline.inputs, baseline.outputs)
            if independent and provenance["input_risk"]:
                raise ValueError("independent reference shares candidate storage")
            expected = [t.detach().cpu().clone() for t in _tensors(baseline.outputs)]
            captured = []

            def observe(*args, **kwargs):
                result = fn(*args, **kwargs)
                if not captured:
                    captured.append(result)
                return result

            stage = "candidate"
            trace = evaluator.evaluate(definition, workload, observe, baseline, config)
            torch.npu.synchronize()
            if _observed_device(torch.npu, visible) != provenance["device"]:
                provenance["device"] = None
            ev = trace.evaluation
            status = str(getattr(ev.status, "value", ev.status))
            if status == "PASSED" and not captured:
                raise ValueError("evaluator reported a pass without running the candidate")
            provenance["input_risk"] |= (
                _shares(captured, baseline.inputs)
                or _input_digest(baseline.inputs) != provenance["input_sha256"]
            )
            evaluation = {"status": status, "log": str(ev.log or "")}
            if status == "INCORRECT_NUMERICAL":
                evaluation["error_details"] = error_details(captured, expected)
        except Exception:
            evaluation = {
                "status": "RUNTIME_ERROR",
                "stage": stage,
                "log": traceback.format_exc()[-3000:],
            }
        row = {
            "workload": {"uuid": workload.uuid},
            "evaluation": evaluation,
            "provenance": provenance,
        }
        with (directory / "traces.jsonl").open("a", encoding="utf-8") as stream:
            print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=stream)


def main():
    from npu_kernelbench.data.definition import Definition
    from npu_kernelbench.data.solution import Solution

    operation, folder, timeout = sys.argv[1:]
    directory = Path(folder)
    solution = Solution.model_validate(load(directory, "solution.json"))
    definition = Definition.model_validate(load(directory, "definition.json"))
    if operation == "build":
        build(directory, definition, solution, int(timeout))
    elif operation in {"probe", "independent"}:
        probe(directory, definition, solution, operation == "independent")
    else:
        raise ValueError("unknown diagnostic operation")


if __name__ == "__main__":
    try:
        main()
    except ImportError as exc:
        print(f"Unsupported diagnostic API: {exc}", file=sys.stderr)
        sys.exit(78)
