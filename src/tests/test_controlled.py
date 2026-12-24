"""CPU-only task, retrieval, diagnostic and publication contracts for Controlled."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from eval.task_config import ensure_task_config
from workflow.controlled import artifacts
from workflow.controlled.context import (
    changed_branches,
    collect_knowledge,
    lookup,
    pin_index,
    select_cases,
    task_card,
)
from workflow.controlled.device import _clone, _input_digest, _observed_device, _shares, error_details, probe
from workflow.controlled.evidence import compile_error, read_traces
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
            CREATE TABLE symbols(id INTEGER PRIMARY KEY, name, name_lower, kind, header_path,
                                 abs_path, line_no, cann_version, signature);
            INSERT INTO symbols VALUES(1,'SetHF32','sethf32','func','matmul.h','/test/matmul.h',
                                       15,'8.3.RC1','SetHF32(bool)');
            INSERT INTO symbols VALUES(2,'SetHF32','sethf32','func','other.h','/test/other.h',
                                       47,'8.3.RC1','SetHF32(int mode)');
            CREATE TABLE examples(id INTEGER PRIMARY KEY, repo, op_name, op_name_lower, role,
                                  rel_path, abs_path, api_calls, preview);
            INSERT INTO examples VALUES(1,'cann-samples','MatmulCustomMultiCore','matmulcustommulticore',
                                        'kernel','k.cpp','/test/k.cpp','SetHF32','Kernel snippet');
            INSERT INTO examples VALUES(2,'cann-samples','MatmulCustomMultiCore','matmulcustommulticore',
                                        'host','h.cpp','/test/h.cpp','GetTiling','Host snippet');
        """)
    return pin_index(db)


def test_uuid_card_prefers_reference_semantics_and_preserves_overloads_and_provenance(task, index):
    root, definition = task
    card = task_card(root, definition, "")
    assert card["cases"]["case-2"]["inputs"]["x"]["shape"] == [1, 2, 2]
    assert card["cases"]["case-2"]["original"]["axes"] == {"K": 2}
    assert card["cases"]["case-2"]["tolerance"] == {"rtol": 0.01}
    examples, docs = collect_knowledge(card, index)
    assert examples["query"] == "Matmul"
    assert {entry["role"] for entry in examples["results"]} == {"kernel", "host"}
    assert "float32 ND" in docs["query"]
    assert examples["results"][0]["op_name"] == "MatmulCustomMultiCore"
    assert examples["index_sha256"] == artifacts.sha(Path(index["path"]))
    assert examples["conditions"]["layouts"] == ["ND"]
    overloads = lookup(index, "symbol", "AscendC::SetHF32")
    assert {entry["signature"] for entry in overloads["results"]} == {"SetHF32(bool)", "SetHF32(int mode)"}
    assert {entry["line_no"] for entry in overloads["results"]} == {15, 47}
    assert overloads["cann_version"] == "8.3.RC1"
    assert sample(card)["outputs"][0]["shape"] == [1, 1, 1]


def test_missing_and_changed_index(task, tmp_path: Path, index):
    missing = pin_index(tmp_path / "missing.sqlite")
    result = lookup(missing, "symbol", "SetHF32")
    assert result["missing"] == "kb.sqlite" and result["index_sha256"] is None
    assert result["fallback_cards"][0]["source_path"].endswith(".md")
    unmatched = lookup(missing, "symbol", "UnrelatedUnknownSymbol")
    assert not unmatched["card_match"] and unmatched["available_cards"]
    Path(index["path"]).write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        lookup(index, "search", "Matmul")


def test_index_pin_includes_the_manifest_even_if_database_is_unchanged(index):
    Path(index["path"]).with_name("manifest.json").write_text('{"version":"other"}')
    with pytest.raises(ValueError, match="changed"):
        lookup(index, "example", "Matmul")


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
    assert error["options"] and error["arguments"]


def test_independent_tensor_snapshot_catches_inplace_alias_and_reports_both_values():
    x = torch.tensor([[1.0, 2.0], [3.0, 4.0]])
    original = _clone([x])
    assert _shares([x], x[0])
    assert not _shares([x], original)
    assert _input_digest([x]) == _input_digest(original)
    x[1, 1] = -99
    assert _input_digest([x]) != _input_digest(original)
    assert error_details([x], original) == [
        {"coordinate": [1, 1], "output": 0, "actual": -99.0, "reference": 4.0, "nonfinite": 0}
    ]


def test_observed_device_requires_a_runtime_index_and_visible_mapping():
    assert _observed_device(SimpleNamespace(), "3") is None
    assert _observed_device(SimpleNamespace(current_device=lambda: 0), "") is None
    assert _observed_device(SimpleNamespace(current_device=lambda: 1), "3") is None
    assert _observed_device(SimpleNamespace(current_device=lambda: 1), "3,5") == 5


