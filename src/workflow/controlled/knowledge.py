"""The same source policy for Prepare, both Pi roles and automatic diagnostics."""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from scripts import build_ascendc_kb as sdk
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
    "DataCopyPadExtParams", "Cast", "TPipe", "TQue", "TQueBind", "TBuf", "GlobalTensor",
    "LocalTensor", "GetBlockIdx", "GetBlockNum", "SetFlag", "WaitFlag", "PipeBarrier",
    "PlatformAscendC", "PlatformAscendCManager",
)
_MATRIX = ("Matmul", "MatmulType", "TCubeTiling", "MultiCoreMatmulTiling", "MatmulApiTiling",
           "SetHF32", "SetHF32Mode", "SetHF32TransMode", "SetTail", "SyncAll")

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


def _declarations(index: dict, names: list[str]) -> list[dict]:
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

    declarations = []
    scanned = set()
    for row in rows:
        path = Path(row["header_path"])
        if path.is_absolute() and index.get("include"):
            base = Path(index["include"])
            if path.is_relative_to(base):
                path = path.relative_to(base)
        match = _HEADER.fullmatch(str(path))
        if (not match or path.stem.endswith("_impl")
                or {"impl", "op_kernel", "op_host", "examples"}.intersection(path.parts)):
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
            if not text.endswith("};"):
                continue
        elif item["kind"] != "alias" or not sdk.ALIAS_RE.fullmatch(text):
            continue
        key = (item["name"], " ".join(text.split()))
        if not text or key in seen:
            continue
        seen.add(key)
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
    symbols = _declarations(index, terms) if mode in {"symbol", "search"} else []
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
    names = list(dict.fromkeys([*names, *_COMMON]))
    declarations = _declarations(index, names)
    if matrix and family != "conv":
        # The Conv3D tiler also declares SetHF32, with different parameters.
        declarations = [d for d in declarations if "/lib/conv" not in d["header_path"]]
    present = {d["name"].lower() for d in declarations}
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
        "missing_symbols": [n for n in names if n.lower() not in present],
        "declarations": declarations,
        "cards": [c for c in _cards() if c["section"].startswith(tuple(topics))],
    }
