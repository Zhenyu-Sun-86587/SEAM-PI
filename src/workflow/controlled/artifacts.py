"""Host-owned candidate snapshots. No model-supplied artifact or publication paths."""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import re
import shutil
import traceback
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.atomic_file import atomic_create_bytes, atomic_write_bytes
from core.operator_constraints import preflight_operator_sources
from core.operator_solution import pack_operator_solution
from workflow.operator_benchmark import validate_operator_artifact

PUBLIC = ("definition.json", "workload.jsonl", "config.json")
SPEC = "solution_spec.json"


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value: Any) -> None:
    atomic_write_bytes(
        path, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    )


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _check_file(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular file: {path.name}")


def copy_task(task: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=False)
    for name in PUBLIC:
        src = task / name
        if name == "config.json" and not src.exists():
            continue
        _check_file(src)
        shutil.copyfile(src, target / name)


def source_paths(task: Path) -> list[str]:
    """Include the spec and all working sources, even unreferenced edits."""
    _check_file(task / SPEC)
    root = task / "sources"
    if root.is_symlink() or not root.is_dir():
        raise ValueError("sources must be a local directory")
    result = [SPEC]
    for file in sorted(root.rglob("*")):
        if file.is_symlink():
            raise ValueError("linked source")
        if file.is_dir():
            continue
        _check_file(file)
        result.append(file.relative_to(task).as_posix())
    return result


def copy_sources(task: Path, target: Path) -> None:
    for name in source_paths(task):
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(task / name, dest)


def version_dir(root: Path, version: dict) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", version["id"]):
        raise ValueError("invalid snapshot id")
    return root / "versions" / version["id"]


def _pack(directory: Path, constraints: str) -> dict:
    spec = read(directory / SPEC)
    if not isinstance(spec, dict) or not isinstance(spec.get("sources"), list):
        raise ValueError("solution_spec.json requires a sources array")
    for entry in spec["sources"]:
        name = entry.get("path") if isinstance(entry, dict) else None
        if (not isinstance(name, str) or not name.startswith("sources/") or "\\" in name
                or any(part in {"", ".", ".."} for part in name.split("/"))):
            raise ValueError("declare only paths under sources/")
    definition = read(directory / "definition.json")["name"]
    if (spec.get("definition") or spec.get("operator")) != definition:
        raise ValueError(f"set definition to {definition!r}")
    entry = spec.get("entry_point") or ""
    if isinstance(spec.get("spec"), dict):
        entry = spec["spec"].get("entry_point") or entry
    if not isinstance(entry, str) or Path(entry).is_absolute() or ".." in Path(entry).parts:
        raise ValueError("invalid entry point")
    solution = directory / "solution.json"
    packed = pack_operator_solution(solution, directory)
    if not packed["packed"]:
        raise ValueError(str(packed["errors"]))
    payload = read(solution)
    method = payload["spec"]["build_method"]
    native = [Path(s["path"]) for s in payload["sources"]
              if Path(s["path"]).suffix in {".asc", ".cpp", ".cc", ".cxx"}]
    if method not in ("cmake", "bisheng"):
        raise ValueError(f"spec.build_method={method!r}: use 'cmake' for the split project "
                         "or 'bisheng' for a standalone .asc file")
    if method == "cmake" and len(native) == 1 and native[0].suffix == ".asc":
        raise ValueError(f"Set spec.build_method='bisheng' for standalone {native[0]}. "
                         "KernelBench generates CMakeLists.txt; adding your own won't fix this.")
    unfinished = [s["path"] for s in payload["sources"] if "SEAM_TODO" in s["content"]]
    if unfinished:
        raise ValueError("Complete SEAM_TODO in " + ", ".join(f"sources/{p}" for p in unfinished))
    validated = validate_operator_artifact(solution, directory)
    if not validated["candidate_evaluable"]:
        raise ValueError(str(validated["errors"]))
    # Report the adapter's first syntax error with source and caret before
    # the shared API policy condenses parse failures to a single line.
    for source in payload["sources"]:
        if source["path"].endswith(".py"):
            compile(source["content"], "sources/" + source["path"], "exec", dont_inherit=True)
    policy = preflight_operator_sources(directory, constraints, solution=solution)
    if not policy["passed"]:
        raise ValueError(f"API preflight: {policy['violations']}")
    return packed


def _source_diff(previous: Path | None, current: Path) -> str:
    def extract(path: Path | None) -> dict[str, list[str]]:
        if not path:
            return {}
        return {
            s["path"]: s["content"].splitlines() for s in read(path / "solution.json")["sources"]
        }

    before, after = extract(previous), extract(current)
    return "\n".join(
        line
        for name in sorted(before.keys() | after.keys())
        for line in difflib.unified_diff(
            before.get(name, []), after.get(name, []), name, name, n=2, lineterm=""
        )
    )


_CPP_TOKEN = re.compile(
    r'(?P<raw>(?:u8|[uUL])?R"(?P<delimiter>[^\s()\\]{0,16})\(.*?\)(?P=delimiter)")'
    r'''|(?:u8|[uUL])?(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')'''
    r"|//(?:\\\n|[^\n])*|/\*.*?\*/|\\\n|\n|\w+"
    r"|<<=|>>=|->\*|->|\+\+|--|&&|\|\||<<|>>|::|##|[-+*/%&|^!=<>]=|[^\s]",
    re.DOTALL,
)


def _cpp_tokens(code: str) -> list[str]:
    """Keep literals intact and preserve the logical end of a directive."""
    tokens = []
    first, directive = True, False
    for match in _CPP_TOKEN.finditer(code.replace("\r\n", "\n") + "\n"):
        part = match.group()
        if part.startswith(("//", "/*")) or part == "\\\n":
            continue
        if part == "\n":
            if directive:
                tokens.append("\n")
            first, directive = True, False
            continue
        if first:
            directive = part == "#"
            first = False
        tokens.append(part if match.group("raw") else part.replace("\\\n", ""))
    return tokens


def _implementation(payload: dict) -> str:
    """Ignore formatting and comment-only edits for escalation, never for acceptance."""
    files = {}
    for source in payload["sources"]:
        name, code = source["path"], source["content"]
        if name.endswith(".py"):
            files[name] = ast.dump(ast.parse(code, filename=name))
        else:
            files[name] = _cpp_tokens(code)
    return digest([payload["spec"], files])


def _input_risk(payload: dict, reference: str) -> bool:
    """Conservative hints. The diagnostic runner additionally checks actual storage."""
    if re.search(r"\b(?:inplace|in_place|copy_|index_put_|scatter_)\b", str(payload), re.I):
        return True
    for code in [
        reference,
        *(s["content"] for s in payload["sources"] if s["path"].endswith(".py")),
    ]:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return True
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            names = {a.arg for a in [*fn.args.args, *fn.args.posonlyargs, *fn.args.kwonlyargs]}
            for node in ast.walk(fn):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute) and node.func.attr.endswith("_"):
                        return True
                    if any(k.arg in {"inplace", "out"} for k in node.keywords):
                        return True
                if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    if any(isinstance(t, ast.Subscript) for t in targets):
                        return True
                    if (
                        isinstance(node, ast.AugAssign)
                        and isinstance(node.target, ast.Name)
                        and node.target.id in names
                    ):
                        return True
                if isinstance(node, ast.Return):
                    expr = node.value
                    if isinstance(expr, ast.Subscript) or (
                        isinstance(expr, ast.Name) and expr.id in names
                    ):
                        return True
                    if (
                        isinstance(expr, ast.Call)
                        and isinstance(expr.func, ast.Attribute)
                        and expr.func.attr
                        in {
                            "view",
                            "reshape",
                            "transpose",
                            "permute",
                            "narrow",
                            "detach",
                            "as_strided",
                        }
                    ):
                        return True
    return False


