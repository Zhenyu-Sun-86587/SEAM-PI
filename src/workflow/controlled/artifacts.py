"""Host-owned candidate snapshots. No model-supplied artifact or publication paths."""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import re
import shutil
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


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def regular(path: Path) -> None:
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"expected unlinked regular file: {path.name}")


def public_hash(task: Path) -> str:
    for name in PUBLIC:
        regular(task / name)
    return digest({name: sha(task / name) for name in PUBLIC})


def copy_task(task: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=False)
    for name in PUBLIC:
        regular(task / name)
        shutil.copyfile(task / name, target / name)


def source_files(task: Path) -> dict[str, str]:
    """Include the spec and all working sources, even unreferenced edits."""
    regular(task / SPEC)
    root = task / "sources"
    if root.is_symlink() or not root.is_dir():
        raise ValueError("sources must be a local directory")
    result = {SPEC: sha(task / SPEC)}
    for file in sorted(root.rglob("*")):
        if file.is_symlink():
            raise ValueError("linked source")
        if file.is_dir():
            continue
        regular(file)
        result[file.relative_to(task).as_posix()] = sha(file)
    return result


def copy_sources(task: Path, target: Path) -> str:
    files = source_files(task)
    for name in files:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(task / name, dest)
    if source_files(target) != files or source_files(task) != files:
        raise ValueError("sources changed during snapshot")
    return digest(files)


def authority(root: Path, run_id: str, action: str) -> dict:
    policy = read(root / "authority.json")
    if (policy["run_id"] != run_id or policy["paused"] or policy["route"] != action
            or action not in {"pack", "rollback", "finish", "verify"}):
        raise PermissionError(f"host did not authorize {action}")
    return policy


def version_dir(root: Path, version: dict) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", version["id"]):
        raise ValueError("invalid snapshot id")
    return root / "versions" / version["id"]


def check_snapshot(root: Path, version: dict, task: Path | None = None) -> Path:
    frozen = version_dir(root, version)
    regular(frozen / "solution.json")
    if (sha(frozen / "solution.json") != version["candidate_sha256"]
            or digest(source_files(frozen)) != version["source_sha256"]
            or public_hash(frozen) != version["task_sha256"]):
        raise ValueError("frozen artifact changed")
    if task and (digest(source_files(task)) != version["source_sha256"]
                 or public_hash(task) != version["task_sha256"]):
        raise ValueError("working tree changed since candidate freeze")
    return frozen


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
    validated = validate_operator_artifact(solution, directory)
    if not validated["candidate_evaluable"]:
        raise ValueError(str(validated["errors"]))
    policy = preflight_operator_sources(directory, constraints, solution=solution)
    if not policy["passed"]:
        raise ValueError(f"API preflight: {policy['violations']}")
    solution.chmod(0o444)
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


