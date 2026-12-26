"""Create the editable Ascend C boundary, not an operator implementation."""
from __future__ import annotations

import json
import keyword
from pathlib import Path

from core.atomic_file import atomic_create_bytes

from .artifacts import PUBLIC, SPEC

_CPP = {
    "Tensor": "at::Tensor", "int": "int64_t", "float": "double", "bool": "bool",
    "str": "std::string", "int[]": "std::vector<int64_t>", "Tensor[]": "std::vector<at::Tensor>",
    "Any": "c10::IValue",
}


def _hardware(target_soc: str) -> str:
    soc = target_soc.strip().lower().removeprefix("ascend").lstrip("_")
    if soc.startswith("910b"):
        return "ascend910b"
    if soc.startswith(("910_93", "910c")):
        return "ascend910_93"
    if soc.startswith("950"):
        return "ascend950"
    return "LOCAL"  # Let KernelBench detect the device rather than guess its family.


def _identifier(name: str) -> bool:
    return name.isascii() and name.isidentifier() and not keyword.iskeyword(name)


def _custom_op(policy: dict) -> tuple[str, str]:
    for prefix in policy["allowed_custom_op_prefix"]:
        if not prefix.startswith("torch.ops."):
            continue
        namespace, _, stem = prefix.removeprefix("torch.ops.").partition(".")
        op = stem + "seam_op"
        if not _identifier(namespace) or not _identifier(op):
            continue
        path = f"torch.ops.{namespace}.{op}"
        if not any(
            path == ban or (ban.endswith(".") and path.startswith(ban))
            for ban in policy["forbidden_api"]
        ):
            return namespace, op
    raise ValueError("No permitted torch.ops namespace in allowed_custom_op_prefix")


def _kind(spec: dict) -> str | None:
    kind = spec.get("type")
    if spec.get("omitted"):
        return None
    if kind == "custom":
        return "Any"
    if kind == "tensor_list":
        return "Tensor[]"
    if kind == "scalar" or "value" in spec:
        value = spec.get("value")
        if value is None:
            return None
        if isinstance(value, list) and value and all(type(v) is int for v in value):
            return "int[]"
        return {bool: "bool", int: "int", float: "float", str: "str"}.get(type(value), "Any")
    if kind in ("tensor", "random", "safetensors") or spec.get("shape") is not None:
        return "Tensor"  # Includes rank-zero tensors.
    return None if kind is None and spec.get("dtype") is None else "Any"


