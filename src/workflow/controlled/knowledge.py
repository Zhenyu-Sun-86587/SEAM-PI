"""The same source policy for Prepare, both Pi roles and automatic diagnostics."""
from __future__ import annotations

import json
import platform
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from scripts import build_ascendc_kb as sdk
from scripts import probe_ascendc_overloads as probes
from scripts import query_kb

# The general index also contains complete operators, tutorials and build stubs.
# Select SDK interfaces at the source, before anything becomes readable evidence.
_HEADER = re.compile(
    r"(?:(?:arm64|aarch64|x86_64)-linux/)?(?:ascendc/include/|(?:tools/)?tikcpp/tikcfw/)?"
    r"(?P<api>basic_api/interface/[\w-]+\.h(?:pp)?|"
    r"highlevel_api/(?:lib|tiling|kernel_tiling)/(?:[\w-]+/)*[\w-]+\.h(?:pp)?)"
)
_COMMON = (
    "DataCopy", "DataCopyPad", "DataCopyParams", "DataCopyExtParams", "DataCopyPadParams",
    "DataCopyPadExtParams", "Cast", "TPipe", "TPosition", "QuePosition",
    "TQue", "TQueBind", "TBuf", "GlobalTensor",
    "LocalTensor", "GetBlockIdx", "GetBlockNum", "HardEvent", "TEventID", "pipe_t",
    "SetFlag", "WaitFlag", "PipeBarrier",
    "PlatformAscendC", "PlatformAscendCManager",
    "aclrtGetDevice", "aclrtGetDeviceInfo", "aclrtDevAttr", "aclError", "ACL_SUCCESS",
)
_MATRIX = (
    "Matmul", "MatmulType", "CubeFormat", "LayoutMode", "TCubeTiling",
    "MultiCoreMatmulTiling", "MatmulApiTiling",
    "SetHF32", "SetHF32Mode", "SetHF32TransMode", "SetTail", "SyncAll",
)
_DEVICE_TYPES = {"float16": ("half", "__clang_cce_runtime_wrapper.h"),
                 "bfloat16": ("bfloat16_t", "__clang_cce_types.h")}

# Read reviewed sections of the versioned cards, never arbitrary DB document bodies.
_SECTIONS = {
    "01_hardware_910b_specs.md": ("Core Architecture", "On-Chip Memory", "int32 Overflow"),
    "02_datacopy_tail_alignment.md": ("32B Hardware", "Byte-Granular", "Masking Padding"),
    "04_sync_and_mix_core.md": ("EventID Conservation", "SetFlag / WaitFlag", "Cross-Core",
                                "Mix-Core", "Multi-Stage Host"),
    "05_matmul_hf32_fp32_splitk.md": ("HF32 vs True FP32",),
    "06_error_codes_and_sanitizer.md": ("5070", "107020", "Reading plog"),
    "07_general_coding_patterns.md": ("Precision & Dtype", "Sorting, TopK", "Indexing, Gather"),
}


def pin_index(db: Path) -> dict:
    db = db.resolve()
    query_kb.ensure_index(db)
    meta = {}
    if db.is_file():
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                meta = dict(conn.execute(
                    "SELECT key, value FROM meta WHERE key IN ('cann_version', 'cann_include')"
                ))
        except sqlite3.Error:
            pass  # Missing or unreadable tables degrade to the checked-in cards.
    root = sdk.detect_cann_root()
    version = sdk.detect_cann_version(root)
    return {
        "path": str(db), "exists": db.is_file(), "version": meta.get("cann_version"),
        "include": meta.get("cann_include"), "cards_version": "Ascend C 8.3.RC1",
        "toolkit": str(root) if root else None,
        "target_version": None if version in {"unknown", "8.3.RC1-local"} else version,
    }