def test_device_probe_rechecks_shared_input_pass_on_independent_tensors(monkeypatch, tmp_path):
    """Run the actual probe helper on CPU with only the external device APIs replaced."""
    def inputs(definition, workload, device, seed):
        assert seed == 33 and device == "npu:0"
        return [torch.tensor([[1, 2]], dtype=torch.bfloat16)]

    class Evaluator:
        def build_baseline(self, definition, workload, device, config):
            x = inputs(definition, workload, device, config.seed)
            return SimpleNamespace(inputs=x, outputs=x)

        def evaluate(self, definition, workload, fn, baseline, config):
            equal = torch.equal(fn(*baseline.inputs), baseline.outputs[0])
            status = "PASSED" if equal else "INCORRECT_NUMERICAL"
            return SimpleNamespace(evaluation=SimpleNamespace(status=status, log=""))

    modules = {
        "cli.config": {"BenchmarkConfig": lambda seed=33, **kw: SimpleNamespace(seed=seed)},
        "data.workload": {"Workload": SimpleNamespace(model_validate=lambda row: SimpleNamespace(**row))},
        "evaluator.default": {"DefaultEvaluator": Evaluator, "_run_reference": lambda code, args, keys: args},
        "evaluator.evaluator": {"BaselineHandle": SimpleNamespace},
        "evaluator.generator": {"gen_inputs": inputs},
    }
    for module, values in modules.items():
        monkeypatch.setitem(sys.modules, "npu_kernelbench." + module, SimpleNamespace(**values))
    monkeypatch.setitem(sys.modules, "torch_npu", SimpleNamespace())
    monkeypatch.setattr(torch, "npu", SimpleNamespace(synchronize=lambda: None, current_device=lambda: 0), raising=False)
    loaded = []
    monkeypatch.setattr(torch.ops, "load_library", loaded.append)
    monkeypatch.setenv("ASCEND_RT_VISIBLE_DEVICES", "2")
    monkeypatch.setenv("ASCEND_LAUNCH_BLOCKING", "0")
    definition = SimpleNamespace(name="Alias", reference="def run(x): return x", outputs={"out": {}})
    solution = SimpleNamespace(get_entry_path=lambda: "main.py", get_entry_symbol=lambda: "run")
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources/main.py").write_text("def run(x):\n    x[0, 1] += 7\n    return x\n")
    (tmp_path / "workload.jsonl").write_text('{"uuid":"alias"}\n')
    (tmp_path / "config.json").write_text("{}")
    library = tmp_path / "kernel.so"
    library.write_bytes(b"test-only")
    probe(tmp_path, definition, solution, independent=False)
    probe(tmp_path, definition, solution, independent=True)
    assert loaded == [str(library)] * 2
    shared, separate = map(json.loads, (tmp_path / "traces.jsonl").read_text().splitlines())
    assert shared["evaluation"]["status"] == "PASSED" and shared["provenance"]["input_risk"]
    assert separate["evaluation"]["status"] == "INCORRECT_NUMERICAL"
    assert separate["evaluation"]["error_details"] == [
        {"output": 0, "coordinate": [0, 1], "actual": 9.0, "reference": 2.0, "nonfinite": 0}
    ]
    meta = separate["provenance"]
    assert meta["independent_inputs"] and meta["device"] == 2 and meta["seed"] == 33
    assert meta["library_sha256"] == artifacts.sha(library)
    assert meta["input_sha256"] == shared["provenance"]["input_sha256"]


def test_trace_metadata_never_invents_loaded_library_from_candidate_id(task, tmp_path):
    trace = tmp_path / "traces.jsonl"
    trace.write_text('{"uuid":"case-1","candidate_id":"short","evaluation":{"status":"PASSED"}}\n'
                     'invalid\n{"uuid":"case-2","workload":{"uuid":"case-3"},"evaluation":{"status":"PASSED"}}\n')
    rows, errors = read_traces(trace, task_card(*task, ""), device=0, sync="async")
    assert errors == [2, 3]
    assert {"library_sha256", "input_sha256", "input_source", "sync", "seed", "device"} <= set(rows[0]["missing"])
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
    artifacts.save(root / "authority.json", {"run_id": "t", "paused": False, "route": "pack"})
    artifacts.save(root / "research.json", {"reference": observation})
    version = artifacts.freeze(root, workspace, "t", "", None)["version"]
    assert version["input_risk"]


def test_host_pause_rejects_pack_rebuild_rollback_and_publication_even_if_called_directly(task, tmp_path):
    workspace, _ = task
    candidate(workspace)
    root = tmp_path / "controlled"
    root.mkdir()
    policy = {"run_id": "t", "paused": False, "route": "pack"}
    artifacts.save(root / "authority.json", policy)
    version = artifacts.freeze(root, workspace, "t", "", None)["version"]
    source = workspace / "sources/main.py"
    before = source.read_bytes()
    for operation, invoke in [
        ("pack", lambda: artifacts.freeze(root, workspace, "t", "", version)),
        ("verify", lambda: artifacts.clean_rebuild(root, workspace, "t", version, root / "verify", "")),
        ("rollback", lambda: artifacts.rollback(root, workspace, "t", version)),
        ("finish", lambda: artifacts.publish(root, workspace, "t", version)),
    ]:
        artifacts.save(root / "authority.json", {**policy, "paused": True, "route": operation})
        with pytest.raises(PermissionError):
            invoke()
        assert source.read_bytes() == before
        assert not (workspace / "solution.json").exists()
    source.write_text("changed")
    with pytest.raises(ValueError, match="working tree changed"):
        artifacts.check_snapshot(root, version, workspace)


def test_spec_cannot_import_a_public_input_or_linked_external_file(task, tmp_path):
    workspace, _ = task
    candidate(workspace)
    root = tmp_path / "controlled"
    root.mkdir()
    artifacts.save(root / "authority.json", {"run_id": "t", "paused": False, "route": "pack"})
    spec = artifacts.read(workspace / "solution_spec.json")
    spec["sources"].append({"path": "definition.json"})
    artifacts.save(workspace / "solution_spec.json", spec)
    assert "only paths" in artifacts.freeze(root, workspace, "t", "", None)["error"]
    (workspace / "sources/bad").symlink_to(tmp_path / "outside")
    assert "linked source" in artifacts.freeze(root, workspace, "t", "", None)["error"]
