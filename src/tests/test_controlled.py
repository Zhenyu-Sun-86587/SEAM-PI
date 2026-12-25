"""CPU-only task, retrieval, diagnostic and publication contracts for Controlled."""
from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from eval.task_config import ensure_task_config
from workflow.controlled import artifacts, bridge, device
from workflow.controlled.context import changed_branches, select_cases, task_card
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
    return pin_index(db)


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


def test_compiler_notes_preserve_overloads_but_line_drift_is_not_progress(tmp_path: Path, index):
    spec = tmp_path / "solution.json"
    artifacts.save(spec, {"sources": [{"path": "test.cpp", "content": "tile.SetHF32(5, 4);"}]})
    def build(line):
        log = ("bisheng -I/include -std=c++17\n"
               f"test.cpp:{line}:2: error: no matching function for call to 'SetHF32'\n"
               "tile.SetHF32(5, 4);\n"
               "candidate.h:223:2: note: argument has type int\n"
               "another.cpp:1: error: second")
        return compile_error(log, spec, index)
    error = build(1)
    assert error["signature"] == build(200)["signature"]
    assert "second" not in error["first_error"]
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
        {"coordinate": [1, 1], "output": 0, "actual": -99.0, "reference": 4.0, "nonfinite": 0}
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


def test_device_probe_rechecks_shared_input_pass_on_independent_tensors(monkeypatch, tmp_path):
    shared, separate = _cpu_probes(
        monkeypatch, tmp_path, torch.tensor([[1, 2]], dtype=torch.bfloat16), lambda x: x,
        "def run(x):\n    x[0, 1] += 7\n    return x\n",
    )
    assert shared["evaluation"]["status"] == "PASSED" and shared["provenance"]["input_risk"]
    assert separate["evaluation"]["status"] == "INCORRECT_NUMERICAL"
    assert separate["evaluation"]["error_details"] == [
        {"output": 0, "coordinate": [0, 1], "actual": 9.0, "reference": 2.0, "nonfinite": 0}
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
