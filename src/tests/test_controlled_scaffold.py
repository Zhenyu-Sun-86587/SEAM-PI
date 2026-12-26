"""CPU-only tests of the Controller's initial, deliberately incomplete workspace."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.operator_constraints import preflight_operator_sources
from core.operator_solution import pack_operator_solution
from workflow.controlled.context import task_card
from workflow.controlled.scaffold import create_scaffold


def _card(task: Path, inputs: dict, rows: list[dict], outputs=("y",), policy=None) -> dict:
    definition = {
        "name": "Toy", "inputs": inputs, "outputs": {name: {} for name in outputs},
        "reference": "def run(*values): raise AssertionError('do not execute the reference')",
    }
    (task / "definition.json").write_text(json.dumps(definition))
    (task / "workload.jsonl").write_text("".join(
        json.dumps({"uuid": str(i), "inputs": row}) + "\n" for i, row in enumerate(rows)
    ))
    (task / "config.json").write_text("{}")
    return task_card(task, definition, json.dumps(policy or {}))


def test_scaffold_forwards_positional_none_and_returns_multiple_outputs(tmp_path, monkeypatch):
    inputs = {"x": {"shape": [], "dtype": "float16"}, "bias": {}, "axis": {},
              "scale": {}, "flag": {}, "mode": {}}
    row = {"mode": {"type": "scalar", "value": "a"}, "scale": {"type": "scalar", "value": 0.5},
           "axis": {"type": "scalar", "value": 2}}
    other = {**row, "bias": {"type": "random", "dtype": "float32", "shape": [3]},
             "flag": {"type": "scalar", "value": False}}
    card = _card(tmp_path, inputs, [row, other], outputs=("0", "1"))
    public = {p: p.read_bytes() for p in tmp_path.iterdir()}
    info = create_scaffold(tmp_path, card, "Ascend910B3")
    assert all(p.read_bytes() == data for p, data in public.items())
    assert info["build_method"] == "cmake" and info["unresolved_inputs"] == []
    assert info["device_api_namespace"] == "AscendC"
    host = (tmp_path / "sources/op_host/host.cpp").read_text()
    assert host.index("#include <acl/acl.h>") < host.index("NPUStream.h")
    assert "using namespace AscendC;" in (tmp_path / "sources/op_kernel/kernel.cpp").read_text()
    assert "SEAM_TODO" in info["remaining_work"] and "#include" not in json.dumps(info)
    solution = tmp_path / "solution.json"
    assert not solution.exists()
    spec = json.loads((tmp_path / "solution_spec.json").read_text())
    assert spec["definition"] == "Toy"
    files = ["main.py", "op_host/host.cpp", "op_kernel/kernel.cpp"]
    assert spec["sources"] == [{"path": f"sources/{name}"} for name in files]
    assert pack_operator_solution(solution, tmp_path)["packed"]
    packed = json.loads(solution.read_text())
    assert packed["spec"] == {
        "languages": ["ascendc"], "build_method": "cmake", "target_hardware": ["ascend910b"],
        "entry_point": "main.py::run", "destination_passing_style": False,
    }
    assert [s["path"] for s in packed["sources"]] == files
    assert preflight_operator_sources(tmp_path)["passed"]
    adapter, host, kernel = [s["content"] for s in packed["sources"]]
    op = SimpleNamespace(seam_op=lambda *args: args)
    torch = SimpleNamespace(ops=SimpleNamespace(cpp_extension_acs=op))
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "torch_npu", SimpleNamespace())
    module = {}
    exec(adapter, module)
    values = (object(), None, 2, 0.5, None, "a")
    assert module["run"](*values) == values
    assert "Tensor x, Tensor? bias, int axis, float scale, bool? flag, str mode" in host
    assert "c10::optional<at::Tensor> in_bias" in host and "in_bias->data_ptr() : nullptr" in host
    assert "int64_t in_axis" in host and "double in_scale" in host
    assert "-> (Tensor, Tensor)" in host and "return std::make_tuple(out0, out1)" in host
    assert "TORCH_LIBRARY_IMPL(cpp_extension_acs, PrivateUse1," in host
    assert "getCurrentNPUStream()" in host and "OpCommand::RunOpApi" in host
    assert "ACLRT_LAUNCH_KERNEL(seam_kernel)" in host and "aclrtlaunch_seam_kernel.h" in host
    assert "out1 = SEAM_TODO" in host and "block_dim = SEAM_TODO" in host
    assert "void seam_kernel(GM_ADDR in_x, GM_ADDR in_bias, GM_ADDR out0, GM_ADDR out1" in kernel
    assert "SEAM_TODO" in kernel


def test_variable_lists_mixed_types_and_always_missing_inputs_are_explicit(tmp_path):
    inputs = {"items": {}, "sizes": {}, "step": {}, "reserved": {}}
    rows = [{"items": {"type": "tensor_list", "shapes": [[3]] * n, "dtype": "float32"},
             "sizes": {"type": "scalar", "value": [3] * n},
             "step": {"type": "scalar", "value": 3 if n == 1 else [3, 3]}} for n in (1, 2)]
    info = create_scaffold(tmp_path, _card(tmp_path, inputs, rows), "LOCAL")
    assert info["unresolved_inputs"] == list(inputs)
    host = (tmp_path / "sources/op_host/host.cpp").read_text()
    assert "Tensor[] items, int[] sizes, Any step, Any? reserved" in host
    assert "SEAM_TODO" in host.split("run_npu(")[1].split(") {")[0]
    assert "in_items.data_ptr" not in host and "return out0;" in host


def test_policy_and_custom_inputs_with_non_identifier_names(tmp_path):
    policy = {"allowed_custom_op_prefix": ["torch.ops.aten.", "torch.ops.project.compute_"]}
    inputs = {"torch": {}, "class": {}, "other-input": {}}
    row = {key: {"type": "custom"} for key in inputs}
    card = _card(tmp_path, inputs, [row], policy=policy)
    info = create_scaffold(tmp_path, card, "Ascend910B")
    assert info["unresolved_inputs"] == list(inputs)
    assert info["custom_op"].startswith("torch.ops.project.compute_")
    host = (tmp_path / "sources/op_host/host.cpp").read_text()
    assert "TORCH_LIBRARY_FRAGMENT(project," in host and "Any arg0, Any arg1, Any arg2" in host
    assert pack_operator_solution(tmp_path / "solution.json", tmp_path)["packed"]
    assert preflight_operator_sources(tmp_path, json.dumps(policy))["passed"]


@pytest.mark.parametrize(("soc", "hardware"), [
    ("Ascend910_9391", "ascend910_93"), ("Ascend910C", "ascend910_93"),
    ("Ascend950PR", "ascend950"), ("LOCAL", "LOCAL"),
])
def test_scalar_only_dispatch_and_hardware(tmp_path, soc, hardware):
    card = _card(tmp_path, {"n": {}}, [{"n": {"type": "scalar", "value": 3}}])
    create_scaffold(tmp_path, card, soc)
    spec = json.loads((tmp_path / "solution_spec.json").read_text())
    assert spec["spec"]["target_hardware"] == [hardware]
    assert "CatchAll" in (tmp_path / "sources/op_host/host.cpp").read_text()


def test_no_permitted_op_leaves_no_partial_scaffold(tmp_path):
    card = _card(tmp_path, {}, [{}], policy={"allowed_custom_op_prefix": ["torch.ops.aten."]})
    with pytest.raises(ValueError, match="allowed_custom_op_prefix"):
        create_scaffold(tmp_path, card, "Ascend910B3")
    assert not (tmp_path / "sources").exists() and not (tmp_path / "solution_spec.json").exists()


@pytest.mark.parametrize("name", [
    "solution_spec.json", "sources/op_kernel/kernel.cpp", "solution.json",
])
def test_existing_edits_are_never_overwritten(tmp_path, name):
    card = _card(tmp_path, {}, [{}])
    existing = tmp_path / name
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text("edited")
    before = set(tmp_path.rglob("*"))
    with pytest.raises(FileExistsError):
        create_scaffold(tmp_path, card, "Ascend910B3")
    assert set(tmp_path.rglob("*")) == before and existing.read_text() == "edited"
