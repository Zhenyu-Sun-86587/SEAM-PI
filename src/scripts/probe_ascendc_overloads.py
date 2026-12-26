"""Compile public SDK function template instantiations without any kernel or input data."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts import build_ascendc_kb as sdk

TYPES = ("half", "bfloat16_t", "float", "int16_t", "int32_t", "int8_t", "uint8_t", "int64_t")
HEADERS = tuple(f"{platform.machine()}-linux/ascendc/include/basic_api/interface/"
                f"kernel_operator_vec_{kind}_intf.h" for kind in ("unary", "binary"))
# The simple, homogeneous tensor-count overload only. Mask/repeat overloads are separate APIs.
DECL = re.compile(
    r"^template\s*<\s*typename\s+T\s*>\s*__aicore__\s+inline\s+void\s+(\w+)\s*\(\s*"
    r"((?:const\s+LocalTensor<T>\s*&\s*\w+\s*,\s*){2,3})const\s+int32_t\s*&\s*\w+\s*\)\s*;", re.M,
)


def declarations(root: Path):
    for header in HEADERS:
        text = (root / header).read_text()
        for m in DECL.finditer(text):
            yield header, 1 + text.count("\n", 0, m.start()), m[1], m[2].count("LocalTensor")


def header_hashes(root: Path) -> dict:
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in HEADERS}


def probe(root: Path, out: Path, jobs: int) -> None:
    out.mkdir(parents=True, exist_ok=False)
    args = [
        str(root / "tools/ccec_compiler/bin/bisheng"), "-DTILING_KEY_VAR=0",
        *["-I" + str(root / "tools/tikcpp/tikcfw" / sub) for sub in ("", "interface", "impl")],
        "-O3", "-DNDEBUG", "--cce-aicore-arch=dav-c220-vec", "--cce-aicore-only", "--cce-auto-sync",
        "-std=c++17", "--cce-aicore-lang", "-include", str(root / "include/version/cann_version.h"),
        "--cce-disable-kernel-global-attr-check",
    ]
    inputs = list(declarations(root))
    if not inputs:
        raise ValueError("No matching public overloads")
    results = {key: {"compiled": [], "rejected": [], "inconclusive": []} for key in inputs}

    def check(pair):
        (_, line, name, arity), dtype = pair
        src = out / f"{name}-{line}-{dtype}.cpp"
        obj = src.with_suffix(".o")
        spec = ", ".join([f"const LocalTensor<{dtype}>&"] * arity + ["const int32_t&"])
        src.write_text(
            '#include "kernel_operator.h"\n'
            f"namespace AscendC {{ template __aicore__ void {name}<{dtype}>({spec}); }}\n"
        )
        proc = subprocess.run([*args, "-c", str(src), "-o", str(obj)], cwd=out,
                              capture_output=True, text=True, timeout=60)
        src.with_suffix(".stderr").write_text(proc.stderr)
        if proc.returncode == 0 and obj.stat().st_size:
            return "compiled"
        if "fatal error: error in backend: Cannot select:" in proc.stderr:
            return "inconclusive"
        if proc.returncode == 1 and "error:" in proc.stderr and "fatal error:" not in proc.stderr:
            return "rejected"
        raise RuntimeError(f"Unexpected compiler exit for {src}")

    pairs = [(key, dtype) for key in inputs for dtype in TYPES]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for (key, dtype), outcome in zip(pairs, pool.map(check, pairs)):
            results[key][outcome].append(dtype)
    rows = [{"header_path": h, "line_no": line, "name": name, **result}
            for (h, line, name, _), result in results.items()]
    if not any(row["compiled"] for row in rows):
        raise ValueError("No valid instantiations, check the SDK and architecture")
    payload = {"sdk": sdk.detect_cann_version(root), "soc": "Ascend910B2C", "arch": "dav-c220-vec",
               "headers": header_hashes(root), "rows": rows}
    (out / "command.json").write_text(json.dumps(args) + "\n")
    (out / "summary.json").write_text(json.dumps(payload, indent=2) + "\n")
    print(
        len(rows), "overloads,", len(pairs), "checks,",
        sum(len(row["compiled"]) for row in rows), "compiled",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jobs", default=4, type=int)
    options = parser.parse_args()
    toolkit = sdk.detect_cann_root()
    if not toolkit:
        parser.error("No CANN root in the current environment")
    probe(toolkit, options.out.resolve(), options.jobs)
