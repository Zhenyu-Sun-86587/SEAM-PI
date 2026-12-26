"""Deterministic task preparation and branch-aware diagnostic selection."""
from __future__ import annotations

import ast
import configparser
import json
import math
import operator
import os
import platform
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.operator_constraints import load_operator_constraints
from eval.task_config import ensure_task_config
from scripts import query_kb
from workflow.operator_benchmark import detect_operator_runtime

from .artifacts import PUBLIC, read, save
from .knowledge import collect_knowledge, pin_index, pin_type_checks

_FAMILIES = {
    "bmm": "Matmul", "matmul": "Matmul", "mm": "Matmul", "addmm": "Matmul",
    "linear": "Matmul", "sum": "ReduceSum", "mean": "ReduceMean", "amax": "ReduceMax",
    "max": "ReduceMax", "min": "ReduceMin", "softmax": "SoftMax", "gelu": "Gelu",
    "layer_norm": "LayerNorm", "group_norm": "GroupNorm", "rms_norm": "RmsNorm",
    "abs": "Abs", "add": "Add", "mul": "Mul", "sub": "Sub", "div": "Div", "exp": "Exp",
    "sqrt": "Sqrt", "rsqrt": "Rsqrt", "pow": "Power", "sin": "Sin", "cos": "Cos",
    "relu": "Relu", "silu": "Silu", "sigmoid": "Sigmoid", "tanh": "Tanh", "round": "Cast",
    "topk": "TopK", "sort": "Sort", "argsort": "Sort", "where": "Select",
    "gather": "Gather", "index_select": "Gather", "scatter_add": "Scatter",
    "index_put_": "Scatter", "scatter_": "Scatter", "cumsum": "CumSum", "cat": "Concat",
    "maximum": "Max", "minimum": "Min", "permute": "Transpose", "expand": "Broadcast",
    "Conv2d": "Conv2dParams", "Conv3d": "Conv3DTiling", "npu_dynamic_quant": "AscendQuant",
}


def _operations(reference: str) -> list[str]:
    """Extract retrieval hints from run, not input generation or the benchmark title."""
    try:
        tree = ast.parse(reference)
        run = next((fn for fn in tree.body
                    if isinstance(fn, ast.FunctionDef) and fn.name == "run"), tree)
        names = [node.func.attr for node in ast.walk(run)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)]
        if any(isinstance(node, ast.MatMult) for node in ast.walk(run)):
            names.append("matmul")
    except SyntaxError:
        names = re.findall(r"torch\.(\w+)\(", reference)
    return list(dict.fromkeys(_FAMILIES[n] for n in names if n in _FAMILIES))


def _matrix_operands(reference: str) -> tuple | None:
    """Recognize a direct public matrix product without guessing from the task title."""
    try:
        tree = ast.parse(reference)
    except SyntaxError:
        return None
    runs = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run"]
    if len(runs) != 1:
        return None
    body = [
        n
        for n in runs[0].body
        if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))
    ]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return None
    product = body[0].value
    if isinstance(product, ast.BinOp) and isinstance(product.op, ast.MatMult):
        op, args = "matmul", [product.left, product.right]
    elif (
        isinstance(product, ast.Call)
        and ast.unparse(product.func) in {"torch.bmm", "torch.mm", "torch.matmul"}
        and len(product.args) == 2
        and not product.keywords
    ):
        op, args = product.func.attr, product.args
    else:
        return None
    operands = []
    for arg in args:
        transpose = isinstance(arg, ast.Attribute) and arg.attr == "T"
        name = arg.value if transpose else arg
        if not isinstance(name, ast.Name):
            return None
        operands.append((name.id, transpose))
    return op, operands