def pin_type_checks(index: dict, soc: str, path: Path) -> None:
    """Bind local compiler observations to exact declarations on this target."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not (index.get("toolkit") and index.get("target_version") == data.get("sdk")
            and soc == data.get("soc") == "Ascend910B2C" and data.get("arch") == "dav-c220-vec"):
        raise ValueError("SDK type checks do not match the target SDK or device")
    root = Path(index["toolkit"])
    hashes = probes.header_hashes(root)
    if data["headers"] != hashes:
        raise ValueError("SDK type checks refer to different interface headers")
    keys = {(h, line, name) for h, line, name, _ in probes.declarations(root)}
    results = {}
    for row in data["rows"]:
        key = row["header_path"], row["line_no"], row["name"]
        if key not in keys:
            raise ValueError("Unrecognized SDK type-check declaration")
        # Only fixed type names and binary compiler observations can reach the
        # model. Do not include diagnostics, source text or inconclusive probes.
        compiled = [t for t in probes.TYPES if t in row["compiled"]]
        rejected = [t for t in probes.TYPES if t in row["rejected"]]
        if set(compiled) & set(rejected):
            raise ValueError("Conflicting SDK type checks")
        results["%s:%d:%s" % key] = {"compiled": compiled, "rejected": rejected}
    index["type_checks"] = {"soc": soc, "headers": hashes, "results": results}


def _device_types(index: dict, names: list[str]) -> list[dict]:
    """Extract specific public types, without exposing surrounding SDK implementation headers."""
    if not index.get("toolkit"):
        return []
    root = Path(index["toolkit"])
    result = []
    for name, filename in _DEVICE_TYPES.values():
        if name not in names:
            continue
        headers = list(root.glob(f"tools/ccec_compiler/lib/clang/*/include/{filename}"))
        if len(headers) != 1:
            continue
        header = headers[0]
        for line_no, line in enumerate(
            header.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            if re.fullmatch(rf"typedef\s+\w+\s+{name};", line.strip()):
                result.append({"name": name, "kind": "alias", "scope": "CCE device",
                               "header_path": str(header.relative_to(root)), "line_no": line_no,
                               "signature": line.strip(), "origin": "target_header",
                               "cann_version": index["target_version"]})
    # The device TPosition and matmul_tiling::TPosition have different widths.
    include = root / f"{platform.machine()}-linux/ascendc/include"
    base = include / "basic_api/impl"
    for name, kind, filename, pattern in (
        ("TPosition", "enum", "common_types.h", r"enum class TPosition : \w+ \{[^{};]*\};"),
        ("QuePosition", "alias", "kernel_event.h", r"using QuePosition = TPosition;"),
    ):
        header = base / filename
        if name not in names or not header.is_file():
            continue
        content = header.read_text(encoding="utf-8", errors="replace")
        found = re.search(r"(?m)^namespace AscendC \{\s*(" + pattern + ")", content)
        if found:
            result.append({"name": name, "kind": kind, "scope": "AscendC",
                           "header_path": str(header.relative_to(root)),
                           "line_no": content.count("\n", 0, found.start(1)) + 1,
                           "signature": found[1], "origin": "target_header",
                           "cann_version": index["target_version"]})

    def add(header: Path, text: str, offset: int, name: str, kind: str, signature: str,
            scope: str = "AscendC", partial: bool = False) -> None:
        result.append({"name": name, "kind": kind, "scope": scope, "partial": partial,
                       "header_path": str(header.relative_to(root)),
                       "line_no": text.count("\n", 0, offset) + 1,
                       "signature": signature, "origin": "target_header",
                       "cann_version": index["target_version"]})

    header = base / "kernel_tensor_base.h"
    if "TEventID" in names and header.is_file():
        text = header.read_text(errors="replace")
        match = re.search(r"(?m)^namespace AscendC \{\s*(?:using TBufHandle = uint8_t\*;\s*)?"
                          r"(using TEventID = (?:u?int(?:8|16|32)_t);)", text)
        if match:
            add(header, text, match.start(1), "TEventID", "alias", match[1])

    # SetFlag, WaitFlag, TPipe and PipeBarrier refer to distinct event and
    # pipeline types. Only unconditional members are included.
    for name, filename, pattern, scope in (
        ("HardEvent", "kernel_event.h",
         r"^(enum class HardEvent : \w+)\s*\{([^{};]*)\};", "AscendC"),
        ("pipe_t", "cce_aicore_intrinsics.h",
         r"^(typedef enum)\s*\{([^{};]*)\}\s*pipe_t;", "CCE device"),
    ):
        if name not in names:
            continue
        headers = ([base / filename] if name == "HardEvent" else
                   list(root.glob(f"tools/ccec_compiler/lib/clang/*/include/{filename}")))
        if len(headers) != 1 or not headers[0].is_file():
            continue
        header = headers[0]
        text = re.sub(r"//[^\n]*", "", header.read_text(errors="replace"))
        match = re.search(pattern, text, re.M)
        if not match:
            continue
        entries, conditional, _ = match[2].partition("#")
        if not re.fullmatch(r"\s*(?:[A-Z][A-Z0-9_]*\s*(?:=\s*\d+\s*)?,\s*)+", entries):
            continue
        suffix = " pipe_t;" if name == "pipe_t" else ";"
        signature = match[1] + " { " + " ".join(entries.split()) + " }" + suffix
        offset = match.start() if name == "HardEvent" else match.end() - 1
        add(header, text, offset, name, "enum", signature, scope, bool(conditional))

    # The matrix interface publicly exports this template. Only its
    # parameters enter the brief, never the type definition or its members.
    header = include / "highlevel_api/impl/matmul/utils/matmul_type_def.h"
    if "MatmulType" in names and header.is_file():
        text = header.read_text(errors="replace")
        match = re.search(
            r"(?m)^template\s*<\s*TPosition\s+\w+,\s*CubeFormat\s+\w+,\s*typename\s+\w+"
            r"(?:,\s*(?:bool|LayoutMode|TPosition)\s+\w+(?:\s*=\s*[\w:]+)?)*\s*>"
            r"\s*(struct MatmulType)\s*(?=\{)", text,
        )
        if match:
            add(
                header, text, match.start(1), "MatmulType", "struct",
                " ".join(match[0].split()) + ";", partial=True,
            )
    return result


def _host_runtime(index: dict, names: list[str]) -> list[dict]:
    """Read the public ACL device queries and their result type and status constant."""
    if not index.get("toolkit"):
        return []
    result = []
    if "aclError" in names or "ACL_SUCCESS" in names:
        # The declarations moved to acl_base_rt.h between the two target SDKs.
        for filename in ("acl_base_rt.h", "acl_base.h"):
            rel = f"include/acl/{filename}"
            header = Path(index["toolkit"]) / rel
            if not header.is_file():
                continue
            text = header.read_text(encoding="utf-8", errors="replace")
            for name, kind, pattern in (
                ("aclError", "alias", r"^typedef int aclError;$"),
                ("ACL_SUCCESS", "constant", r"^static const int ACL_SUCCESS = \d+;$"),
            ):
                if name in names and (match := re.search(pattern, text, re.M)):
                    result.append({"name": name, "kind": kind, "header_path": rel,
                                   "line_no": text.count("\n", 0, match.start()) + 1,
                                   "signature": match[0], "scope": "Host <acl/acl.h>",
                                   "origin": "target_header",
                                   "cann_version": index["target_version"]})
    rel = "include/acl/acl_rt.h"
    header = Path(index["toolkit"]) / rel
    requested = {"aclrtGetDevice", "aclrtGetDeviceInfo", "aclrtDevAttr"}.intersection(names)
    if not requested or not header.is_file():
        return result
    text = header.read_text(encoding="utf-8", errors="replace")
    for name in sorted(requested):
        if name == "aclrtDevAttr":
            match = re.search(r"(?m)^typedef enum\s*\{([^{}]*)\}\s*aclrtDevAttr;", text)
            if not match:
                continue
            # Newer releases add many non-core attributes. Expose only the
            # core-count enumerators as explicitly partial, with no comments.
            members = re.findall(r"(?m)^\s*(ACL_DEV_ATTR_\w+_CORE_NUM\s*=\s*\d+)\s*,?", match[1])
            if not members:
                continue
            signature = "typedef enum { " + ", ".join(members) + " } aclrtDevAttr;"
            kind = "enum"
        else:
            match = re.search(rf"(?m)^ACL_FUNC_VISIBILITY\s+aclError\s+{name}\([\w\s,*]+\);", text)
            if not match:
                continue
            signature = " ".join(match[0].split())
            kind = "func"
        result.append({"name": name, "kind": kind, "header_path": rel,
                       "line_no": text.count(
                           "\n", 0, match.end() if kind == "enum" else match.start()
                       ) + 1,
                       "signature": signature, "scope": "Host <acl/acl.h>",
                       "partial": kind == "enum",
                       "origin": "target_header", "cann_version": index["target_version"]})
    return result


def _public_header(path: Path):
    if path.stem.endswith("_impl") or {"impl", "op_kernel", "op_host", "examples"}.intersection(
        path.parts
    ):
        return None
    return _HEADER.fullmatch(str(path))


def include_candidates(index: dict, log: str, missing: str) -> list[dict]:
    """Only report public filenames reachable from a recorded SDK include flag."""
    if not index.get("toolkit") or not re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.h(?:pp)?", missing):
        return []
    name = Path(missing).name
    flags = {s.rstrip("/") for s in re.findall(r'''(?:^|\s)-I\s*["']?([^\s"']+)''', log)}
    found = {}
    for base in ("tools/tikcpp/tikcfw", "compiler/tikcpp/tikcfw"):
        directory = Path(index["toolkit"]) / base
        if str(directory) not in flags:
            continue
        for section in ("interface", "lib", "kernel_tiling", "tiling"):
            public = directory / section
            api = "basic_api" if section == "interface" else "highlevel_api"
            for path in public.rglob(name):
                header = path.relative_to(directory)
                if not _public_header(Path(api) / header):
                    continue
                actual = path.resolve()
                if actual.is_relative_to(public.resolve()) and actual.is_file():
                    # Some SDK aliases share the same file but resolve nested
                    # relative includes differently. Keep its shallowest spelling.
                    key = (len(header.parts), str(header), base)
                    if actual not in found or key[:2] < found[actual][:2]:
                        found[actual] = key
    return [{"include": h, "include_root": base} for _, h, base in sorted(found.values())[:6]]


def _declarations(index: dict, names: list[str], *, namespace: str = "") -> list[dict]:
    if not index["exists"] or not names:
        return []
    wanted = {name.lower(): i for i, name in enumerate(names)}
    db = Path(index["path"])
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT name, kind, header_path, line_no, signature FROM symbols "
                f"WHERE name_lower IN ({','.join('?' for _ in wanted)})", list(wanted),
            ).fetchall()
    except sqlite3.Error:
        return []

    declarations = _device_types(index, names) + _host_runtime(index, names)
    scanned = set()
    for row in rows:
        path = Path(row["header_path"])
        if path.is_absolute() and index.get("include"):
            base = Path(index["include"])
            if path.is_relative_to(base):
                path = path.relative_to(base)
        match = _public_header(path)
        if not match:
            continue
        if index.get("toolkit"):
            root = Path(index["toolkit"])
            # The index can come from another CPU architecture or CANN release.
            candidates = [root / path, *(root / sub / match["api"] for sub in (
                "ascendc/include", "arm64-linux/ascendc/include", "aarch64-linux/ascendc/include",
                "x86_64-linux/ascendc/include", "tools/tikcpp/tikcfw",
                "aarch64-linux/tikcpp/tikcfw", "x86_64-linux/tikcpp/tikcfw",
            ))]
            header = next((p for p in candidates if p.is_file()), None)
            if header:
                if header not in scanned:
                    scanned.add(header)
                    actual = sdk.extract_cpp_symbols(
                        header, str(header.relative_to(root)), index["target_version"]
                    )
                    declarations.extend({**s, "origin": "target_header"} for s in actual
                                        if s["name"].lower() in wanted)
                continue
        declarations.append({**row, "header_path": str(path), "origin": "index",
                             "cann_version": index["version"]})

    # Prefer an exact C++ spelling: AscendC::Abs and std::abs are different APIs.
    exact = {s["name"].lower() for s in declarations if s["name"] in names}
    result = []
    seen = set()
    for item in sorted(declarations, key=lambda d: (
        wanted[d["name"].lower()], d["origin"] != "target_header",
        not d["header_path"].endswith("_intf.h"), d["header_path"], d["line_no"],
    )):
        # Host tiling namespaces can alias half to double outside device builds.
        if (
            item["kind"] == "alias" and item["name"] in {"half", "bfloat16_t"}
            and not item.get("scope")
        ):
            continue
        if item["name"] == "TPosition":
            if item["header_path"].endswith("/matmul_tiling_base.h"):
                item["scope"] = "matmul_tiling"
            if item.get("scope") != (namespace or "AscendC"):
                continue
        if item["name"] in {"CubeFormat", "LayoutMode"}:
            if item["header_path"].endswith("/matmul_tiling_base.h"):
                item["scope"] = "matmul_tiling"
            elif item["header_path"].endswith("/matmul_config.h"):
                item["scope"] = "global"
        if namespace and item["name"] in {
            "CubeFormat", "LayoutMode", "MatmulType", "HardEvent", "TEventID", "pipe_t"
        }:
            if item.get("scope") != namespace:
                continue
        if item["name"].lower() in exact and item["name"] not in names:
            continue
        item.pop("abs_path", None)
        # The shared extractor keeps comments (sometimes starting mid-block), a
        # preceding one-line template, and up to 60 lines of a class definition.
        text = re.sub(r"//[^\n]*|/\*.*?(?:\*/|\Z)", "", item["signature"], flags=re.S)
        text = re.sub(r"\n\s*\n", "\n", text.rpartition("*/")[2]).strip()
        if item["kind"] == "func":
            text = text.partition("{")[0].rstrip().rstrip(";").rsplit(";", 1)[-1].strip()
            if not text.endswith((")", "const")) or not re.search(rf"\b{item['name']}\s*\(", text):
                continue
            text += ";"
        elif item["kind"] in {"class", "struct"}:
            text = re.split(r"(?:private|protected)\s*:", text, maxsplit=1)[0].strip()
            start = text.find("{") + 1
            body = re.search(r"\)[^;{}]*\{(?!\s*\})", text[start:])
            if body:
                text = text[:start + body.start() + 1] + ";"
            if not text.endswith("};"):
                item["partial"] = True
                text = text[:text.rfind(";") + 1]
        elif item["kind"] == "enum":
            if not text.endswith(("};", "} aclrtDevAttr;", "} pipe_t;")):
                continue
        elif item["kind"] == "constant":
            if item.get("scope") != "Host <acl/acl.h>" or item["name"] != "ACL_SUCCESS":
                continue
        elif item["kind"] != "alias" or not sdk.ALIAS_RE.fullmatch(text):
            continue
        key = (item["name"], " ".join(text.split()))
        if not text or key in seen:
            continue
        seen.add(key)
        if item["origin"] == "target_header":
            identifier = f"{item['header_path']}:{item['line_no']}:{item['name']}"
            check = index.get("type_checks", {}).get("results", {}).get(identifier)
            if check:
                item["type_check"] = check
        result.append({**item, "signature": text})
    return result


def _cards() -> list[dict]:
    cards = []
    for name, sections in _SECTIONS.items():
        path = query_kb.DEFAULT_CARDS_DIR / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"(?ms)^#{2,3} (.+?)\n(.*?)(?=^#{2,3} |\Z)", text):
            title, body = match.groups()
            if not title.startswith(sections):
                continue
            # Drop directions for other harnesses and their unavailable tools.
            lines = body.split("- **Workspace Allocation Rule**")[0].splitlines()
            body = "\n".join(line for line in lines if not any(word in line for word in (
                "task_card/", "run_sanitizer.py", "fast_eval/", "--isolate",
                "When debugging any suspected sync deadlock",
            )))
            cards.append({
                "source_path": name, "line_no": text.count("\n", 0, match.start()) + 1,
                "section": title,
                "body": body.strip().replace("query_kb.py symbol", "lookup symbol"),
            })
    return cards


def lookup(index: dict, mode: str, query: str) -> dict:
    query = query.strip()[:240]
    if mode not in {"symbol", "example", "search", "error"} or not query:
        raise ValueError("expected a symbol, example, search or error query")
    terms = re.findall(r"[A-Za-z0-9_]+", query.split("::")[-1] if mode == "symbol" else query)
    namespace = query.rpartition("::")[0] if mode == "symbol" and len(terms) == 1 else ""
    symbols = (
        _declarations(index, terms, namespace=namespace) if mode in {"symbol", "search"} else []
    )
    if mode == "symbol" and not symbols and len(terms) == 1:
        # The index stores inline members inside the owning class, not always as
        # standalone functions. Reuse its already filtered public declaration.
        member = re.compile(rf"\b{re.escape(terms[0])}\s*\(")
        symbols = [s for s in _declarations(index, list(_COMMON))
                   if s["kind"] in {"class", "struct"} and member.search(s["signature"])]
    cards = []
    if mode != "symbol" or not symbols:
        for card in _cards():
            if mode == "example" and "```cpp" not in card["body"]:
                continue
            if mode == "error" and not card["source_path"].startswith("06_"):
                continue
            title = card["section"].lower()
            text = title + " " + card["body"].lower()
            score = sum(3 if t.lower() in title else int(t.lower() in text) for t in terms)
            if score:
                cards.append((score, card))
    docs = [c for _, c in sorted(cards, key=lambda pair: -pair[0])[:4]]
    result = {
        "mode": mode, "query": query, "cann_version": index["version"],
        "target_version": index.get("target_version"), "cards_version": index["cards_version"],
        "results": symbols if mode == "symbol" else docs,
    }
    if mode == "search":
        result["symbols"] = symbols
    if mode == "symbol" and not symbols:
        result["fallback_cards"] = docs
    if not index["exists"]:
        result["missing"] = "kb.sqlite"
    elif not symbols and (mode == "symbol" or not docs):
        result["missing"] = mode
    if not symbols and not docs:
        result.update(card_match=False, available_cards=list(_SECTIONS))
    return result


def collect_knowledge(card: dict, index: dict) -> dict:
    operations = card["operations"]
    family = card["definition"].get("op_type")
    matrix = "Matmul" in operations or family in {"matmul", "attention"}
    names = [*operations, *(_MATRIX if matrix else ())]
    if family == "attention" or "SoftMax" in operations:
        names.extend(["SoftMax", "SoftMaxTiling", "SoftMaxShapeInfo", "SoftMaxTilingFunc"])
    if family == "quantization":
        names.extend(["AscendQuant", "AscendDequant"])
    if family == "routing" or "TopK" in operations:
        names.extend(["TopKInfo", "TopKTilingFunc", "Sort", "Gather"])
    names.extend(_DEVICE_TYPES[t][0] for t in card.get("dtypes", []) if t in _DEVICE_TYPES)
    names = list(dict.fromkeys([*names, *_COMMON]))
    declarations = _declarations(index, names)
    if matrix and family != "conv":
        # The Conv3D tiler also declares SetHF32, with different parameters.
        declarations = [d for d in declarations if "/lib/conv" not in d["header_path"]]
    present = {d["name"].lower() for d in declarations}
    device_aliases = {d["name"] for d in declarations if d.get("scope") == "CCE device"}
    topics = ["Core Architecture", "On-Chip", "int32 Overflow", "32B", "Byte-Granular",
              "Precision & Dtype", "EventID", "SetFlag", "Cross-Core"]
    if matrix:
        topics.extend(["HF32", "Mix-Core", "Multi-Stage Host"])
    if family in {"norm", "attention"} or any(
        s.startswith("Reduce") or s.endswith("Norm") or s == "SoftMax" for s in operations
    ):
        topics.append("Masking Padding")
    if family == "routing" or {"Sort", "TopK", "Gather", "Scatter"}.intersection(operations):
        topics.extend(["Sorting, TopK", "Indexing, Gather"])
    return {
        "index_version": index["version"], "target_version": index["target_version"],
        "cards_version": index["cards_version"],
        "device_scalar_types": {
            t: name for t, (name, _) in _DEVICE_TYPES.items() if name in device_aliases
        },
        "missing_symbols": [n for n in names if n.lower() not in present],
        "declarations": declarations,
        "cards": [c for c in _cards() if c["section"].startswith(tuple(topics))],
    }