def _implementation(payload: dict) -> str:
    """Ignore formatting and comment-only edits for escalation, never for acceptance."""
    files = {}
    for source in payload["sources"]:
        name, code = source["path"], source["content"]
        if name.endswith(".py"):
            files[name] = ast.dump(ast.parse(code, filename=name))
        else:
            # Keep string literals (including comment delimiters inside them).
            parts = re.findall(
                r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|//[^\n]*|/\*.*?\*/|\w+|[^\s]''', code, re.S
            )
            files[name] = [p for p in parts if not p.startswith(("//", "/*"))]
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
    authority(root, run_id, "pack")
    identifier = uuid4().hex
    frozen = root / "versions" / identifier
    copy_task(task, frozen)
    try:
        source_hash = copy_sources(task, frozen)
        authority(root, run_id, "pack")
        packed = _pack(frozen, constraints)
        payload = read(frozen / "solution.json")
        research = root / "research.json"
        reference = read(research).get("reference", {}) if research.is_file() else {}
        changes = _source_diff(check_snapshot(root, previous) if previous else None, frozen)
        (frozen / "changes.diff").write_text(changes, encoding="utf-8")
        version = {
            "id": identifier,
            "run_id": run_id,
            "task_sha256": public_hash(task),
            "source_sha256": source_hash,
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
        check_snapshot(root, version, task)
        save(frozen / "version.json", version)
        for path in frozen.rglob("*"):
            if path.is_file():
                path.chmod(0o444)
        return {"version": version}
    except (ValueError, OSError, UnicodeError, SyntaxError) as exc:
        return {"error": str(exc)}


def clean_rebuild(
    root: Path, task: Path, run_id: str, version: dict, dest: Path, constraints: str
) -> None:
    policy = authority(root, run_id, "verify")
    if (policy.get("version") != version["id"] or version["run_id"] != run_id
            or policy.get("candidate_sha256") != version["candidate_sha256"]
            or policy.get("source_sha256") != version["source_sha256"]):
        raise PermissionError("stale rebuild")
    frozen = check_snapshot(root, version, task)
    copy_task(frozen, dest)
    if copy_sources(frozen, dest) != version["source_sha256"]:
        raise ValueError("clean source mismatch")
    if _pack(dest, constraints)["solution_sha256"] != version["candidate_sha256"]:
        raise ValueError("clean rebuild changed candidate")


def rollback(root: Path, task: Path, run_id: str, version: dict) -> dict:
    policy = authority(root, run_id, "rollback")
    if policy["target"] != version["id"] or version["run_id"] != run_id:
        raise PermissionError("unapproved rollback target")
    frozen = check_snapshot(root, version)
    if public_hash(task) != version["task_sha256"]:
        raise ValueError("snapshot does not match this task")
    source_files(task)
    # Preserve unsubmitted edits as well as all previous evaluated snapshots.
    saved = root / "backups" / uuid4().hex
    saved.mkdir(parents=True)
    staged = saved / "replacement"
    copy_sources(frozen, staged)
    authority(root, run_id, "rollback")
    for name in ("sources", SPEC):
        (task / name).rename(saved / name)
        (staged / name).rename(task / name)
    check_snapshot(root, version, task)
    return {"restored": version["candidate_sha256"]}


def publish(root: Path, task: Path, run_id: str, version: dict) -> dict:
    policy = authority(root, run_id, "finish")
    if (policy.get("version") != version["id"] or version["run_id"] != run_id
            or policy.get("source_sha256") != version["source_sha256"]
            or policy.get("candidate_sha256") != version["candidate_sha256"]
            or not policy.get("accepted") or len(set(policy["accepted"])) != 2):
        raise PermissionError("two approved full evaluations required")
    frozen = check_snapshot(root, version, task)
    approvals = []
    for kind, evaluation_id in zip(("full", "verify"), policy["accepted"]):
        if not re.fullmatch(r"eval-[0-9a-f]{32}", evaluation_id):
            raise ValueError("invalid evaluation id")
        folder = root / "evaluations" / f"iteration-{kind}-{version['id']}" / evaluation_id
        approvals.append((kind, evaluation_id, folder))
    probes = [("regression", identifier) for identifier in policy.get("regressions", [])]
    if policy.get("input_risk") or version["input_risk"]:
        if policy.get("input_baseline"):
            probes.append(("input_baseline", policy["input_baseline"]))
        probes.append(("independent", policy.get("independent") or ""))
    for kind, identifier in probes:
        if not re.fullmatch(kind + r"-[0-9a-f]{32}", identifier):
            raise PermissionError(f"{kind} verification required")
        approvals.append((kind, identifier, root / "probes" / identifier))
    for kind, evaluation_id, folder in approvals:
        # Pin the in-memory decision as well as the files referenced by it.
        index = root / "records" / f"{evaluation_id}.json"
        regular(index)
        data = index.read_bytes()
        if hashlib.sha256(data).hexdigest() != policy["record_sha256"].get(evaluation_id):
            raise ValueError(f"evaluation record changed: {evaluation_id}")
        result = json.loads(data)
        if (
            result["run_id"] != run_id
            or result["id"] != evaluation_id
            or result["kind"] != kind
            or result["version_id"] != version["id"]
            or result["task_sha256"] != version["task_sha256"]
            or result["source_sha256"] != version["source_sha256"]
            or result["candidate_sha256"] != version["candidate_sha256"]
        ):
            raise ValueError("foreign evaluation")
        names = {"solution": "solution.json", "traces": "traces.jsonl"}
        if kind in {"full", "verify"}:
            names["feedback.json"] = "feedback.json"
        for key, name in names.items():
            regular(folder / name)
            if sha(folder / name) != result["artifact_sha256"][key]:
                raise ValueError(f"evaluation artifact changed: {name}")
    target = task / "solution.json"
    if target.is_symlink() or target.exists():
        raise ValueError("delivery path is already occupied")
    data = (frozen / "solution.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != version["candidate_sha256"]:
        raise ValueError("publication hash mismatch")
    authority(root, run_id, "finish")
    atomic_create_bytes(target, data)
    target.chmod(0o444)
    return {"published": str(target), "candidate_sha256": sha(target)}