def _matrix_dimensions(inputs: dict, matrix: tuple) -> dict:
    op, operands = matrix
    dimensions = []
    for name, transpose in operands:
        shape = inputs.get(name, {}).get("shape")
        if (
            not isinstance(shape, list)
            or len(shape) not in {2, 3}
            or not all(type(s) is int for s in shape)
        ):
            return {}
        if ((transpose or op == "mm") and len(shape) != 2) or (op == "bmm" and len(shape) != 3):
            return {}
        dims = [(value, f"{name}.{i}") for i, value in enumerate(shape)]
        dimensions.append(dims[::-1] if transpose else dims)
    a, b = dimensions
    if len(a) != len(b) or a[-1][0] != b[-2][0]:
        return {}
    sources = {"M": [a[-2]], "K": [a[-1], b[-2]], "N": [b[-1]]}
    if len(a) == 3 and a[0][0] == b[0][0]:
        sources["B"] = [a[0], b[0]]
    return {
        "derived_axes": {axis: values[0][0] for axis, values in sources.items()},
        "axis_sources": {axis: [path for _, path in values] for axis, values in sources.items()},
    }


def _case(definition: dict, row: dict, matrix: tuple | None = None) -> dict:
    axes = row.get("axes") or {}
    inputs = {}
    supplied = row.get("inputs") or {}
    for name, spec in (definition.get("inputs") or {}).items():
        if isinstance(spec, dict):
            inputs[name] = dict(spec)
            if (name not in supplied and spec.get("shape") is None and spec.get("dtype") is None
                    and "type" not in spec and "value" not in spec):
                inputs[name].update(omitted=True, value=None)
    for name, spec in supplied.items():
        override = spec if isinstance(spec, dict) else {"value": spec}
        # A null RandomInput override inherits the public definition's dtype or shape.
        inputs.setdefault(name, {}).update(
            (k, v) for k, v in override.items() if v is not None or k not in {"dtype", "shape"}
        )
    for spec in inputs.values():
        if isinstance(spec.get("shape"), list):
            spec["shape"] = [axes.get(d, d) if isinstance(d, str) else d for d in spec["shape"]]
    return {
        "axes": axes, "inputs": inputs,
        **(_matrix_dimensions(inputs, matrix) if matrix else {}),
        "tolerance": row.get("tolerance", definition.get("tolerance")),
        "original": row,
    }


def _profile(cases: dict) -> dict:
    """Keep dtype/rank combinations intact; per-axis extrema need not co-occur."""
    axes = defaultdict(list)
    groups = defaultdict(list)
    omitted = Counter()
    tolerances = Counter()
    for uuid, case in cases.items():
        tolerances[json.dumps(case["tolerance"], sort_keys=True)] += 1
        for axis, value in {**case.get("derived_axes", {}), **case["axes"]}.items():
            if type(value) in (int, float):
                axes[axis].append(value)
        for name, spec in case["inputs"].items():
            if spec.get("omitted"):
                omitted[name] += 1
                continue
            kind = spec.get("type") or ("scalar" if "value" in spec else "tensor")
            shape = spec.get("shape")
            rank = len(shape) if isinstance(shape, list) else None
            layout = spec.get("layout") or spec.get("format")
            groups[name, kind, spec.get("dtype"), rank, layout].append((uuid, spec))

    inputs = defaultdict(list)
    widths = {"float32": 4, "float16": 2, "bfloat16": 2, "int64": 8, "int32": 4, "int8": 1,
              "bool": 1}
    for (name, kind, dtype, rank, layout), rows in groups.items():
        group = {"type": kind, "count": len(rows), "example": rows[0][0]}
        if dtype:
            group["dtype"] = dtype
        if layout:
            group["layout"] = layout
        if rank is not None:
            group["rank"] = rank
            shapes = [s["shape"] for _, s in rows]
            if all(type(d) is int for shape in shapes for d in shape):
                group["dimension_ranges"] = [[min(d), max(d)] for d in zip(*shapes)]
                sizes = [math.prod(shape) for shape in shapes]
                group["numel"] = [min(sizes), max(sizes)]
                group["boundary_uuids"] = [rows[sizes.index(n)][0] for n in group["numel"]]
                if rank and dtype in widths:
                    group["last_dim_not_32B"] = sum(
                        shape[-1] * widths[dtype] % 32 != 0 for shape in shapes
                    )
        if kind == "scalar":
            values = list(dict.fromkeys(json.dumps(s["value"]) for _, s in rows))
            group.update(distinct=len(values), values=[json.loads(v) for v in values[:8]])
            numbers = [s["value"] for _, s in rows if type(s["value"]) in (int, float)]
            if len(numbers) == len(rows):
                group["value_range"] = [min(numbers), max(numbers)]
        if kind == "tensor_list":
            group["list_lengths"] = sorted({len(s["shapes"]) for _, s in rows})
        inputs[name].append(group)
    return {
        "workloads": len(cases), "inputs": dict(inputs), "omitted": dict(omitted),
        "axis_ranges": {k: [min(v), max(v)] for k, v in axes.items()},
        "tolerances": [{"override": json.loads(k), "count": n} for k, n in tolerances.items()],
    }


