"""External KernelBench-environment helper. Diagnostics never populate full scores."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import os
import shutil
import sys
import traceback
from pathlib import Path


def load(directory: Path, name: str):
    return json.loads((directory / name).read_text(encoding="utf-8"))


class UnsupportedDiagnostic(RuntimeError):
    """The builder or evaluator does not expose a required diagnostic artifact."""


def _stage_library(directory: Path, output) -> None:
    """Normalize alternate builder layouts only when the output is unambiguous."""
    target = directory / "kernel.so"
    if target.exists() or target.is_symlink():
        library = target
    elif isinstance(output, (str, os.PathLike)) and Path(output).suffix == ".so":
        library = directory / output
    else:
        candidates = [
            path for path in directory.rglob("*.so")
            if path.relative_to(directory).parts[0] not in {"runtime", "sources"}
        ]
        if len(candidates) != 1:
            raise UnsupportedDiagnostic(
                f"Expected one diagnostic library, found {len(candidates)}"
            )
        library = candidates[0]
    if (not library.is_relative_to(directory) or library.resolve() != library
            or library.relative_to(directory).parts[0] in {"runtime", "sources"}
            or not library.is_file()):
        raise ValueError("Builder output must be a regular file in the build directory")
    if library != target:
        with library.open("rb") as source, target.open("xb") as dest:
            shutil.copyfileobj(source, dest)


def build(directory: Path, definition, solution, timeout: int) -> None:
    from npu_kernelbench.builder.ascendc_builder import AscendCBuilder

    directory = directory.resolve(strict=True)
    output = AscendCBuilder().build(
        definition, solution, work_dir=str(directory), compile_timeout=timeout
    )
    _stage_library(directory, output)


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
    # A single memo keeps repeated arguments and tensor views aliased *within*
    # the reference copy. PyTorch only deep-copies leaf tensors directly.
    memo = {}
    for tensor in _tensors(value):
        if not tensor.is_leaf and id(tensor) not in memo:
            leaf = tensor.detach().requires_grad_(tensor.requires_grad)
            memo[id(tensor)] = copy.deepcopy(leaf, memo)
    return copy.deepcopy(value, memo)


def _tensor_samples(tensor) -> list:
    t = tensor.detach()
    n = t.numel()
    if n == 0:
        return []
    if n <= 64:
        sample = t.reshape(-1)
    else:
        mid = n // 2
        indices = [*range(8), mid - 2, mid - 1, mid, mid + 1, n - 4, n - 3, n - 2, n - 1]
        if t.is_contiguous():
            sample = t.reshape(-1)[indices]
        else:
            shape = t.shape
            vals = []
            for flat_idx in indices:
                coords = []
                rem = flat_idx
                for dim in reversed(shape):
                    coords.append(rem % dim)
                    rem //= dim
                coords.reverse()
                vals.append(t[tuple(coords)])
            import torch
            sample = torch.stack(vals)
    cpu = sample.cpu()
    if cpu.is_floating_point():
        return [repr(v) for v in cpu.float().tolist()]
    return cpu.tolist()


def _input_fingerprint(value) -> str:
    import torch

    def encode(x):
        if torch.is_tensor(x):
            return ["tensor", str(x.dtype), list(x.shape), list(x.stride()), _tensor_samples(x)]
        if isinstance(x, dict):
            return ["dict", [[encode(k), encode(v)] for k, v in x.items()]]
        if isinstance(x, (tuple, list)):
            return [type(x).__name__, [encode(item) for item in x]]
        return [type(x).__name__, repr(x)]

    raw = json.dumps(encode(value), separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def _input_state(value) -> tuple[str, tuple[int, ...]]:
    # Version counters catch writes through views outside the sample. They are
    # local to a tensor and must never enter cross-run fingerprint comparisons.
    versions = tuple(t._version for t in _tensors(value) if not t.is_inference())
    return _input_fingerprint(value), versions


def _library_id(directory: Path, library: Path) -> str:
    marker = directory / "build_id.txt"
    if marker.is_file():
        text = marker.read_text(encoding="utf-8").strip()
        if text:
            return text
    stat = library.stat()
    return f"{library.name}:{stat.st_size}:{stat.st_mtime_ns}"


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
        actual_cpu = got.detach().cpu()
        expected_cpu = want.detach().cpu()
        delta = (actual_cpu.double() - expected_cpu.double()).abs()
        # A single worst value cannot distinguish an isolated deviation from
        # an entire missing region. Only describe outputs the evaluator rejected.
        # These exact comparisons never enter its tolerance or scoring logic.
        unequal = actual_cpu.ne(expected_cpu).reshape(-1)
        chunks = torch.tensor_split(unequal, min(4, unequal.numel()))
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
                "actual": _number(actual_cpu[point]),
                "reference": _number(expected_cpu[point]),
                "nonfinite": int((~torch.isfinite(delta)).sum()),
                "numel": unequal.numel(),
                "exact_unequal_by_flat_chunk": [int(part.count_nonzero()) for part in chunks],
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


def validate_markers(markers) -> None:
    if not isinstance(markers, list) or not markers:
        raise ValueError("oracle markers must be a nonempty list")
    for marker in markers:
        if not isinstance(marker, dict) or set(marker) - {"input", "value", "axis"}:
            raise ValueError("invalid oracle marker fields")
        name, value = marker.get("input"), marker.get("value")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("oracle marker input must be a name or index string")
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"oracle marker {name!r} requires a finite numeric value")
        if "axis" in marker and (type(marker["axis"]) is not int or marker["axis"] < 0):
            raise ValueError(f"oracle marker {name!r} requires a nonnegative integer axis")


def _apply_markers(inputs, definition, markers) -> None:
    import torch

    if not isinstance(inputs, (dict, list, tuple)):
        raise ValueError("oracle markers require named or positional inputs")
    # The definition fixes positional order even for reordered keyword inputs.
    named = isinstance(inputs, dict)
    names = list(getattr(definition, "inputs", None) or (inputs if named else []))
    targets = {}
    for marker in markers:
        name, value, axis = marker["input"], marker["value"], marker.get("axis")
        try:
            if name.isdecimal():
                key = names[int(name)] if named else int(name)
            else:
                key = name if named else names.index(name)
            tensor = inputs[key]
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"unknown oracle marker input {name!r}") from exc
        if key in targets:
            raise ValueError(f"duplicate oracle marker for input {name!r}")
        if not torch.is_tensor(tensor) or not tensor.is_floating_point() or not tensor.numel():
            raise ValueError(f"oracle marker {name!r} needs a nonempty floating-point tensor")
        if axis is not None and axis >= tensor.ndim:
            raise ValueError(
                f"oracle marker {name!r} axis {axis} out of range for rank {tensor.ndim}"
            )
        limit = torch.finfo(tensor.dtype).max
        if value < -limit or value + (tensor.shape[axis] - 1 if axis is not None else 0) > limit:
            raise ValueError(f"oracle marker {name!r} exceeds the range of {tensor.dtype}")
        others = inputs.items() if named else enumerate(inputs)
        if _shares(tensor, [x for k, x in others if k != key]):
            raise ValueError(f"oracle marker {name!r} shares storage with another input")
        targets[key] = (tensor, value, axis)

    with torch.inference_mode():
        for tensor, value, axis in targets.values():
            if axis is None:
                tensor.fill_(float(value))
            else:
                shape = [1] * tensor.ndim
                shape[axis] = tensor.shape[axis]
                # Compute only the 1-D ramp on CPU before rounding to the input dtype.
                ramp = torch.arange(shape[axis], dtype=torch.float64, device="cpu") + float(value)
                tensor.copy_(ramp.to(tensor.dtype).to(tensor.device).reshape(shape))


def _baseline(evaluator, definition, workload, device, config, independent, markers=None):
    """Let KernelBench prepare the exact case and construct its native handle.

    The reference can write in place. Copying the handle after build_baseline
    would then give the candidate already-modified inputs. Intercept only the
    reference call in this single-trial subprocess, before any such write.
    """
    api = importlib.import_module("npu_kernelbench.evaluator.default")
    reference = getattr(api, "_run_reference", None)
    initial = None

    def observe_reference(*args, **kwargs):
        nonlocal initial
        inputs = kwargs["inputs"] if "inputs" in kwargs else args[1]
        if markers is not None:
            _apply_markers(inputs, definition, markers)
        initial = _input_state(inputs)
        if independent:
            # Preserve positional lists, named inputs, optional values and any
            # additional evaluator arguments (e.g. device and output names).
            if "inputs" in kwargs:
                kwargs["inputs"] = _clone(inputs)
            else:
                args = (args[0], _clone(inputs), *args[2:])
        return reference(*args, **kwargs)

    if reference is not None:
        api._run_reference = observe_reference
    try:
        baseline = evaluator.build_baseline(definition, workload, device, config)
    finally:
        if reference is not None:
            api._run_reference = reference
    if independent and initial is None:
        raise ValueError("KernelBench did not expose reference inputs for independent replay")
    return baseline, initial


def probe(directory: Path, definition, solution, independent: bool, markers=None) -> None:
    import torch
    import torch_npu  # noqa: F401
    from npu_kernelbench.cli.config import BenchmarkConfig
    from npu_kernelbench.data.workload import Workload
    from npu_kernelbench.evaluator.default import DefaultEvaluator

    # A user-supplied config may rely on the runner's default. Record the
    # resolved value from BenchmarkConfig and never invent a seed for full Eval.
    seed = load(directory, "config.json").get("seed")
    config = BenchmarkConfig(
        benchmark_reference=False,
        warmup_runs=0,
        iterations=1,
        npu_id=0,
        npu_ids=[0],
        work_dir=str(directory),
        enable_anti_hack=[],
        solution_source_dir=str(directory / "sources"),
        **({"seed": seed} if seed is not None else {}),
    )
    visible = os.environ.get("ASCEND_RT_VISIBLE_DEVICES", "")
    library = directory / "kernel.so"
    lib_id = _library_id(directory, library)
    torch.ops.load_library(str(library))
    entry = directory / "sources" / solution.get_entry_path()
    spec = importlib.util.spec_from_file_location("controlled_candidate", entry)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, solution.get_entry_symbol())
    evaluator = DefaultEvaluator()
    indices = load(directory, "case_indices.json") if hasattr(config, "case_index") else {}

    def checkpoint(uuid: str, phase: str) -> None:
        # Leave a diagnostic boundary even if the process dies before the
        # first trace. Do not add synchronization or time the operator here.
        if directory.name.startswith("fast-"):
            tmp = directory / "progress.tmp"
            tmp.write_text(json.dumps({"uuid": uuid, "phase": phase}), encoding="utf-8")
            tmp.replace(directory / "progress.json")

    for line in (directory / "workload.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        workload = Workload.model_validate(json.loads(line))
        if indices:
            config.case_index = indices[workload.uuid]
        provenance = {
            "library_id": lib_id,
            "seed": config.seed,
            "independent_inputs": independent,
            "sync": "blocking" if os.getenv("ASCEND_LAUNCH_BLOCKING") == "1" else "async",
            "device": None,
            "input_source": "KernelBench.build_baseline",
        }
        if markers:
            provenance["input_source"] = "KernelBench.build_baseline+oracle_markers"
            provenance["markers"] = markers
        stage = "reference"
        checkpoint(workload.uuid, "reference")
        try:
            baseline, initial = _baseline(
                evaluator, definition, workload, "npu:0", config, independent, markers
            )
            torch.npu.synchronize()
            provenance["device"] = _observed_device(torch.npu, visible)
            actual = _input_state(baseline.inputs)
            initial = initial or actual
            provenance["input_fingerprint"] = initial[0]
            provenance["input_risk"] = (
                actual != initial or _shares(baseline.inputs, baseline.outputs)
            )
            if independent and provenance["input_risk"]:
                raise ValueError("independent reference changed or shares candidate inputs")
            expected = [t.detach().cpu().clone() for t in _tensors(baseline.outputs)]
            captured = []

            def observe(*args, **kwargs):
                result = fn(*args, **kwargs)
                if not captured:
                    captured.append(result)
                return result

            stage = "candidate"
            checkpoint(workload.uuid, "evaluation")
            trace = evaluator.evaluate(definition, workload, observe, baseline, config)
            checkpoint(workload.uuid, "synchronize")
            torch.npu.synchronize()
            checkpoint(workload.uuid, "postcheck")
            if _observed_device(torch.npu, visible) != provenance["device"]:
                provenance["device"] = None
            ev = trace.evaluation
            status = str(getattr(ev.status, "value", ev.status))
            if status == "PASSED" and not captured:
                raise ValueError("evaluator reported a pass without running the candidate")
            provenance["input_risk"] |= (
                _shares(captured, baseline.inputs)
                or _input_state(baseline.inputs) != actual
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
        checkpoint(workload.uuid, "recorded")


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
    elif operation == "oracle_probe":
        markers = load(directory, "markers.json")
        probe(directory, definition, solution, independent=True, markers=markers)
    else:
        raise ValueError("unknown diagnostic operation")


if __name__ == "__main__":
    try:
        main()
    except (ImportError, UnsupportedDiagnostic) as exc:
        print(f"Unsupported diagnostic API: {exc}", file=sys.stderr)
        sys.exit(78)
