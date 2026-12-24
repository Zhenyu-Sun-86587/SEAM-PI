"""Task cards, pinned knowledge lookups and branch-aware diagnostic selection."""
from __future__ import annotations

import ast
import json
import operator
import os
import re
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.operator_constraints import load_operator_constraints
from eval.task_config import ensure_task_config
from scripts import query_kb
from workflow.operator_benchmark import detect_operator_runtime

from .artifacts import PUBLIC, digest, public_hash, read, regular, save, sha

_FAMILIES = {
    "bmm": "Matmul", "matmul": "Matmul", "mm": "Matmul", "addmm": "Matmul",
    "linear": "Matmul", "sum": "ReduceSum", "mean": "ReduceMean", "amax": "ReduceMax",
    "max": "ReduceMax", "softmax": "Softmax", "gelu": "Gelu", "layer_norm": "LayerNorm",
}


def _operations(reference: str) -> list[str]:
    try:
        tree = ast.parse(reference)
        names = [
            ast.unparse(node.func).split(".")[-1]
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
        ]
        if any(isinstance(node, ast.MatMult) for node in ast.walk(tree)):
            names.append("matmul")
    except SyntaxError:
        names = re.findall(r"torch\.(\w+)\(", reference)
    return list(dict.fromkeys([_FAMILIES[n] for n in names if n in _FAMILIES]
                              + [n for n in names if n not in _FAMILIES and n.isidentifier()]))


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
    for name, spec in (definition.get("inputs") or {}).items():
        if isinstance(spec, dict):
            inputs[name] = dict(spec)
    for name, spec in (row.get("inputs") or {}).items():
        inputs[name] = {
            **inputs.get(name, {}),
            **(spec if isinstance(spec, dict) else {"value": spec}),
        }
    for spec in inputs.values():
        if isinstance(spec.get("shape"), list):
            spec["shape"] = [axes.get(d, d) if isinstance(d, str) else d for d in spec["shape"]]
    return {
        "axes": axes, "inputs": inputs,
        **(_matrix_dimensions(inputs, matrix) if matrix else {}),
        "tolerance": row.get("tolerance", definition.get("tolerance")),
        "original": row,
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
    return {
        # JavaScript object keys can reorder numeric-looking UUIDs.
        "name": definition["name"], "definition": definition, "cases": cases, "order": list(cases),
        "task_sha256": public_hash(task), "constraints": load_operator_constraints(constraints),
        "operations": _operations(definition["reference"]),
        "dtypes": sorted({str(s["dtype"]) for s in inputs if s.get("dtype")}),
        "layouts": sorted({str(s.get("layout") or s.get("format")) for s in inputs
                           if s.get("layout") or s.get("format")}),
        "seed": read(task / "config.json").get("seed"),
    }


def _db_stamp(db: Path) -> list[int] | None:
    if not db.is_file():
        return None
    s = db.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def _knowledge_files(db: Path) -> dict:
    manifest = db.with_name("manifest.json")
    return {
        "manifest_sha256": sha(manifest) if manifest.is_file() else None,
        "cards_sha256": digest({p.name: sha(p) for p in query_kb.DEFAULT_CARDS_DIR.glob("*.md")}),
        "query_sha256": sha(Path(query_kb.__file__)),
    }


def pin_index(db: Path) -> dict:
    db = db.resolve()
    stamp = _db_stamp(db)
    version = None
    if stamp:
        try:
            connection = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
            try:
                row = connection.execute(
                    "SELECT value FROM meta WHERE key = 'cann_version'"
                ).fetchone()
                version = row[0] if row else None
            finally:
                connection.close()
        except sqlite3.Error:
            pass  # The lookup reports the missing table and falls back to cards.
    return {
        "path": str(db), "stamp": stamp, "sha256": sha(db) if stamp else None,
        **_knowledge_files(db), "version": version, "cards_version": "Ascend C 8.3.RC1",
    }


def lookup(index: dict, mode: str, query: str, conditions: dict | None = None) -> dict:
    query = query.strip()[:240]
    db = Path(index["path"])
    if (_db_stamp(db) != index["stamp"] or Path(str(db) + "-wal").exists()
            or any(index[name] != value for name, value in _knowledge_files(db).items())):
        raise ValueError("KB index changed during the run; restart with a fixed index")
    functions = {"symbol": query_kb.query_symbol, "example": query_kb.query_example,
                 "search": query_kb.query_search, "error": query_kb.query_error}
    if mode not in functions or not query:
        raise ValueError("expected a symbol, example, search or error query")
    try:
        answer = functions[mode](db, query, limit=12 if mode == "symbol" else 4)
    except (sqlite3.Error, IndexError, KeyError, ValueError) as exc:
        answer = {"mode": mode, "query": query, "db_ready": False, "note": str(exc)}
    if not answer.get("db_ready") or not (
        answer.get("results") or answer.get("docs") or answer.get("symbols")
    ):
        answer["missing"] = mode if answer.get("db_ready") else "kb.sqlite"
        answer["fallback_cards"] = query_kb.query_search(
            Path(query_kb.DEFAULT_CARDS_DIR) / ".no-index", query, kind="docs", limit=2
        )["docs"]
        if not answer["fallback_cards"]:
            answer["available_cards"] = [
                p.name for p in sorted(query_kb.DEFAULT_CARDS_DIR.glob("*.md"))
            ]
            answer["card_match"] = False
    answer.update(
        index_sha256=index["sha256"],
        version=index["version"],
        cards_version=index["cards_version"],
        conditions=conditions or {},
        verify_against_target_headers=True,
    )
    return answer


def collect_knowledge(card: dict, index: dict) -> list[dict]:
    conditions = {key: card[key] for key in ("operations", "dtypes", "layouts")}
    results = []
    for name in (card["operations"] or [card["name"]])[:3]:
        results.append(lookup(index, "example", name, conditions))
        terms = " ".join([name, *card["dtypes"], *card["layouts"], "alignment", "sync"])
        results.append(lookup(index, "search", terms, conditions))
    return results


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


def prepare(request: dict) -> dict:
    execution = request["execution"]
    task, root = Path(execution["workspace"]), Path(request["output_dir"]) / "controlled"
    context = execution["scope"]["context"]
    if task.resolve() != Path(context["OPERATOR_TASK_DIR"]).resolve():
        raise ValueError("Controlled task must be the leased workspace")
    if any(p.name not in PUBLIC for p in task.iterdir()):
        raise ValueError("Controlled requires a fresh workspace with only public task inputs")
    for path in task.iterdir():
        regular(path)
    ensure_task_config(task)
    definition = execution["scope"]["state"]["phase_0_operator_env_detect"]["definition"]
    card = task_card(task, definition, context.get("OPERATOR_CONSTRAINTS", ""))
    root.mkdir(parents=True, exist_ok=True)
    save(root / "card.json", card)
    db = Path(os.getenv("SEAM_CONTROLLED_KB") or query_kb.DEFAULT_DB).resolve()

    def research():
        index = pin_index(db)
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