def task_card(task: Path, definition: dict, constraints: str) -> dict:
    rows = [
        json.loads(line)
        for line in (task / "workload.jsonl").read_text().splitlines()
        if line.strip()
    ]
    cases: dict = {}
    matrix = _matrix_operands(definition["reference"])
    for row in rows:
        key = row.get("uuid")
        if not isinstance(key, str) or not key.strip() or key in cases:
            raise ValueError("Controlled requires one unique nonempty uuid per workload")
        cases[key] = _case(definition, row, matrix)
    if not cases:
        raise ValueError("empty workload")
    inputs = [spec for case in cases.values() for spec in case["inputs"].values()]
    config = read(task / "config.json")
    return {
        # JavaScript object keys can reorder numeric-looking UUIDs.
        "name": definition["name"], "definition": definition, "cases": cases, "order": list(cases),
        "profile": _profile(cases), "config": config, "seed": config.get("seed"),
        "constraints": load_operator_constraints(constraints),
        "operations": _operations(definition["reference"]),
        "dtypes": sorted({str(s["dtype"]) for s in inputs if s.get("dtype")}),
        "layouts": sorted({str(s.get("layout") or s.get("format")) for s in inputs
                           if s.get("layout") or s.get("format")}),
    }


def reference_sample(root: Path) -> dict:
    # CPU diagnostics only. Never execute user-supplied candidate code in the bridge.
    cmd = [
        sys.executable,
        "-I",
        str(Path(__file__).with_name("reference.py")),
        str(root / "card.json"),
    ]
    for attempt in range(2):
        try:
            proc = subprocess.run(
                cmd,
                cwd=root,
                timeout=20,
                capture_output=True,
                text=True,
                check=False,
                env={**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"},
            )
            if proc.returncode:
                return {"status": "unavailable", "error": proc.stderr[-1000:]}
            return json.loads(proc.stdout)
        except subprocess.TimeoutExpired:
            if attempt:
                return {"status": "timeout", "attempts": 2}
        except (OSError, ValueError) as exc:
            return {"status": "unavailable", "error": str(exc)}
    return {"status": "unavailable"}


def _platform_spec(toolkit: str | None, soc: str) -> dict:
    """Keep SDK capacities distinct from torch_npu's live device properties."""
    if not toolkit or not re.fullmatch(r"[\w-]+", soc):
        return {}
    relative = Path(f"{platform.machine()}-linux/data/platform_config/{soc}.ini")
    config = configparser.ConfigParser(interpolation=None)
    try:
        config.read(Path(toolkit) / relative, encoding="utf-8")
        if config.get("version", "SoC_version", fallback=None) != soc:
            return {}
        ub_size = config.getint("AICoreSpec", "ub_size")
    except (configparser.Error, ValueError):
        return {}
    return {"source": str(relative), "ub_size": ub_size}


def prepare(request: dict) -> dict:
    execution = request["execution"]
    task, root = Path(execution["workspace"]), Path(request["output_dir"]) / "controlled"
    context = execution["scope"]["context"]
    if task.resolve() != Path(context["OPERATOR_TASK_DIR"]).resolve():
        raise ValueError("Controlled task must be the leased workspace")
    if any(p.name not in PUBLIC or p.is_symlink() or not p.is_file() for p in task.iterdir()):
        raise ValueError("Controlled requires a fresh workspace with only public task inputs")
    ensure_task_config(task)
    definition = execution["scope"]["state"]["phase_0_operator_env_detect"]["definition"]
    card = task_card(task, definition, context.get("OPERATOR_CONSTRAINTS", ""))
    root.mkdir(parents=True, exist_ok=True)
    save(root / "card.json", card)
    db = Path(os.getenv("SEAM_CONTROLLED_KB") or query_kb.DEFAULT_DB).resolve()

    def research():
        index = pin_index(db)
        if checks := os.getenv("SEAM_CONTROLLED_SDK_CHECKS"):
            pin_type_checks(index, context["TARGET_SOC"], Path(checks))
        save(root / "index.json", index)
        return collect_knowledge(card, index)

    # One host operation. No concurrent worker requests or parallel device experiments.
    with ThreadPoolExecutor(max_workers=2) as pool:
        knowledge = pool.submit(research)
        reference = pool.submit(reference_sample, root)
        report = detect_operator_runtime(kernelbench_root=context["KERNELBENCH_ROOT"],
                                         target_soc=context["TARGET_SOC"], probe_in_root=True)
        save(
            root / "research.json",
            {"knowledge": knowledge.result(), "reference": reference.result()},
        )
    report["task_card"] = str(root / "card.json")
    report["research"] = str(root / "research.json")
    report["index"] = read(root / "index.json")
    # The shared detector's cann_version field is an installation path.
    report["cann_version"] = report["index"]["target_version"] or "unknown"
    target = {key: report.get(key) for key in (
        "target_soc", "device_names", "device_count", "torch_version", "torch_npu_version",
        "python_version", "cann_version", "warnings",
    )}
    report["target"] = target
    if report["runtime_status"] == "blocked":
        return report

    def probe(command):
        try:
            output = subprocess.run(command, cwd=context["KERNELBENCH_ROOT"], timeout=15,
                                    capture_output=True, text=True, check=False)
            return output.stdout.strip() if output.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    for compiler in ("bisheng", "cmake"):
        target[compiler] = probe([compiler, "--version"]).partition("\n")[0] or None
    if target["device_names"] and target["device_names"][0] == target["target_soc"]:
        spec = _platform_spec(report["index"]["toolkit"], target["target_soc"])
        if spec:
            target["cann_platform_spec"] = spec
    # These optional fields vary across torch_npu and KernelBench versions.
    # Never substitute a handbook value for a hardware measurement.
    facts = probe([report["python_executable"], "-c", """
import json, torch
from contextlib import suppress
facts = {}
with suppress(ImportError, AttributeError, RuntimeError):
    props = torch.npu.get_device_properties(0)
    fields = ('cube_core_num', 'vector_core_num', 'ai_core_num', 'ub_size', 'L2_cache_size', 'total_memory')
    facts['device_0'] = {k: getattr(props, k) for k in fields if hasattr(props, k)}
with suppress(ImportError):
    from npu_kernelbench.data.workload import DTYPE_TOLERANCE_STANDARDS
    facts['dtype_tolerance_standards'] = DTYPE_TOLERANCE_STANDARDS
print(json.dumps(facts))
"""])
    if facts:
        try:
            target.update(json.loads(facts.splitlines()[-1]))
        except (TypeError, ValueError):
            pass
    return report


def _axis(case: dict, axis: str):
    if axis in case["axes"]:
        return case["axes"][axis]
    if axis in case.get("derived_axes", {}):
        return case["derived_axes"][axis]
    name, _, dim = axis.rpartition(".")
    if dim.lstrip("-").isdigit():
        shape = case["inputs"].get(name, {}).get("shape", [])
        if isinstance(shape, list) and -len(shape) <= int(dim) < len(shape):
            return shape[int(dim)]
    return case["inputs"].get(axis, {}).get("value")


def changed_branches(card: dict, diff: str) -> list[dict]:
    """Supplement submitted branch hints with simple axis/shape thresholds in added lines."""
    names = {}
    for case in card["cases"].values():
        for key, spec in case["inputs"].items():
            if isinstance(spec.get("value"), (int, float)):
                names[key.lower()] = key
        for key in [*case.get("derived_axes", {}), *case["axes"]]:
            names[key.lower()] = key
    predicates = []
    pattern = re.compile(r"\b(\w+)(?:\.shape\[(-?\d+)\]|\.size\((-?\d+)\))?"
                         r"\s*(?:%\s*([1-9]\d*)\s*)?(>=|<=|==|!=|>|<)\s*(-?\d+)\b")
    for line in diff.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for name, dim, size, divisor, op, threshold in pattern.findall(line):
            dim = dim or size
            axis = f"{name}.{dim}" if dim else names.get(name.lower())
            if not axis:
                continue
            condition = {"axis": axis, "op": op, "value": int(threshold), "source": "changes.diff"}
            if divisor:
                condition["mod"] = int(divisor)
            if condition not in predicates:
                predicates.append(condition)
    return predicates


def _group(case: dict):
    return tuple(
        (
            name,
            str(s.get("dtype")),
            len(s.get("shape") or []),
            str(s.get("layout") or s.get("format")),
        )
        for name, s in case["inputs"].items()
    )


def _distance(a: dict, b: dict) -> tuple:
    left, right = a["axes"], b["axes"]
    distance = sum(abs(value - right[k]) for k, value in left.items()
                   if isinstance(value, (int, float)) and isinstance(right.get(k), (int, float)))
    for key, spec in a["inputs"].items():
        other = b["inputs"].get(key, {})
        distance += sum(
            abs(i - j)
            for i, j in zip(spec.get("shape") or [], other.get("shape") or [])
            if isinstance(i, int) and isinstance(j, int)
        )
    return _group(a) != _group(b), distance


def select_cases(card: dict, branches: list, failures: list[str], passed: list[str]) -> dict:
    cases = card["cases"]
    ids = list(cases)
    selected: dict[str, list[str]] = {}
    missing = []
    comparisons = {">=": operator.ge, ">": operator.gt, "<=": operator.le,
                   "<": operator.lt, "==": operator.eq, "!=": operator.ne}

    def add(key, reason):
        selected.setdefault(key, []).append(reason)

    for key in failures:
        if key not in cases:
            missing.append(f"unknown counterexample {key}")
            continue
        add(key, "counterexample")
        neighbors = [p for p in passed if p in cases and p != key]
        if neighbors:
            add(
                min(
                    neighbors,
                    key=lambda p: (
                        _distance(cases[key], cases[p]),
                        abs(ids.index(p) - ids.index(key)),
                    ),
                ),
                "nearby pass",
            )
        else:
            missing.append(f"no known passing neighbor for {key}")
    for branch in branches:
        if (
            not isinstance(branch, dict)
            or not isinstance(branch.get("op"), str)
            or branch["op"] not in comparisons
        ):
            missing.append(f"unsupported branch {branch}")
            continue
        choices: dict[bool, list] = {True: [], False: []}
        divisor = branch.get("mod")
        if divisor is not None and (type(divisor) is not int or divisor <= 0):
            missing.append(f"unsupported divisor for {branch}")
            continue
        for key, case in cases.items():
            if branch.get("dtype") and not any(
                s.get("dtype") == branch["dtype"] for s in case["inputs"].values()
            ):
                continue
            value = _axis(case, str(branch.get("axis")))
            threshold = branch.get("value")
            if isinstance(value, (int, float)) and isinstance(threshold, (int, float)):
                if divisor:
                    value %= divisor
                choices[comparisons[branch["op"]](value, threshold)].append(
                    (abs(value - threshold), key)
                )
        for side, candidates in choices.items():
            if candidates:
                add(min(candidates)[1], f"branch {branch} = {side}")
            else:
                missing.append(f"no case for {branch} = {side}")
    groups = set()
    for key, case in cases.items():
        group = _group(case)
        if group not in groups:
            add(key, "representative")
            groups.add(group)
    if not branches:
        missing.append("no mapped branch predicate supplied")
    return {
        "selected": list(selected),
        "reasons": selected,
        "uncovered": [i for i in ids if i not in selected],
        "missing": missing,
    }