def _sources(card: dict, namespace: str, op: str) -> tuple[dict[str, str], list[str]]:
    definition = card["definition"]
    names = list(definition.get("inputs", {}))
    # The runner calls by position. Keep readable names without injecting task text into code.
    aliases = names
    if any(not _identifier(n) or n in ("torch", "__debug__") for n in names):
        aliases = [f"arg{i}" for i in range(len(names))]
    args = ", ".join(aliases)
    adapter = "import torch\nimport torch_npu\n\n"
    if "inputs" not in definition:
        adapter += "# SEAM_TODO: bind the missing input signature.\n"
        args = "*args"
    adapter += f"def run({args}):\n    return torch.ops.{namespace}.{op}({args})\n"

    schema, params, pointers, buffers, unresolved = [], [], [], [], []
    dispatch = "CatchAll"  # Scalar-only calls have no tensor to select PrivateUse1.
    for name, alias in zip(names, aliases):
        kinds = {_kind(case["inputs"].get(name, {})) for case in card["cases"].values()}
        optional = None in kinds
        kinds.discard(None)
        kind = kinds.pop() if len(kinds) == 1 else "Any"
        schema.append(f"{kind}{'?' if optional else ''} {alias}")
        cpp, arg = _CPP[kind], f"in_{alias}"
        if optional:
            cpp = f"c10::optional<{cpp}>"
        elif kind == "Tensor":
            cpp = "const at::Tensor&"
            dispatch = "PrivateUse1"
        if kind == "Tensor":
            buffers.append(arg)
            pointers.append(f"{arg} ? {arg}->data_ptr() : nullptr" if optional
                            else f"{arg}.data_ptr()")
        if kind in ("Any", "int[]", "Tensor[]"):
            unresolved.append(name)
            cpp += " /* SEAM_TODO: resolve type/list ABI */"
        params.append(f"{cpp} {arg}")

    count = len(definition.get("outputs", {})) or 1
    outputs = [f"out{i}" for i in range(count)]
    result = ", ".join(outputs)
    returns, native = "Tensor", "at::Tensor"
    if count > 1:
        returns = "(" + ", ".join([returns] * count) + ")"
        native = "std::tuple<" + ", ".join([native] * count) + ">"
        result = f"std::make_tuple({result})"
    allocations = "\n".join(f"    at::Tensor {out} = SEAM_TODO;" for out in outputs)
    pointers.extend(f"{out}.data_ptr()" for out in outputs)
    kernel_args = [f"GM_ADDR {name}" for name in buffers + outputs]
    signature = ",\n    ".join(params)
    launch_args = ",\n            ".join(pointers)
    # NPUStream.h brings torch_npu's bundled ACL headers with the same guards
    # as the target toolkit. Establish the public SDK declarations first.
    host = (f'''#include <acl/acl.h>
#include <ATen/ATen.h>
#include <torch/library.h>
#include "torch_npu/csrc/core/npu/NPUStream.h"
#include "torch_npu/csrc/framework/OpCommand.h"
#include "aclrtlaunch_seam_kernel.h"

namespace {{
{native} run_npu(
    {signature}) {{
    // SEAM_TODO: for variable outputs, adjust m.def and the return type together.
    // Allocate in definition.outputs order with runtime shapes, dtypes and device.
{allocations}
    const uint32_t block_dim = SEAM_TODO;
    auto stream = c10_npu::getCurrentNPUStream().stream(false);
    auto launch = [=]() -> int {{
        // GM_ADDR carries an address only. Keep argument order and types identical on both sides.
        // SEAM_TODO: pack required dtype, non-tensor inputs,'''
            f''' sizes, strides and tiling for the kernel ABI.
        return ACLRT_LAUNCH_KERNEL(seam_kernel)(block_dim, stream,
            {launch_args}, SEAM_TODO);
    }};
    at_npu::native::OpCommand::RunOpApi("seam_kernel", launch);
    return {result};
}}

TORCH_LIBRARY_FRAGMENT({namespace}, m) {{
    m.def("{op}({", ".join(schema)}) -> {returns}");
}}
TORCH_LIBRARY_IMPL({namespace}, {dispatch}, m) {{
    m.impl("{op}", TORCH_FN(run_npu));
}}
}}
''')
    kernel = f'''#include "kernel_operator.h"

using namespace AscendC;

extern "C" __global__ __aicore__ void seam_kernel({", ".join(kernel_args)}, SEAM_TODO) {{
    // SEAM_TODO: implement partitioning, transfers, computation, precision and synchronization.
}}
'''
    return {
        "sources/main.py": adapter, "sources/op_host/host.cpp": host,
        "sources/op_kernel/kernel.cpp": kernel,
    }, unresolved


def create_scaffold(task: Path, card: dict, target_soc: str) -> dict:
    """Initialize a fresh public task exactly once. Publication belongs to the controller."""
    if task.is_symlink() or any(p.name not in PUBLIC for p in task.iterdir()):
        raise FileExistsError("scaffolding requires a fresh task workspace")
    namespace, op = _custom_op(card["constraints"])
    sources, unresolved = _sources(card, namespace, op)
    build = {
        "languages": ["ascendc"], "target_hardware": [_hardware(target_soc)],
        "entry_point": "sources/main.py::run", "destination_passing_style": False,
        "build_method": "cmake",
    }
    spec = {
        "name": f"{card['name']}_ascendc", "definition": card["name"], "author": "seam-agent",
        "spec": build, "sources": [{"path": name} for name in sources],
    }
    for directory in ("sources", "sources/op_host", "sources/op_kernel"):
        (task / directory).mkdir()
    for name, source in sources.items():
        atomic_create_bytes(task / name, source.encode())
    atomic_create_bytes(task / SPEC, (json.dumps(spec, indent=2) + "\n").encode())
    return {
        "files": [SPEC, *sources], "build_method": build["build_method"],
        "target_hardware": build["target_hardware"], "custom_op": f"torch.ops.{namespace}.{op}",
        "device_api_namespace": "AscendC",
        "unresolved_inputs": unresolved,
        "remaining_work": (
            "Complete SEAM_TODO: verify types and output arity, allocate outputs, define the "
            "launch ABI and block count, implement partitioning, math, precision and transfers."
        ),
    }
