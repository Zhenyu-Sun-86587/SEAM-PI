"""Small, bounded, synthetic CPU reference sample for trusted public tasks."""
from __future__ import annotations

import contextlib
import json
import math
import sys
from pathlib import Path


def sample(card: dict) -> dict:
    for key, case in card["cases"].items():
        inputs = case["inputs"]
        if not inputs or any(
            "value" not in s and (not isinstance(s.get("shape"), list)
                                  or not all(type(d) is int and 0 <= d <= 65536 for d in s["shape"])
                                  or math.prod(s["shape"]) > 65536)
            for s in inputs.values()
        ):
            continue
        import torch

        torch.manual_seed(card.get("seed") or 0)
        namespace = {"torch": torch}
        exec(compile(card["definition"]["reference"], "<public reference>", "exec"), namespace)
        args = []
        for spec in inputs.values():
            if "value" in spec:
                args.append(spec["value"])
                continue
            dtype = getattr(torch, str(spec["dtype"]).removeprefix("torch."))
            args.append(torch.randn(spec["shape"], dtype=dtype) if dtype.is_floating_point
                        else torch.zeros(spec["shape"], dtype=dtype))
        tensors = [value for value in args if torch.is_tensor(value)]
        before = [value.clone() for value in tensors]
        storages = {value.untyped_storage().data_ptr() for value in tensors if value.numel()}
        with torch.no_grad():
            result = namespace["run"](*args)
        mutated = any(not torch.equal(old, new) for old, new in zip(before, tensors))
        if isinstance(result, dict):
            result = list(result.values())
        outputs = []
        aliases = False
        for value in result if isinstance(result, (list, tuple)) else [result]:
            if torch.is_tensor(value):
                if value.numel() and value.untyped_storage().data_ptr() in storages:
                    aliases = True
                finite = value[torch.isfinite(value)].float()
                outputs.append({"shape": list(value.shape), "dtype": str(value.dtype),
                                "min": float(finite.min()) if finite.numel() else None,
                                "max": float(finite.max()) if finite.numel() else None,
                                "nonfinite": value.numel() - finite.numel()})
        return {
            "status": "sampled",
            "source": "synthetic_cpu",
            "uuid": key,
            "outputs": outputs,
            "input_mutated": mutated,
            "reference_aliases_inputs": aliases,
            "input_risk": aliases or mutated,
        }
    return {"status": "skipped", "reason": "no small concrete CPU input"}


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        observation = sample(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print(json.dumps(observation, allow_nan=False))