def freeze(root: Path, task: Path, run_id: str, constraints: str, previous: dict | None) -> dict:
    identifier = uuid4().hex
    frozen = root / "versions" / identifier
    copy_task(task, frozen)
    try:
        copy_sources(task, frozen)
        packed = _pack(frozen, constraints)
        payload = read(frozen / "solution.json")
        research = root / "research.json"
        reference = read(research).get("reference", {}) if research.is_file() else {}
        changes = _source_diff(version_dir(root, previous) if previous else None, frozen)
        (frozen / "changes.diff").write_text(changes, encoding="utf-8")
        version = {
            "id": identifier,
            "run_id": run_id,
            "candidate_sha256": packed["solution_sha256"],
            "implementation_sha256": _implementation(payload),
            "input_risk": reference.get("input_risk") is True
            or _input_risk(payload, read(task / "definition.json")["reference"]),
            "files": packed["source_sha256"],
            "definition": payload["definition"],
            "changes": changes[:4000],
            "changes_path": str(frozen / "changes.diff"),
            "snapshot": str(frozen),
        }
        save(frozen / "version.json", version)
        return {"version": version}
    except SyntaxError as exc:
        return {
            "error": "".join(traceback.format_exception_only(type(exc), exc)).strip(),
            "diagnostic": {
                "file": exc.filename, "line": exc.lineno, "column": exc.offset,
                "first_error": exc.msg, "call_site": (exc.text or "").rstrip(),
            },
        }
    except (ValueError, OSError, UnicodeError) as exc:
        return {"error": str(exc)}


def clean_rebuild(
    root: Path, task: Path, run_id: str, version: dict, dest: Path, constraints: str
) -> None:
    if version["run_id"] != run_id:
        raise ValueError("snapshot from another run")
    frozen = version_dir(root, version)
    copy_task(frozen, dest)
    copy_sources(frozen, dest)
    if _pack(dest, constraints)["solution_sha256"] != version["candidate_sha256"]:
        raise ValueError("clean rebuild changed candidate")


def rollback(root: Path, task: Path, run_id: str, version: dict) -> dict:
    if version["run_id"] != run_id:
        raise ValueError("snapshot from another run")
    frozen = version_dir(root, version)
    source_paths(task)
    # Preserve unsubmitted edits as well as all previous evaluated snapshots.
    saved = root / "backups" / uuid4().hex
    saved.mkdir(parents=True)
    staged = saved / "replacement"
    copy_sources(frozen, staged)
    for name in ("sources", SPEC):
        (task / name).rename(saved / name)
        (staged / name).rename(task / name)
    return {"restored": version["candidate_sha256"]}


def publish(root: Path, task: Path, run_id: str, version: dict) -> dict:
    if version["run_id"] != run_id:
        raise ValueError("snapshot from another run")
    frozen = version_dir(root, version)
    source = frozen / "solution.json"
    if not source.is_file():
        raise ValueError("frozen solution.json is missing")
    target = task / "solution.json"
    if target.is_symlink() or target.exists():
        raise ValueError("delivery path is already occupied")
    atomic_create_bytes(target, source.read_bytes())
    return {"published": str(target), "candidate_sha256": version["candidate_sha256"]}
