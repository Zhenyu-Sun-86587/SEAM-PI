"""Extract auditable observations without changing KernelBench's scores or schema."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .artifacts import read, save
from .knowledge import include_candidates, lookup

_ERROR = re.compile(r"\b(?:fatal )?error(?:\s+[A-Z]\d+)?:", re.I)
_LOCATION = re.compile(r"(?P<file>[^:\s]+\.(?:cpp|cc|cxx|c|h|hpp|asc)):(?P<line>\d+)(?::\d+)?")


def compile_error(log: str, solution: Path, index: dict) -> dict:
    lines = re.sub(r"\x1b\[[0-9;]*m", "", log).splitlines()
    hit = next((i for i, line in enumerate(lines) if _ERROR.search(line)
                and not re.search(r"(?:g?make|ninja):|error: .*command failed", line, re.I)), None)
    if hit is None:
        return {
            "first_error": next((line for line in lines if "error" in line.lower()), log[-1000:]),
            "diagnostic": log[-3000:],
            "signature": "build:" + re.sub(r":\d+", "", log[-300:]),
        }
    first = lines[hit]
    loc = _LOCATION.search(first)
    call = lines[hit + 1] if len(lines) > hit + 1 else ""
    if loc:
        for source in read(solution)["sources"]:
            if loc["file"].endswith(source["path"]):
                code = source["content"].splitlines()
                n = int(loc["line"]) - 1
                if 0 <= n < len(code):
                    call = code[n]
                    break
    symbol = re.search(
        r"(?:call to|member named|unknown type name|identifier|overload for|"
        r"constructor for initialization of|"
        r"no template named|use of class template|"
        r"function(?= ['‘\x60])) ['‘\x60]?([\w:]+)",
        first,
    )
    if not symbol:
        symbol = re.search(r"not implicitly convertible to ['‘\x60]([\w:]+)['’]", first)
    if not symbol:
        symbol = re.search(r"([\w:]+)\s*(?:<[^;()]+>)?\(", call)
    name = symbol.group(1) if symbol else ""
    # A later overload error can otherwise alter the first failure's signature.
    notes = []
    for line in lines[hit + 1:hit + 35]:
        if _ERROR.search(line):
            break
        notes.append(line)
    options = [
        line[:2000]
        for line in lines
        if re.search(r"(?:^|\s)-(?:I|D|O|std=|mcpu=|march=|c\s)", line)
    ]
    arguments = [
        line for line in notes if re.search(r"argument|conversion|deduced|parameter", line, re.I)
    ]
    # A single compile often diagnoses several independent lines. Keep the
    # first error as the stable failure identity and list the others separately.
    additional = []
    seen = {_ERROR.split(first, maxsplit=1)[-1].strip()}
    for line in lines[hit + 1:]:
        error = _ERROR.search(line)
        location = _LOCATION.search(line) if error else None
        if not error or not location or location.end() > error.start():
            continue
        message = line[error.end():].strip()
        if message in seen:
            continue
        seen.add(message)
        additional.append(f"{Path(location['file']).name}:{location['line']}: {message[:350]}")
        if len(additional) >= 15:
            break
    evidence = {
        "first_error": first,
        "additional_errors": additional,
        "call_site": call,
        "symbol": name,
        "arguments": arguments[:6],
        "options": options[:2],
        "instantiation": [
            x for x in lines[: hit + 15] if "instantiat" in x or "required from" in x
        ][-6:],
        "declarations": [line for line in notes if "candidate" in line or "declared" in line][:8],
        "diagnostic": "\n".join(lines[max(0, hit - 3) : hit + 15])[:5000],
        "lookup": lookup(index, "symbol", name) if name else None,
    }
    missing = re.search(r"['‘]([^'’]+)['’] file not found", first)
    if missing:
        evidence["sdk_include_candidates"] = include_candidates(index, log, missing.group(1))
    suggested = re.search(r"did you mean ['‘\x60]([\w:]+)['’]?", first)
    if suggested:
        evidence["suggestion_lookup"] = lookup(index, "symbol", suggested.group(1))
    # Missing members have no declaration of their own. Use the compiler's
    # owner to find the public enum or class without choosing a replacement.
    owner = re.search(r"no member named ['‘\x60]\w+['’] in ['‘\x60]([\w:]+)(?:<|['’])", first)
    if owner and not (evidence["lookup"] or {}).get("results"):
        declaration = lookup(index, "symbol", owner.group(1))
        if declaration["results"]:
            evidence["owner_lookup"] = declaration
    # Exclude build roots, timestamps, line and column drift. Keep argument types.
    message = _ERROR.split(first, maxsplit=1)[-1]
    detail = " ".join(re.split(r"(?:note|error):", s)[-1] for s in arguments[:3])
    signature = re.sub(r"\s+", " ", re.sub(r":\d+(?::\d+)?", "", message + " " + detail))
    evidence["signature"] = f"compile:{name}:{signature.strip()}"
    return evidence


def _nonempty(value) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _json_safe(value):
    """Keep non-finite error measurements legible in the derived JSON. Never rewrite traces."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _phase(status: str) -> str:
    if status == "PASSED":
        return "passed"
    if status.startswith("INCORRECT"):
        return "correctness"
    if status == "COMPILE_ERROR":
        return "compile"
    return "runtime"


