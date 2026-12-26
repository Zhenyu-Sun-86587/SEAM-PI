"""CPU-only task, retrieval, diagnostic and publication contracts for Controlled."""
from __future__ import annotations

import json
import platform
import sqlite3
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from eval.task_config import ensure_task_config
from workflow.controlled import artifacts, bridge, device
from workflow.controlled.context import _platform_spec, changed_branches, select_cases, task_card
from workflow.controlled.device import (
    UnsupportedDiagnostic, _baseline, _clone, _input_fingerprint, _observed_device, _shares,
    _stage_library, build, error_details, probe,
)
from workflow.controlled.evidence import compile_error, read_traces
from workflow.controlled.knowledge import collect_knowledge, lookup, pin_index
from workflow.controlled.reference import sample


@pytest.fixture
def task(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    definition = {
        "name": "DifferentTitle",
        "reference": "def run(x): return torch.bmm(x, x)",
        "inputs": {"x": {"shape": [1, "K", "K"], "dtype": "float32", "layout": "ND"}},
        "tolerance": {"rtol": 0.01},
    }
    (workspace / "definition.json").write_text(json.dumps(definition))
    (workspace / "workload.jsonl").write_text("".join(
        json.dumps({"uuid": f"case-{k}", "axes": {"K": k}}) + "\n" for k in range(1, 11)))
    ensure_task_config(workspace)
    return workspace, definition


@pytest.fixture
def index(tmp_path: Path) -> dict:
    db = tmp_path / "tiny.sqlite"
    with sqlite3.connect(db) as con:
        con.executescript("""
            CREATE TABLE meta(key TEXT, value TEXT);
            INSERT INTO meta VALUES('cann_version', '8.3.RC1');
            INSERT INTO meta VALUES('cann_include', '/test/cann');
            CREATE TABLE symbols(id INTEGER PRIMARY KEY, name, name_lower, kind, header_path,
                                 abs_path, line_no, cann_version, signature);
            INSERT INTO symbols VALUES(1,'SetHF32','sethf32','func',
                '/test/cann/ascendc/include/highlevel_api/lib/matrix/matmul/test_api.h',
                '/test/absolute',15,'8.3.RC1','void SetHF32(bool);');
            INSERT INTO symbols VALUES(2,'SetHF32','sethf32','func',
                'basic_api/interface/other.h','/test/other.h',47,'8.3.RC1',
                'void SetHF32(int mode) { PRIVATE_SOLUTION(); }');
            INSERT INTO symbols VALUES(3,'SetHF32','sethf32','func',
                'ops-nn/Matmul/op_kernel/k.h','/test/k.h',10,'8.3.RC1','void SetHF32(PRIVATE_SOLUTION);');
            INSERT INTO symbols VALUES(4,'SetHF32','sethf32','func',
                'basic_api/impl/k.h','/test/k.h',11,'8.3.RC1','void SetHF32(PRIVATE_SOLUTION);');
            INSERT INTO symbols VALUES(5,'InlineApi','inlineapi','class',
                'basic_api/interface/other.h','/test/other.h',52,'8.3.RC1',
                'class InlineApi { public: void Run() const noexcept { PRIVATE_SOLUTION(); } };');
            CREATE TABLE examples(id INTEGER PRIMARY KEY, repo, op_name, op_name_lower, role,
                                  rel_path, abs_path, api_calls, preview);
            INSERT INTO examples VALUES(1,'cann-samples','Matmul','matmul',
                                        'kernel','k.cpp','/test/k.cpp','SetHF32','PRIVATE_SOLUTION');
            CREATE TABLE docs(id INTEGER PRIMARY KEY, title, body);
            INSERT INTO docs VALUES(1,'Matmul SetHF32 507014','PRIVATE_SOLUTION');
        """)
    # Keep this tiny index independent of any compiler installed on the test host.
    return {**pin_index(db), "toolkit": None, "target_version": None}


def test_uuid_card_prefers_reference_semantics_and_preserves_overloads_and_provenance(task, index):
    root, definition = task
    card = task_card(root, definition, "")
    assert card["cases"]["case-2"]["inputs"]["x"]["shape"] == [1, 2, 2]
    assert card["cases"]["case-2"]["original"]["axes"] == {"K": 2}
    assert card["cases"]["case-2"]["tolerance"] == {"rtol": 0.01}
    assert card["profile"]["axis_ranges"] == {"B": [1, 1], "M": [1, 10], "K": [1, 10], "N": [1, 10]}
    tensor = card["profile"]["inputs"]["x"][0]
    assert tensor["numel"] == [1, 100] and tensor["boundary_uuids"] == ["case-1", "case-10"]
    assert tensor["last_dim_not_32B"] == 9 and tensor["layout"] == "ND"
    assert card["profile"]["tolerances"] == [{"override": {"rtol": 0.01}, "count": 10}]
    assert card["operations"] == ["Matmul"]
    knowledge = collect_knowledge(card, index)
    assert knowledge["index_version"] == "8.3.RC1"
    assert any(c["section"].startswith("HF32") for c in knowledge["cards"])
    assert "Matmul" in knowledge["missing_symbols"]
    overloads = lookup(index, "symbol", "AscendC::SetHF32")
    assert knowledge["declarations"] == overloads["results"]
    assert {r["signature"].rstrip(";") for r in overloads["results"]} == {
        "void SetHF32(bool)", "void SetHF32(int mode)"}
    assert {entry["line_no"] for entry in overloads["results"]} == {15, 47}
    assert overloads["cann_version"] == "8.3.RC1"
    assert sample(card)["outputs"][0]["shape"] == [1, 1, 1]


def test_only_api_declarations_and_reviewed_cards_reach_prepare_and_lookup(task, index):
    material = [collect_knowledge(task_card(*task, ""), index)]
    for mode, query in [("symbol", "SetHF32"), ("search", "Matmul SetHF32"),
                        ("example", "Matmul"), ("error", "507014")]:
        material.append(lookup(index, mode, query))
    material.append(lookup(index, "symbol", "InlineApi"))
    assert "void Run()" in material[-1]["results"][0]["signature"]
    assert "PRIVATE_SOLUTION" not in json.dumps(material)
    assert "abs_path" not in json.dumps(material)
    assert lookup(index, "example", "DataCopyPad")["results"][0]["source_path"].startswith("02_")
    assert lookup(index, "error", "507014")["results"][0]["section"].startswith("507014")


def test_target_sdk_replaces_stale_overload_without_exposing_header_body(tmp_path, index, monkeypatch):
    toolkit = tmp_path / "toolkit"
    header = toolkit / "ascendc/include/highlevel_api/lib/matrix/matmul/test_api.h"
    header.parent.mkdir(parents=True)
    header.write_text("// PRIVATE_SOLUTION\ninline void SetHF32(float f) { PRIVATE_SOLUTION(); }\n")
    (toolkit / "version.cfg").write_text("version=9.0.RC1\n")
    monkeypatch.setenv("ASCEND_TOOLKIT_HOME", str(toolkit))
    local = pin_index(Path(index["path"]))
    result = lookup(local, "symbol", "SetHF32")
    assert result["target_version"] == "9.0.RC1" and result["cann_version"] == "8.3.RC1"
    first = result["results"][0]
    assert first["origin"] == "target_header" and first["cann_version"] == "9.0.RC1"
    assert "SetHF32(float f)" in first["signature"]
    assert "SetHF32(bool)" not in json.dumps(result) and "PRIVATE_SOLUTION" not in json.dumps(result)


def test_arch_specific_sdk_and_pipe_annotated_declarations(tmp_path, index, monkeypatch):
    arch = tmp_path / f"{platform.machine()}-linux"
    header = arch / "ascendc/include/basic_api/interface/other.h"
    header.parent.mkdir(parents=True)
    header.write_text("__aicore__ inline __inout_pipe__(MTE2) void SetHF32(\n"
                      "    float value) { PRIVATE_SOLUTION(); }\n")
    (arch / "ascend_toolkit_install.info").write_text("version=9.3.0.P253\n")
    monkeypatch.setenv("ASCEND_TOOLKIT_HOME", str(tmp_path))
    result = lookup(pin_index(Path(index["path"])), "symbol", "SetHF32")
    assert result["target_version"] == "9.3.0.P253"
    first = result["results"][0]
    assert first["origin"] == "target_header"
    assert "__inout_pipe__(MTE2)" in first["signature"] and "float value" in first["signature"]
    assert "PRIVATE_SOLUTION" not in json.dumps(result)


def test_platform_spec_requires_matching_soc_and_declared_capacity(tmp_path):
    file = tmp_path / f"{platform.machine()}-linux/data/platform_config/Device.ini"
    file.parent.mkdir(parents=True)
    assert not _platform_spec(str(tmp_path), "Device")
    file.write_text("[version]\nSoC_version=Other\n[AICoreSpec]\nub_size=32\n")
    assert not _platform_spec(str(tmp_path), "Device")
    file.write_text("[version]\nSoC_version=Device\n[AICoreSpec]\nub_size=32\n")
    spec = _platform_spec(str(tmp_path), "Device")
    assert spec == {"source": str(file.relative_to(tmp_path)), "ub_size": 32}


def test_symbol_lookup_reuses_only_public_device_class_members(tmp_path, index):
    with sqlite3.connect(index["path"]) as db:
        db.execute("""INSERT INTO symbols VALUES(
            6,'TPipe','tpipe','class','basic_api/interface/pipe.h','/private',7,'8.3.RC1',
            'class TPipe { public: void InitBuffer(int); private: void PRIVATE_SOLUTION(); };')""")
    index["toolkit"] = None
    result = lookup(index, "symbol", "AscendC::TPipe::InitBuffer")
    assert [s["name"] for s in result["results"]] == ["TPipe"]
    assert "InitBuffer(int)" in result["results"][0]["signature"]
    assert "PRIVATE_SOLUTION" not in json.dumps(result)
    assert not lookup(index, "symbol", "PRIVATE_SOLUTION")["results"]


def test_compiler_scalar_aliases_and_unknown_type_diagnostic(tmp_path, index):
    with sqlite3.connect(index["path"]) as db:
        db.execute("""INSERT INTO symbols VALUES(
            6,'half','half','alias','highlevel_api/lib/matrix/tiling.h','/private',3,'8.3.RC1',
            'using half = double;')""")
    index.update(toolkit=str(tmp_path), target_version="9.3.0.P253")
    include = tmp_path / "tools/ccec_compiler/lib/clang/15.0.5/include"
    include.mkdir(parents=True)
    (include / "__clang_cce_runtime_wrapper.h").write_text("typedef __cce_half half;\n")
    (include / "__clang_cce_types.h").write_text(
        "// typedef SECRET bfloat16_t;\ntypedef __bf16 bfloat16_t;\ninline void PRIVATE_SOLUTION() {}\n")
    aliases = lookup(index, "search", "half bfloat16_t")["symbols"]
    assert [s["signature"] for s in aliases] == ["typedef __cce_half half;", "typedef __bf16 bfloat16_t;"]
    assert all(s["scope"] == "CCE device" and s["origin"] == "target_header" for s in aliases)
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": [{"path": "test.cpp", "content": "Launch<__half>();"}]})
    result = compile_error("test.cpp:1:8: error: unknown type name '__half'; did you mean 'half'?", spec, index)
    assert result["symbol"] == "__half" and result["suggestion_lookup"]["results"] == aliases[:1]


def test_position_types_keep_their_namespace_and_exclude_neighboring_definitions(tmp_path, index):
    import platform
    with sqlite3.connect(index["path"]) as db:
        db.execute("""INSERT INTO symbols VALUES(
            6,'TPosition','tposition','enum','highlevel_api/lib/matrix/matmul/matmul_tiling_base.h',
            '/private',3,'8.3.RC1','enum class TPosition : int32_t { OTHER };')""")
    index.update(toolkit=str(tmp_path), target_version="8.3.0.1.200")
    assert not lookup(index, "symbol", "AscendC::TPosition")["results"]
    base = tmp_path / f"{platform.machine()}-linux/ascendc/include/basic_api/impl"
    base.mkdir(parents=True)
    (base / "common_types.h").write_text(
        "namespace AscendC {\nenum class TPosition : uint8_t { FIRST, SECOND };\nvoid PRIVATE_SOLUTION();\n}\n")
    (base / "kernel_event.h").write_text(
        "namespace AscendC {\nusing QuePosition = TPosition;\nusing PRIVATE_SOLUTION = int;\n}\n")
    device = lookup(index, "symbol", "AscendC::TPosition")["results"]
    assert len(device) == 1 and "uint8_t" in device[0]["signature"] and device[0]["line_no"] == 2
    assert device == lookup(index, "symbol", "TPosition")["results"]
    assert "int32_t" in lookup(index, "symbol", "matmul_tiling::TPosition")["results"][0]["signature"]
    alias = lookup(index, "symbol", "QuePosition")["results"]
    assert alias[0]["signature"] == "using QuePosition = TPosition;"
    assert "PRIVATE_SOLUTION" not in json.dumps([device, alias])
    assert not lookup(index, "symbol", "PRIVATE_SOLUTION")["results"]


def test_mismatched_constructor_looks_up_template_type_instead_of_instance(tmp_path, index):
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": [{"path": "test.cpp", "content": "InlineApi<int> instance(42);"}]})
    target = compile_error(
        "test.cpp:1:16: error: no matching constructor for initialization of 'SDK::InlineApi<int>'",
        spec, index,
    )
    assert target["symbol"] == "SDK::InlineApi"
    assert [d["name"] for d in target["lookup"]["results"]] == ["InlineApi"]
    assert "PRIVATE_SOLUTION" not in json.dumps(target)


def test_compiler_identifies_conversion_target_and_unknown_enum_owner(tmp_path, index):
    with sqlite3.connect(index["path"]) as db:
        db.execute("""INSERT INTO symbols VALUES(
            6,'Space','space','enum','basic_api/interface/space.h','/private',3,'8.3.RC1',
            'enum class Space { FIRST, SECOND };')""")
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": [{"path": "test.cpp", "content": "Buffer<OTHER> data;"}]})
    target = compile_error(
        "test.cpp:1:8: error: value of type 'memory_t' is not implicitly convertible to 'SDK::Space'",
        spec, index,
    )
    assert target["symbol"] == "SDK::Space"
    assert [row["name"] for row in target["lookup"]["results"]] == ["Space"]
    member = compile_error("test.cpp:1:8: error: no member named 'OTHER' in 'SDK::Space'", spec, index)
    assert member["symbol"] == "OTHER" and not member["lookup"]["results"]
    assert member["owner_lookup"]["results"] == target["lookup"]["results"]
    assert "PRIVATE_SOLUTION" not in json.dumps(member)


def test_missing_index_falls_back_to_cards(tmp_path: Path):
    missing = pin_index(tmp_path / "missing.sqlite")
    assert not missing["exists"]
    result = lookup(missing, "symbol", "SetHF32")
    assert result["missing"] == "kb.sqlite" and "index_sha256" not in result
    assert result["fallback_cards"][0]["source_path"].endswith(".md")
    unmatched = lookup(missing, "symbol", "UnrelatedUnknownSymbol")
    assert not unmatched["card_match"] and unmatched["available_cards"]


def test_profile_uses_resolved_inputs_and_only_the_reference_entrypoint(task):
    root, definition = task
    definition.update(reference="def make(x): return torch.mm(x, x)\ndef run(x, y): return torch.abs(x)")
    definition["inputs"]["y"] = {"shape": None, "dtype": None}
    rows = [
        {"uuid": "a", "axes": {"K": 3}, "inputs": {"x": {"type": "random", "dtype": None, "shape": None}}},
        {"uuid": "b", "inputs": {"x": {"type": "random", "dtype": "float16", "shape": [16]},
                                 "y": {"type": "scalar", "value": 0}}},
    ]
    (root / "workload.jsonl").write_text("\n".join(json.dumps(row) for row in rows))
    card = task_card(root, definition, "")
    profile = card["profile"]
    assert card["operations"] == ["Abs"]
    assert profile["omitted"] == {"y": 1} and profile["inputs"]["y"][0]["values"] == [0]
    assert [(g["dtype"], g["rank"], g["numel"]) for g in profile["inputs"]["x"]] == [
        ("float32", 3, [9, 9]), ("float16", 1, [16, 16])]


def test_branch_sides_old_failures_neighbors_and_missing_cases(task):
    card = task_card(*task, "")
    inferred = changed_branches(card, "-if (K >= 4)\n+if (K >= 8)\n+if x.shape[1] < 19:\n")
    assert [p["axis"] for p in inferred] == ["K", "x.1"]
    assert {p["value"] for p in inferred} == {8, 19}
    selected = select_cases(card, [
        {"axis": "K", "op": ">=", "value": 8, "dtype": "float32"},
        {"axis": "x.1", "op": "<", "value": 19},
    ], ["case-5"], ["case-4", "case-10"])
    assert {"case-1", "case-4", "case-5", "case-7", "case-8"} <= set(selected["selected"])
    assert "case-3" in selected["uncovered"]
    assert any("False" in gap for gap in selected["missing"])


def test_branch_conditions_use_bmm_dimensions_and_scalar_inputs_even_without_workload_axes(task):
    root, definition = task
    definition.update(reference="def run(A, B): return torch.bmm(A, B)", inputs={"A": {}, "B": {}})
    rows = [{"uuid": f"test-{k}", "axes": None, "inputs": {
        "A": {"shape": [16, 1999, k], "dtype": "float32"},
        "B": {"shape": [16, k, 1999], "dtype": "float32"},
        "limit": {"type": "scalar", "value": k},
    }} for k in (3999, 2799, 2800, 2048)]
    (root / "workload.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    card = task_card(root, definition, "")
    case = card["cases"]["test-3999"]
    assert case["original"] == rows[0]
    assert case["derived_axes"] == {"B": 16, "M": 1999, "K": 3999, "N": 1999}
    assert case["axis_sources"]["K"] == ["A.2", "B.1"]
    hints = changed_branches(card, "+ if (K >= 2800 && A.size(2) % 16 == 0 && limit < 3000)")
    assert [h["axis"] for h in hints] == ["K", "A.2", "limit"]
    assert hints[1]["mod"] == 16
    selection = select_cases(card, hints, ["test-3999"], ["test-2800"])
    assert {"test-2799", "test-2800", "test-3999"} <= set(selection["selected"])
    assert selection["missing"] == []


def test_transposed_matmul_derivation_is_limited_to_confirmed_matching_dimensions(task):
    root, definition = task
    definition.update(reference="def run(x, y): return torch.matmul(x.T, y.T)",
                      inputs={"x": {"shape": [7, 11]}, "y": {"shape": [9, 7]}})
    (root / "workload.jsonl").write_text('{"uuid":"example","axes":null}\n')
    case = task_card(root, definition, "")["cases"]["example"]
    assert case["derived_axes"] == {"M": 11, "K": 7, "N": 9}
    assert case["axis_sources"]["K"] == ["x.0", "y.1"]
    definition["inputs"]["y"]["shape"] = [9, 8]
    assert "derived_axes" not in task_card(root, definition, "")["cases"]["example"]
    definition["reference"] = "def run(x, y): return torch.matmul(f(x), y)"
    assert not changed_branches(task_card(root, definition, ""), "+if K > 128:")


@pytest.mark.parametrize("bad", [{"uuid": ""}, {}, {"uuid": "case-1"}])
def test_task_card_rejects_invalid_uuids(task, bad):
    root, definition = task
    with (root / "workload.jsonl").open("a") as f:
        print(json.dumps(bad), file=f)
    with pytest.raises(ValueError, match="uuid"):
        task_card(root, definition, "")


@pytest.mark.parametrize("diagnostic", [
    "no template named 'InlineApi'",
    "use of class template 'InlineApi' requires template arguments",
])
def test_template_diagnostic_looks_up_the_compiler_named_type(tmp_path, index, diagnostic):
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": []})
    message = compile_error(f"test.cpp:1:1: error: {diagnostic}\nInlineApi x = another_call();", spec, index)
    assert message["symbol"] == "InlineApi"
    declaration, = message["lookup"]["results"]
    assert declaration["name"] == "InlineApi"
    assert "PRIVATE_SOLUTION" not in json.dumps(message)


def test_missing_header_lists_only_public_names_under_actual_compiler_flags(tmp_path, index):
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": []})
    root = tmp_path / "tools/tikcpp/tikcfw"
    for rel in ("lib/api", "lib/examples", "lib/impl", "op_kernel", "kernel_tiling"):
        path = root / rel / "types.h"
        path.parent.mkdir(parents=True)
        path.write_text("PRIVATE_SOLUTION")
    (root / "lib/types.h").symlink_to(root / "op_kernel/types.h")
    (root / "lib/api/nested").mkdir()
    (root / "lib/api/nested/types.h").symlink_to(root / "lib/api/types.h")
    index = {**index, "toolkit": str(tmp_path)}

    def diagnose(flags, name="wrong/types.h"):
        return compile_error(f"bisheng {flags}\na.cpp:2:1: fatal error: '{name}' file not found", spec, index)
    message = diagnose(f"-I{root}")
    assert message["sdk_include_candidates"] == [
        {"include": "kernel_tiling/types.h", "include_root": "tools/tikcpp/tikcfw"},
        {"include": "lib/api/types.h", "include_root": "tools/tikcpp/tikcfw"},
    ]
    assert "PRIVATE_SOLUTION" not in json.dumps(message)
    assert diagnose(f"-I{root}/impl")["sdk_include_candidates"] == []
    assert diagnose(f"-I{root}", "../types.h")["sdk_include_candidates"] == []
    assert diagnose(f"-I{root}", "*.h")["sdk_include_candidates"] == []


def test_compiler_notes_preserve_overloads_but_line_drift_is_not_progress(tmp_path: Path, index):
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": [{"path": "test.cpp", "content": "tile.SetHF32(5, 4);"}]})
    def build(line):
        log = ("bisheng -I/include -std=c++17\n"
               f"test.cpp:{line}:2: error: no matching function for call to 'SetHF32'\n"
               "tile.SetHF32(5, 4);\n"
               "candidate.h:223:2: note: argument has type int\n"
               "another.cpp:1: error: second\n"
               "another.cpp:2: note: unrelated parameter")
        return compile_error(log, spec, index)
    error = build(1)
    assert error["signature"] == build(200)["signature"]
    assert "second" not in error["first_error"]
    assert error["additional_errors"] == ["another.cpp:1: second"]
    assert "second" not in error["signature"]
    assert all("unrelated parameter" not in s for s in [error["signature"], *error["arguments"]])
    assert "tile.SetHF32" in error["call_site"]
    assert len(error["lookup"]["results"]) == 2
    assert "PRIVATE_SOLUTION" not in json.dumps(error)
    assert error["options"] and error["arguments"]


def test_independent_tensor_snapshot_catches_inplace_alias_and_reports_both_values():
    x = torch.tensor([[1.0, 2.0], [3.0, 4.0]])
    original = _clone([x])
    assert _shares([x], x[0])
    assert not _shares([x], original)
    assert _input_fingerprint([x]) == _input_fingerprint(original)
    x[1, 1] = -99
    assert _input_fingerprint([x]) != _input_fingerprint(original)
    assert error_details([x], original) == [
        {"coordinate": [1, 1], "output": 0, "actual": -99.0, "reference": 4.0, "nonfinite": 0,
         "numel": 4, "exact_unequal_by_flat_chunk": [0, 0, 0, 1]}
    ]
    # Large tensor sampling detects head, middle and tail mutations without full copy.
    big = torch.arange(1024, dtype=torch.float32).reshape(32, 32)
    before = _input_fingerprint([big])
    big[0, 0] = -1.0
    assert _input_fingerprint([big]) != before


def test_independent_clone_preserves_aliases_and_strides_within_the_reference():
    x = torch.arange(8.0, requires_grad=True) + 1
    view = x[1::2]
    inputs = {"args": [x, view], "also": view}
    cloned = _clone(inputs)
    assert _input_fingerprint(inputs) == _input_fingerprint(cloned)
    assert not _shares(cloned, inputs)
    assert cloned["args"][1] is cloned["also"]
    assert _shares(cloned["args"][0], cloned["also"])
    assert cloned["also"].requires_grad


@pytest.mark.parametrize("layout", ["standard", "returned", "unique"])
def test_builder_stages_only_the_identified_library(monkeypatch, tmp_path, layout):
    class Builder:
        def build(self, definition, solution, work_dir, compile_timeout):
            assert compile_timeout == 23
            root = Path(work_dir)
            for name in ["build/libop.so", "runtime/cache/extra.so", "sources/existing.so"]:
                path = root / name
                path.parent.mkdir(parents=True)
                path.write_bytes(b"compiled" if name.startswith("build/") else b"ignore")
            if layout == "standard":
                (root / "kernel.so").write_bytes(b"standard")
            if layout == "returned":
                (root / "build/helper.so").write_bytes(b"ignore")
                return "build/libop.so"
            return None

    monkeypatch.setitem(sys.modules, "npu_kernelbench.builder.ascendc_builder",
                        SimpleNamespace(AscendCBuilder=Builder))
    build(tmp_path, None, None, 23)
    assert (tmp_path / "kernel.so").read_bytes() == (b"standard" if layout == "standard" else b"compiled")


def test_builder_refuses_ambiguous_missing_linked_or_foreign_outputs(tmp_path):
    root = tmp_path / "build"
    root.mkdir()
    with pytest.raises(UnsupportedDiagnostic):
        _stage_library(root, None)
    first = root / "one.so"
    first.write_bytes(b"one")
    (root / "two.so").write_bytes(b"two")
    with pytest.raises(UnsupportedDiagnostic):
        _stage_library(root, None)
    outside = tmp_path / "other.so"
    outside.write_bytes(b"outside")
    (root / "dir").symlink_to(tmp_path)
    (root / "linked.so").symlink_to(first)
    for output in [outside, "../other.so", "linked.so", "dir/other.so"]:
        with pytest.raises(ValueError, match="regular file"):
            _stage_library(root, output)
    assert not (root / "kernel.so").exists()
    (root / "kernel.so").symlink_to(outside)
    with pytest.raises(ValueError, match="regular file"):
        _stage_library(root, None)
    assert outside.read_bytes() == b"outside"


def test_implementation_digest_tracks_raw_literals_and_logical_macro_lines():
    def implementation(code):
        return artifacts._implementation({"spec": {}, "sources": [{"path": "op.cpp", "content": code}]})

    raw = 'auto s = u8R"tag(a " // inside\n/* payload */ \\\nmore)tag";'
    assert implementation(raw) == implementation("/* before */\n" + raw + "// note")
    for text in ["inside", "payload", "more"]:
        assert implementation(raw) != implementation(raw.replace(text, "changed"))
    macro = "#define F(x) x \\\n + 1\nint k = F(2);"
    assert implementation(macro) == implementation("#define F(x) x + 1 // comment\nint k=F(2);")
    assert implementation(macro) != implementation("#define F(x) x\n + 1\nint k = F(2);")
    assert implementation("int a; // ignored \\\n int b;\n") == implementation("int a;")
    assert implementation("x++ + y") != implementation("x + ++y")


def test_observed_device_requires_a_runtime_index_and_visible_mapping():
    assert _observed_device(SimpleNamespace(), "3") is None
    assert _observed_device(SimpleNamespace(current_device=lambda: 0), "") is None
    assert _observed_device(SimpleNamespace(current_device=lambda: 1), "3") is None
    assert _observed_device(SimpleNamespace(current_device=lambda: 1), "3,5") == 5


def _cpu_kernelbench(monkeypatch, value, reference):
    indices = []

    def inputs(definition, workload, device, seed):
        assert seed == 33 and device == "npu:0"
        return [value.clone()]

    class Evaluator:
        def build_baseline(self, definition, workload, device, config):
            indices.append(config.case_index)
            x = inputs(definition, workload, device, config.seed)
            api = sys.modules["npu_kernelbench.evaluator.default"]
            return SimpleNamespace(inputs=x, outputs=api._run_reference(definition.reference, x, ["out"]))

        def evaluate(self, definition, workload, fn, baseline, config):
            equal = torch.equal(fn(*baseline.inputs), baseline.outputs[0])
            status = "PASSED" if equal else "INCORRECT_NUMERICAL"
            return SimpleNamespace(evaluation=SimpleNamespace(status=status, log=""))

    modules = {
        "cli.config": {"BenchmarkConfig": lambda seed=33, **kw: SimpleNamespace(seed=seed, case_index=0)},
        "data.workload": {"Workload": SimpleNamespace(model_validate=lambda row: SimpleNamespace(**row))},
        "evaluator.default": {"DefaultEvaluator": Evaluator, "_run_reference": lambda fn, args, keys: [fn(*args)]},
    }
    for module, values in modules.items():
        monkeypatch.setitem(sys.modules, "npu_kernelbench." + module, SimpleNamespace(**values))
    monkeypatch.setitem(sys.modules, "torch_npu", SimpleNamespace())
    monkeypatch.setattr(torch, "npu", SimpleNamespace(synchronize=lambda: None, current_device=lambda: 0), raising=False)
    loaded = []
    monkeypatch.setattr(torch.ops, "load_library", loaded.append)
    monkeypatch.setenv("ASCEND_RT_VISIBLE_DEVICES", "2")
    monkeypatch.setenv("ASCEND_LAUNCH_BLOCKING", "0")
    definition = SimpleNamespace(name="Alias", reference=reference, inputs={"x": {}}, outputs={"out": {}})
    solution = SimpleNamespace(get_entry_path=lambda: "main.py", get_entry_symbol=lambda: "run")
    return definition, solution, loaded, indices


def _cpu_probes(monkeypatch, tmp_path, value, reference, candidate_code):
    """Run the actual probe helper on CPU with only the external device APIs replaced."""
    definition, solution, loaded, indices = _cpu_kernelbench(monkeypatch, value, reference)
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources/main.py").write_text(candidate_code)
    (tmp_path / "workload.jsonl").write_text('{"uuid":"alias"}\n')
    (tmp_path / "case_indices.json").write_text('{"alias":7}')
    (tmp_path / "config.json").write_text("{}")
    library = tmp_path / "kernel.so"
    library.write_bytes(b"test-only")
    (tmp_path / "build_id.txt").write_text("v1:9:12345", encoding="utf-8")
    probe(tmp_path, definition, solution, independent=False)
    probe(tmp_path, definition, solution, independent=True)
    assert loaded == [str(library)] * 2
    assert indices == [7, 7]
    shared, separate = map(json.loads, (tmp_path / "traces.jsonl").read_text().splitlines())
    meta = separate["provenance"]
    assert meta["independent_inputs"] and meta["device"] == 2 and meta["seed"] == 33
    assert meta["library_id"] == "v1:9:12345"
    assert meta["input_fingerprint"] == shared["provenance"]["input_fingerprint"]
    return shared, separate


@pytest.mark.parametrize("named", [False, True])
def test_oracle_markers_use_declared_order_and_preserve_unmarked_arguments(named):
    definition = SimpleNamespace(inputs={"beta": {}, "k": {}, "g": {}, "size": {}})
    beta = torch.zeros((3, 2, 2), dtype=torch.bfloat16).transpose(0, 1)
    k, g = torch.zeros(2), torch.ones(2)
    inputs = {"k": k, "g": g, "beta": beta, "size": 7} if named else (beta, k, g, 7)
    device._apply_markers(inputs, definition, [
        {"input": "beta", "value": 0.5, "axis": 1}, {"input": "1", "value": 1},
        {"input": "g", "value": 0},
    ])
    assert beta.tolist() == [[[0.5, 0.5], [1.5, 1.5], [2.5, 2.5]]] * 2
    assert k.tolist() == [1, 1] and g.tolist() == [0, 0]
    assert (inputs["size"] if named else inputs[3]) == 7


@pytest.mark.parametrize("target", ["missing", "3", "integer", "0"])
def test_invalid_or_duplicate_marker_is_not_partially_applied(target):
    inputs = {"x": torch.zeros(2), "integer": torch.ones(2, dtype=torch.int32)}
    with pytest.raises(ValueError, match="oracle marker"):
        device._apply_markers(inputs, None, [
            {"input": "x", "value": 1}, {"input": target, "value": 2},
        ])
    assert inputs["x"].tolist() == [0, 0]


def test_oracle_trials_mark_both_copies_and_leave_replay_untouched(task, tmp_path, monkeypatch):
    workspace, _ = task
    artifacts.save(workspace / "config.json", {"seed": 33})
    candidate(workspace)
    (workspace / "sources/main.py").write_text("def run(x): return x + 1")
    root = tmp_path / "controlled"
    root.mkdir()
    artifacts.save(root / "card.json", task_card(*task, ""))
    version = artifacts.freeze(root, workspace, "t", "", None)["version"]
    build_dir = root / "builds" / version["id"]
    build_dir.mkdir(parents=True)
    artifacts.save(build_dir / "observation.json", {"status": "completed"})
    (build_dir / "kernel.so").write_bytes(b"test-only")
    seen, leases = [], []

    def reference(x):
        seen.append(x.clone())
        return x.add_(1)

    value = torch.zeros(2, 3)
    definition, solution, loaded, indices = _cpu_kernelbench(monkeypatch, value, reference)
    for module, name, model in [("definition", "Definition", definition), ("solution", "Solution", solution)]:
        validator = SimpleNamespace(model_validate=lambda data, model=model: model)
        monkeypatch.setitem(sys.modules, "npu_kernelbench.data." + module, SimpleNamespace(**{name: validator}))

    def lease(*args):
        leases.append(args)
        return nullcontext(2)

    def process(kb, directory, runtime, action, timeout, overrides):
        for key, val in overrides.items():
            monkeypatch.setenv(key, val)
        monkeypatch.setattr(sys, "argv", ["device.py", action, str(directory), str(timeout)])
        device.main()
        return 0, 0.1

    monkeypatch.setattr(bridge, "_lease", lease)
    monkeypatch.setattr(bridge, "_device_process", process)
    trial = {"uuids": ["case-8"], "independent": True, "sync": "async"}
    markers = [{"input": "x", "value": 2, "axis": 1}]
    marked = {**trial, "markers": markers, "sync": "blocking"}
    batch = {**trial, "uuids": ["case-8", "case-2"]}
    invalid = {**trial, "markers": [{"input": "0", "value": 1, "axis": 2}]}
    args = root, tmp_path, tmp_path, version
    for bad in [{**batch, "markers": markers}, {**trial, "independent": False},
                {**trial, "uuids": ["case-8", "case-8"]}, {**trial, "uuids": ["unknown"]},
                {**trial, "markers": []}, {**trial, "markers": [{"input": "x", "value": True}]},
                {**trial, "markers": [{"input": "x", "value": float("nan")}]},
                {**trial, "markers": [{"input": "x", "value": 1, "axis": -1}]}]:
        with pytest.raises(ValueError):
            bridge.run_probes(*args, "oracle_probe", {"trials": [trial, bad], "timeout": 10})
    with pytest.raises(ValueError, match="oracle_probe"):
        bridge.run_probes(*args, "replay", {"trials": [marked], "timeout": 10})
    assert not leases

    result = bridge.run_probes(*args, "oracle_probe", {
        "trials": [marked, invalid, batch], "timeout": 10, "required_device": 2,
    })
    assert leases == [("fast", "oracle_probe", 2)]
    first, failed, plain = result["records"]
    assert first["kind"] == "oracle_probe" and first["markers"] == markers
    row = first["rows"][0]
    assert row["status"] == "PASSED" and row["sync"] == "blocking" and row["device"] == 2
    assert row["markers"] == markers and "oracle_markers" in row["input_source"]
    assert row["independent_inputs"] and not row["input_risk"]
    assert seen[0].tolist() == [[2, 3, 4]] * 2
    assert row["input_fingerprint"] == _input_fingerprint([seen[0]])
    error = failed["rows"][0]
    assert error["status"] == "RUNTIME_ERROR" and error["phase"] == "reference"
    assert error["markers"] == invalid["markers"] and "axis 2 out of range" in error["log"]
    assert plain["order"] == batch["uuids"]
    replay = bridge.run_probes(*args, "replay", {"trials": [trial], "timeout": 10})["records"][0]
    assert indices == [7, 7, 7, 1, 7] and len(set(loaded)) == 4
    assert len(seen) == 4 and all(torch.equal(x, value) for x in seen[1:])
    for normal in [*plain["rows"], *replay["rows"]]:
        assert normal["status"] == "PASSED" and normal["sync"] == "async"
        assert normal["input_source"] == "KernelBench.build_baseline" and "markers" not in normal
        assert normal["input_fingerprint"] == _input_fingerprint([value])


@pytest.mark.parametrize("phase", ["reference", "evaluation"])
def test_fast_probe_preserves_phase_without_a_verdict_on_interruption(monkeypatch, tmp_path, phase):
    folder = tmp_path / "fast-attempt"
    folder.mkdir()

    def reference(x):
        if phase == "reference":
            raise SystemExit(143)
        return x.clone()

    with pytest.raises(SystemExit, match="143"):
        _cpu_probes(monkeypatch, folder, torch.ones(2), reference, "def run(x): raise SystemExit(143)")
    assert json.loads((folder / "progress.json").read_text()) == {"uuid": "alias", "phase": phase}
    assert not (folder / "traces.jsonl").exists()


def test_device_probe_rechecks_shared_input_pass_on_independent_tensors(monkeypatch, tmp_path):
    shared, separate = _cpu_probes(
        monkeypatch, tmp_path, torch.tensor([[1, 2]], dtype=torch.bfloat16), lambda x: x,
        "def run(x):\n    x[0, 1] += 7\n    return x\n",
    )
    assert shared["evaluation"]["status"] == "PASSED" and shared["provenance"]["input_risk"]
    assert separate["evaluation"]["status"] == "INCORRECT_NUMERICAL"
    assert separate["evaluation"]["error_details"] == [
        {"output": 0, "coordinate": [0, 1], "actual": 9.0, "reference": 2.0, "nonfinite": 0,
         "numel": 2, "exact_unequal_by_flat_chunk": [0, 1]}
    ]


def test_view_write_outside_sample_triggers_independent_check(monkeypatch, tmp_path):
    def reference(x):
        tile = x[16:32]
        tile *= 2
        return x.clone()

    shared, separate = _cpu_probes(
        monkeypatch, tmp_path, torch.ones(131072), reference, "def run(x): return x + 0",
    )
    assert shared["evaluation"]["status"] == "PASSED"
    assert shared["provenance"]["input_risk"]
    assert separate["evaluation"]["status"] == "INCORRECT_NUMERICAL"
    assert separate["evaluation"]["error_details"][0]["coordinate"] == [16]
    assert not separate["provenance"]["input_risk"]


def test_candidate_write_outside_sample_is_recorded(monkeypatch, tmp_path):
    shared, separate = _cpu_probes(
        monkeypatch, tmp_path, torch.ones(1024), lambda x: x.clone(),
        "def run(x):\n    result = x.clone()\n    x[16:32] *= 2\n    return result\n",
    )
    for trial in (shared, separate):
        assert trial["evaluation"]["status"] == "PASSED"
        assert trial["provenance"]["input_risk"]


def test_inference_tensors_without_version_counters_still_use_fingerprints(monkeypatch, tmp_path):
    with torch.inference_mode():
        shared, separate = _cpu_probes(
            monkeypatch, tmp_path, torch.ones(128), lambda x: x.clone(), "def run(x): return x + 0",
        )
    for trial in (shared, separate):
        assert trial["evaluation"]["status"] == "PASSED"
        assert not trial["provenance"]["input_risk"]


@pytest.mark.parametrize("named", [False, True])
def test_native_baseline_prepares_custom_inputs_before_isolating_reference(monkeypatch, named):
    reference_args = []

    def reference(code, inputs, output_names, *, device):
        assert code == "custom" and output_names == ["out"] and device == "cpu"
        assert isinstance(inputs, dict if named else list)
        tensor, optional, sizes = inputs.values() if named else inputs
        assert optional is None and sizes == [0, 6, 13, 26]
        reference_args.append(inputs)
        sizes.append(42)
        tensor.add_(3)
        return {"out": tensor}

    api = SimpleNamespace(_run_reference=reference)
    monkeypatch.setitem(sys.modules, "npu_kernelbench.evaluator.default", api)
    definition = SimpleNamespace(reference="custom", custom_inputs_entrypoint="make_inputs")

    class Evaluator:
        def build_baseline(self, definition, workload, device, config):
            # The evaluator owns any distribution-specific preparation. A direct
            # gen_inputs call would bypass this and lose the optional argument.
            assert definition.custom_inputs_entrypoint == "make_inputs"
            values = {"q": torch.tensor([config.seed]), "optional": None, "lengths": [0, 6, 13, 26]}
            if named:
                inputs = values
                result = api._run_reference(definition.reference, inputs=inputs, output_names=["out"], device=device)
            else:
                inputs = list(values.values())
                result = api._run_reference(definition.reference, inputs, ["out"], device=device)
            return SimpleNamespace(inputs=inputs, outputs=result, workload_uuid=workload)

    args = Evaluator(), definition, "custom-1", "cpu", SimpleNamespace(seed=33)
    shared, initial = _baseline(*args, independent=False)
    separate, copied = _baseline(*args, independent=True)
    assert shared.workload_uuid == separate.workload_uuid == "custom-1"
    assert api._run_reference is reference
    assert _shares(shared.inputs, shared.outputs) and not _shares(separate.inputs, separate.outputs)
    assert not _shares(reference_args[1], separate.inputs)
    assert initial[0] == copied[0] == _input_fingerprint(separate.inputs) != _input_fingerprint(shared.inputs)
    assert shared.outputs["out"].item() == separate.outputs["out"].item() == 36


def test_independent_reference_hook_is_restored_on_failure_and_cannot_be_skipped(monkeypatch):
    def fail(code, inputs):
        raise RuntimeError("bad inputs")

    api = SimpleNamespace(_run_reference=fail)
    monkeypatch.setitem(sys.modules, "npu_kernelbench.evaluator.default", api)
    evaluator = SimpleNamespace(build_baseline=lambda *args: api._run_reference("code", [1]))
    with pytest.raises(RuntimeError, match="bad inputs"):
        _baseline(evaluator, None, None, "cpu", None, True)
    assert api._run_reference is fail
    evaluator.build_baseline = lambda *args: SimpleNamespace(inputs=[1], outputs=[1])
    with pytest.raises(ValueError, match="did not expose reference inputs"):
        _baseline(evaluator, None, None, "cpu", None, True)


def test_trace_metadata_never_invents_loaded_library_from_candidate_id(task, tmp_path):
    trace = tmp_path / "traces.jsonl"
    trace.write_text('{"uuid":"case-1","candidate_id":"short","evaluation":{"status":"PASSED"}}\n'
                     'invalid\n{"uuid":"case-2","workload":{"uuid":"case-3"},"evaluation":{"status":"PASSED"}}\n')
    rows, errors = read_traces(trace, task_card(*task, ""), device=0, sync="async")
    assert errors == [2, 3]
    assert {"library_id", "input_fingerprint", "input_source", "sync", "seed", "device"} <= set(rows[0]["missing"])
    assert rows[0]["device"] is None
    assert rows[0]["requested"] == {"seed": 200, "sync": "async", "device": 0}


def test_nonfinite_numeric_error_is_preserved_in_original_and_serializable_in_observation(task, tmp_path):
    trace = tmp_path / "traces.jsonl"
    trace.write_text('{"uuid":"case-1","evaluation":{"status":"INCORRECT_NUMERICAL",'
                     '"correctness":{"max_abs":Infinity,"max_rel":NaN}}}\n')
    rows, errors = read_traces(trace, task_card(*task, ""), device=None, sync=None)
    assert not errors
    assert rows[0]["correctness"] == {"max_abs": "inf", "max_rel": "nan"}
    json.dumps(rows, allow_nan=False)
    assert '"max_rel":NaN' in trace.read_text()


def candidate(task: Path):
    (task / "sources").mkdir()
    (task / "sources/main.py").write_text("def run(x): return x")
    artifacts.save(task / "solution_spec.json", {"name": "test", "definition": "DifferentTitle",
                   "entry_point": "sources/main.py::run", "sources": [{"path": "sources/main.py"}]})


@pytest.mark.parametrize("method, paths", [
    ("cmake", ["op_host/host.cpp", "op_kernel/kernel.cpp"]),
    ("bisheng", ["kernel.asc"]),
])
def test_build_preflight_accepts_both_layouts_and_ignores_undeclared_drafts(task, tmp_path, method, paths):
    workspace, _ = task
    candidate(workspace)
    spec = artifacts.read(workspace / "solution_spec.json")
    spec["spec"] = {"build_method": method}
    (workspace / "sources/unused.cpp").write_text("// SEAM_TODO")
    for name in paths:
        path = workspace / "sources" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("void launch();")
        spec["sources"].append({"path": "sources/" + name})
    artifacts.save(workspace / "solution_spec.json", spec)
    result = artifacts.freeze(tmp_path / "controlled", workspace, "t", "", None)
    payload = artifacts.read(Path(result["version"]["snapshot"]) / "solution.json")
    assert payload["spec"]["build_method"] == method
    assert [s["path"] for s in payload["sources"]] == ["main.py", *paths]


def test_cpu_reference_detects_indirect_alias_and_requires_independent_validation(task, tmp_path):
    workspace, definition = task
    definition["reference"] = "def run(x):\n    alias = x[:, 0]\n    return alias"
    artifacts.save(workspace / "definition.json", definition)
    observation = sample(task_card(workspace, definition, ""))
    assert observation["reference_aliases_inputs"] and observation["input_risk"]
    assert not observation["input_mutated"]
    candidate(workspace)
    (workspace / "sources/main.py").write_text("def run(x): return x + 1")
    root = tmp_path / "controlled"
    root.mkdir()
    artifacts.save(root / "research.json", {"reference": observation})
    version = artifacts.freeze(root, workspace, "t", "", None)["version"]
    assert version["input_risk"]
    assert "task_sha256" not in version and "source_sha256" not in version


def test_freeze_syntax_diagnostic_rollback_and_publish(task, tmp_path):
    workspace, _ = task
    candidate(workspace)
    root = tmp_path / "controlled"
    root.mkdir()
    version = artifacts.freeze(root, workspace, "t", "", None)["version"]
    (workspace / "sources/main.py").write_text("def run(x):\n    return (\n")
    bad = artifacts.freeze(root, workspace, "t", "", version)
    assert "diagnostic" in bad and bad["diagnostic"]["file"] == "sources/main.py"
    restored = artifacts.rollback(root, workspace, "t", version)
    assert restored["restored"] == version["candidate_sha256"]
    assert (workspace / "sources/main.py").read_text() == "def run(x): return x"
    artifacts.clean_rebuild(root, workspace, "t", version, root / "verify", "")
    published = artifacts.publish(root, workspace, "t", version)
    assert published["candidate_sha256"] == version["candidate_sha256"]
    assert (workspace / "solution.json").is_file()
    with pytest.raises(ValueError, match="already occupied"):
        artifacts.publish(root, workspace, "t", version)


def test_spec_cannot_import_a_public_input_or_linked_external_file(task, tmp_path):
    workspace, _ = task
    candidate(workspace)
    root = tmp_path / "controlled"
    root.mkdir()
    spec = artifacts.read(workspace / "solution_spec.json")
    spec["sources"].append({"path": "definition.json"})
    artifacts.save(workspace / "solution_spec.json", spec)
    assert "only paths" in artifacts.freeze(root, workspace, "t", "", None)["error"]
    (workspace / "sources/bad").symlink_to(tmp_path / "outside")
    assert "linked source" in artifacts.freeze(root, workspace, "t", "", None)["error"]


def test_type_checks_follow_exact_local_sdk_overload_only(tmp_path, index):
    from scripts import probe_ascendc_overloads as probes
    from workflow.controlled.knowledge import pin_type_checks

    index.update(toolkit=str(tmp_path), target_version="local")
    for rel in probes.HEADERS:
        header = tmp_path / rel
        header.parent.mkdir(parents=True, exist_ok=True)
        header.write_text("")
    rel = probes.HEADERS[0]
    header = tmp_path / rel
    header.write_text("template <typename T>\n"
                      "__aicore__ inline void Func(const LocalTensor<T>& a, const LocalTensor<T>& b, "
                      "const int32_t& n);\ninline void Func(int x);\n")
    with sqlite3.connect(index["path"]) as db:
        db.execute("INSERT INTO symbols VALUES(6,'Func','func','func',?,'',1,'local','void Func();')", (rel,))
    path = tmp_path / "probe.json"
    data = {"soc": "Ascend910B2C", "arch": "dav-c220-vec", "sdk": "local",
            "headers": probes.header_hashes(tmp_path),
            "rows": [{"header_path": rel, "line_no": 1, "name": "Func",
                      "compiled": ["float", "PRIVATE_SOLUTION"], "rejected": ["int16_t"],
                      "stderr": "PRIVATE_SOLUTION"}]}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="SDK or device"):
        pin_type_checks(index, "other", path)
    with pytest.raises(ValueError, match="SDK or device"):
        pin_type_checks({**index, "target_version": "old"}, data["soc"], path)
    pin_type_checks(index, data["soc"], path)
    rows = lookup(index, "symbol", "Func")["results"]
    assert rows[0]["type_check"] == {"compiled": ["float"], "rejected": ["int16_t"]}
    assert "type_check" not in rows[1] and "PRIVATE_SOLUTION" not in json.dumps(index)
    header.write_text("// changed\n" + header.read_text())
    with pytest.raises(ValueError, match="different interface"):
        pin_type_checks(index, data["soc"], path)


def test_diagnostic_unequal_counts_are_bounded_and_show_nonfinite_and_local_errors():
    original = torch.arange(10, dtype=torch.float32)
    got = original.clone()
    got[0] = float("nan")
    got[2] += 1e-6
    got[-1] = 0
    row = error_details([got], [original])[0]
    assert row["coordinate"] == [0] and row["actual"] == "nan" and row["nonfinite"] == 1
    assert row["numel"] == 10 and row["exact_unequal_by_flat_chunk"] == [2, 0, 0, 1]
    assert json.loads(json.dumps(row, allow_nan=False)) == row
    b = torch.zeros(128, 256, dtype=torch.bfloat16).T
    a = torch.ones_like(b)
    assert error_details([a], [b])[0]["exact_unequal_by_flat_chunk"] == [8192] * 4
    assert error_details([torch.tensor(0)], [torch.tensor(0)])[0]["exact_unequal_by_flat_chunk"] == [0]


@pytest.mark.parametrize("filename", ["acl_base.h", "acl_base_rt.h"])
def test_host_query_result_and_constant_come_from_local_acl(tmp_path, index, filename):
    header = tmp_path / "include" / "acl" / filename
    header.parent.mkdir(parents=True)
    header.write_text("typedef int aclError;\nstatic const int ACL_SUCCESS = 0;\n"
                      "static const int ACL_OTHER = 42;\nstatic const int ACL_SUCCESS = PRIVATE_SOLUTION();\n")
    index.update(toolkit=str(tmp_path), target_version="local")
    alias, = lookup(index, "symbol", "aclError")["results"]
    status, = lookup(index, "symbol", "ACL_SUCCESS")["results"]
    assert alias["signature"] == "typedef int aclError;" and alias["line_no"] == 1
    assert status["signature"] == "static const int ACL_SUCCESS = 0;" and status["line_no"] == 2
    assert status["header_path"] == f"include/acl/{filename}" and status["origin"] == "target_header"
    assert not lookup(index, "symbol", "ACL_OTHER")["results"]
    assert not lookup(index, "symbol", "aclSuccess")["results"]


def test_host_acl_queries_read_only_declared_runtime_interfaces(tmp_path, index):
    header = tmp_path / "include/acl/acl_rt.h"
    header.parent.mkdir(parents=True)
    header.write_text(
        "typedef enum {\n    ACL_DEV_ATTR_VECTOR_CORE_NUM = 201, // PRIVATE_SOLUTION\n"
        "    ACL_DEV_ATTR_UNRELATED = 32,\n} aclrtDevAttr;\n"
        "ACL_FUNC_VISIBILITY aclError aclrtGetDeviceInfo(uint32_t deviceId, aclrtDevAttr attr, int64_t* value);\n"
        "ACL_FUNC_VISIBILITY aclError aclrtGetDevice(int32_t* value) { PRIVATE_SOLUTION(); }\n"
    )
    index.update(toolkit=str(tmp_path), target_version="local")
    fn = lookup(index, "symbol", "aclrtGetDeviceInfo")["results"]
    assert len(fn) == 1 and fn[0]["line_no"] == 5 and fn[0]["origin"] == "target_header"
    value = lookup(index, "symbol", "aclrtDevAttr")["results"][0]
    assert "VECTOR_CORE_NUM" in value["signature"] and value["partial"]
    assert "PRIVATE_SOLUTION" not in json.dumps(value) and "UNRELATED" not in value["signature"]
    assert not lookup(index, "symbol", "aclrtGetDevice")["results"]


def test_device_event_types_are_distinct_and_only_unconditional_enumerators_are_visible(tmp_path, index):
    index.update(toolkit=str(tmp_path), target_version="local")
    base = tmp_path / f"{platform.machine()}-linux/ascendc/include/basic_api/impl"
    base.mkdir(parents=True)
    (base / "kernel_event.h").write_text(
        "namespace AscendC {\nenum class HardEvent : uint8_t {\n"
        "    MTE2_V, // PRIVATE_SOLUTION\n    V_MTE2,\n};\nvoid PRIVATE_SOLUTION();\n}\n"
    )
    (base / "kernel_tensor_base.h").write_text(
        "namespace AscendC {\nusing TBufHandle = uint8_t*;\nusing TEventID = int8_t;\n"
        "using PRIVATE_SOLUTION = int;\n}\n"
    )
    compiler = tmp_path / "tools/ccec_compiler/lib/clang/15/include"
    compiler.mkdir(parents=True)
    (compiler / "cce_aicore_intrinsics.h").write_text(
        "typedef enum { PRIVATE_SOLUTION, } other_t;\n"
        "typedef enum {\n    PIPE_V = 0, // {PRIVATE_SOLUTION}\n    PIPE_MTE2,\n"
        "#if TEST\n    PRIVATE_SOLUTION,\n#endif\n} pipe_t;\n"
    )
    event, = lookup(index, "symbol", "AscendC::HardEvent")["results"]
    alias, = lookup(index, "symbol", "TEventID")["results"]
    pipe, = lookup(index, "symbol", "pipe_t")["results"]
    assert "MTE2_V" in event["signature"] and not event["partial"] and event["line_no"] == 2
    assert alias["signature"] == "using TEventID = int8_t;" and alias["scope"] == "AscendC"
    assert "PIPE_MTE2" in pipe["signature"] and pipe["partial"] and pipe["line_no"] == 8
    assert "PRIVATE_SOLUTION" not in json.dumps([event, alias, pipe])
    assert not lookup(index, "symbol", "PRIVATE_SOLUTION")["results"]


def test_matrix_type_exposes_only_template_parameters_from_the_named_header(tmp_path, index):
    index.update(toolkit=str(tmp_path), target_version="local")
    path = tmp_path / f"{platform.machine()}-linux/ascendc/include/highlevel_api/impl/matmul/utils/matmul_type_def.h"
    path.parent.mkdir(parents=True)
    path.write_text(
        "namespace AscendC {\ntemplate <TPosition P, CubeFormat F, typename T,\n"
        "          bool TRANS = false, LayoutMode L = LayoutMode::NONE>\n"
        "struct MatmulType {\n    void PRIVATE_SOLUTION() {}\n};\n"
        "struct MatmulTypeWithScale { int PRIVATE_SOLUTION; };\n}\n"
    )
    row, = lookup(index, "symbol", "MatmulType")["results"]
    assert row["origin"] == "target_header" and row["line_no"] == 4 and row["partial"]
    assert row["signature"].endswith("LayoutMode::NONE> struct MatmulType;")
    assert "{" not in row["signature"] and "PRIVATE_SOLUTION" not in json.dumps(row)
    assert not lookup(index, "symbol", "MatmulTypeWithScale")["results"]


def test_matrix_tiling_and_global_format_declarations_are_not_interchangeable(index):
    with sqlite3.connect(index["path"]) as db:
        for number, (file, value) in enumerate([("matmul_config.h", "ND"), ("matmul_tiling_base.h", "NZ")], 6):
            db.execute("INSERT INTO symbols VALUES(?, 'CubeFormat','cubeformat','enum',?,'/private',3,'8.3.RC1',?)",
                       (number, f"highlevel_api/lib/matrix/matmul/{file}", "enum class CubeFormat { " + value + " };"))
    rows = lookup(index, "symbol", "CubeFormat")["results"]
    assert {row["scope"] for row in rows} == {"global", "matmul_tiling"}
    assert not lookup(index, "symbol", "AscendC::CubeFormat")["results"]
    item, = lookup(index, "symbol", "matmul_tiling::CubeFormat")["results"]
    assert item["scope"] == "matmul_tiling" and "NZ" in item["signature"]