def read_traces(
    path: Path, card: dict, *, device, sync: str | None
) -> tuple[list[dict], list[int]]:
    rows, malformed = [], []
    if not path.is_file():
        return [], []
    with path.open(encoding="utf-8", errors="replace") as f:
        for lineno, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                trace = _json_safe(json.loads(line))
                evaluation = trace.get("evaluation") or {}
                workload = trace.get("workload") or {}
                key = workload.get("uuid", trace.get("uuid"))
                status = evaluation.get("status")
                if not isinstance(key, str) or not isinstance(status, str):
                    raise ValueError("missing UUID or status")
                if "uuid" in trace and trace["uuid"] != key:
                    raise ValueError("conflicting UUIDs")
                meta = {**(trace.get("provenance") or {}), **(evaluation.get("provenance") or {})}
                correctness = evaluation.get("correctness") or {}
                log = "\n".join(str(x) for x in (evaluation.get("error"), evaluation.get("message"),
                                                evaluation.get("log"), trace.get("log")) if x)
                details = (
                    evaluation.get("error_details")
                    or correctness.get("error_details")
                    or trace.get("error_details")
                )
                origin = meta.get("input_source")
                actual_device = meta.get("device")
                row = {
                    "uuid": key,
                    "status": status,
                    "phase": evaluation.get("stage") or evaluation.get("phase") or _phase(status),
                    "line": lineno,
                    "position": len(rows),
                    "log": log[:3000],
                    "error_details": details,
                    "correctness": correctness,
                    "library_id": _nonempty(
                        meta.get("library_id")
                        or meta.get("library_sha256")
                        or meta.get("loaded_library_sha256")
                    ),
                    # Legacy full-input hashes cannot be compared with sampled fingerprints.
                    "input_fingerprint": _nonempty(meta.get("input_fingerprint")),
                    "input_source": origin if isinstance(origin, str) and origin.strip() else None,
                    "seed": meta["seed"] if type(meta.get("seed")) is int else None,
                    "device": (
                        actual_device if type(actual_device) is int and actual_device >= 0 else None
                    ),
                    "sync": meta["sync"] if meta.get("sync") in ("async", "blocking") else None,
                    "requested": {"seed": card["seed"], "sync": sync, "device": device},
                    "independent_inputs": meta.get("independent_inputs") is True,
                    "input_risk": bool(
                        meta.get("input_risk")
                        or evaluation.get("shared_inputs")
                        or evaluation.get("reference_aliases_inputs")
                        or evaluation.get("input_mutated")
                    ),
                }
                if "markers" in meta:
                    row["markers"] = meta["markers"]
                row["missing"] = [
                    k
                    for k in (
                        "library_id",
                        "input_fingerprint",
                        "input_source",
                        "seed",
                        "device",
                        "sync",
                    )
                    if row[k] is None
                ]
                if status != "PASSED":
                    row["case"] = card["cases"].get(key)
                rows.append(row)
            except (ValueError, AttributeError, TypeError):
                malformed.append(lineno)
    return rows, malformed


def make_record(root: Path, version: dict, folder: Path, kind: str, expected: list[str],
                feedback: dict, *, sync: str | None, selection: dict | None = None) -> dict:
    card = read(root / "card.json")
    traces = folder / "traces.jsonl"
    rows, malformed = read_traces(traces, card, device=feedback.get("device"), sync=sync)
    artifacts = {"traces": str(traces), "solution": str(folder / "solution.json")}
    for path in [
        "feedback.json",
        "stdout.log",
        "stderr.log",
        "process.json",
        "command.json",
        "runtime.env",
        "candidate_manifest.json",
        "diagnostic_artifacts.json",
        "failure_manifest.json",
    ]:
        if (folder / path).is_file():
            artifacts[path] = str(folder / path)
    observation = {
        "id": folder.name,
        "kind": kind,
        "run_id": version["run_id"],
        "version_id": version["id"],
        "candidate_sha256": version["candidate_sha256"],
        "mode": feedback.get("kind"),
        "status": feedback.get("status"),
        "exit_code": feedback.get("exit_code"),
        "summary": feedback.get("summary"),
        "metrics": feedback.get("metrics", {}),
        "attribution": feedback.get("attribution"),
        "device": feedback.get("device"),
        "expected": expected,
        "order": [r["uuid"] for r in rows],
        "rows": rows,
        "malformed": malformed,
        "artifacts": artifacts,
        "selection": selection,
        "duration_s": feedback.get("duration_s"),
        "input_risk": any(r["input_risk"] for r in rows),
    }
    if kind == "oracle_probe" and feedback.get("markers"):
        # Keep the request even when the subprocess failed before writing a trace.
        observation["markers"] = feedback["markers"]
    stderr = (
        (folder / "stderr.log").read_text(errors="replace")
        if (folder / "stderr.log").is_file()
        else ""
    )
    if stderr:
        observation["stderr"] = stderr[-2500:]
    codes = re.findall(
        r"\b(?:507|500|107|100)\d{3}\b", "\n".join([stderr, *(r["log"] for r in rows)])
    )
    if codes:
        observation["error_lookup"] = lookup(read(root / "index.json"), "error", codes[0])
    if feedback.get("attribution") == "build" or any(r["status"] == "COMPILE_ERROR" for r in rows):
        observation["diagnostic"] = compile_error(
            "\n".join([*(r["log"] for r in rows), stderr]),
            folder / "solution.json",
            read(root / "index.json"),
        )
    observation = _json_safe(observation)
    save(folder / "observation.json", observation)
    return observation
