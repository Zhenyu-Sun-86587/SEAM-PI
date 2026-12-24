"""Framework-owned source packaging and publication regression tests."""

import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from core.operator_solution import initialize_operator_solution, pack_operator_solution
from workflow.operator_benchmark import evaluate_and_summarize_operator, validate_operator_artifact


def write_candidate(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(exist_ok=True)
    (root / "sources" / "adapter.py").write_text("def run(value):\n    return value\n", encoding="utf-8")
    (root / "solution_spec.json").write_text(json.dumps({
        "name": "candidate",
        "entry_point": "sources/adapter.py::run",
        "sources": [{"path": "sources/adapter.py", "language": "python"}],
    }), encoding="utf-8")
    return root / "solution.json"


def test_pack_reads_real_sources_and_preserves_metadata(tmp_path: Path) -> None:
    solution = write_candidate(tmp_path)
    (tmp_path / "unlisted.cpp").write_text("not part of the candidate", encoding="utf-8")

    result = pack_operator_solution(solution, tmp_path)

    assert result["packed"] is True
    assert result["source_count"] == 1
    packed = json.loads(solution.read_text(encoding="utf-8"))
    assert packed["name"] == "candidate"
    assert packed["definition"]
    assert packed["spec"]["entry_point"] == "adapter.py::run"
    assert packed["spec"]["languages"] == ["python"]
    assert packed["sources"] == [{
        "path": "adapter.py", "language": "python",
        "content": "def run(value):\n    return value\n",
    }]
    assert result["solution_sha256"] == hashlib.sha256(solution.read_bytes()).hexdigest()
    assert result["source_sha256"]["adapter.py"] == hashlib.sha256(
        (tmp_path / "sources" / "adapter.py").read_bytes()
    ).hexdigest()
    assert "content" not in json.loads((tmp_path / "solution_spec.json").read_text())["sources"][0]


def test_pack_normalizes_flat_phase3_descriptor(tmp_path: Path) -> None:
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "adapter.py").write_text("def run(value):\n    return value\n", encoding="utf-8")
    (tmp_path / "solution_spec.json").write_text(json.dumps({
        "operator": "Cat",
        "solution_type": "ascendc",
        "entry_point": "sources/adapter.py::run",
        "target_hardware": ["ascend910b"],
        "build_method": "cmake",
        "sources": [{"path": "sources/adapter.py"}],
    }), encoding="utf-8")

    result = pack_operator_solution(tmp_path / "solution.json", tmp_path)

    assert result["packed"] is True
    packed = json.loads((tmp_path / "solution.json").read_text())
    assert packed["name"] == "cat_ascendc"
    assert packed["definition"] == "Cat"
    assert packed["author"] == "seam-agent"
    assert packed["spec"]["entry_point"] == "adapter.py::run"
    assert packed["spec"]["languages"] == ["ascendc"]
    assert "operator" not in packed


def test_repaired_source_is_repacked_without_model_writeback(tmp_path: Path) -> None:
    solution = write_candidate(tmp_path)
    first = pack_operator_solution(solution, tmp_path)
    repaired = "def run(value):\n    return value + 1\n"
    (tmp_path / "sources" / "adapter.py").write_text(repaired, encoding="utf-8")
    assert validate_operator_artifact(solution, tmp_path)["pack_required"] is True
    result = pack_operator_solution(solution, tmp_path)

    assert result["packed"] is True
    assert result["solution_sha256"] != first["solution_sha256"]
    assert json.loads(solution.read_text())["sources"][0]["content"] == repaired
    assert validate_operator_artifact(solution, tmp_path)["solution_ready"] is True


@pytest.mark.parametrize("path", ["missing.cpp", "../outside.cpp", "/tmp/outside.cpp", "solution.json", "solution_spec.json", "definition.json", "workload.jsonl", "."])
def test_invalid_source_preserves_previous_solution(tmp_path: Path, path: str) -> None:
    solution = write_candidate(tmp_path)
    assert pack_operator_solution(solution, tmp_path)["packed"]
    before = solution.read_bytes()
    (tmp_path / "solution_spec.json").write_text(json.dumps({"sources": [{"path": path}]}))

    result = pack_operator_solution(solution, tmp_path)

    assert result["packed"] is False
    assert result["errors"]
    assert solution.read_bytes() == before


@pytest.mark.parametrize("entries", [
    [{"path": "sources/adapter.py"}, {"path": "sources/./adapter.py"}],
    [{"path": "sources/adapter.py", "content": "stale embedded content"}],
    [{"path": 123}],
    ["sources/adapter.py"],
    [],
])
def test_invalid_spec_cannot_publish(tmp_path: Path, entries: list) -> None:
    solution = write_candidate(tmp_path)
    assert pack_operator_solution(solution, tmp_path)["packed"]
    before = solution.read_bytes()
    (tmp_path / "solution_spec.json").write_text(json.dumps({"sources": entries}))

    result = pack_operator_solution(solution, tmp_path)

    assert result["packed"] is False
    assert solution.read_bytes() == before


@pytest.mark.parametrize("link_parent", [False, True])
def test_source_symlinks_cannot_publish(tmp_path: Path, link_parent: bool) -> None:
    solution = write_candidate(tmp_path)
    if link_parent:
        (tmp_path / "linked").symlink_to(tmp_path / "sources", target_is_directory=True)
        source_path = "linked/adapter.py"
    else:
        (tmp_path / "linked.py").symlink_to(tmp_path / "sources" / "adapter.py")
        source_path = "linked.py"
    (tmp_path / "solution_spec.json").write_text(json.dumps({"sources": [{"path": source_path}]}))

    result = pack_operator_solution(solution, tmp_path)

    assert result["packed"] is False
    assert not solution.exists()


def test_legacy_import_preserves_existing_source_edits(tmp_path: Path) -> None:
    solution = tmp_path / "solution.json"
    solution.write_text(json.dumps({"name": "legacy", "sources": [
        {"path": "adapter.py", "content": "old adapter"},
        {"path": "kernel/main.cpp", "content": "kernel content"},
    ]}), encoding="utf-8")
    (tmp_path / "adapter.py").write_text("repaired adapter", encoding="utf-8")

    result = initialize_operator_solution(solution)

    assert result["initialized"] is True
    assert (tmp_path / "adapter.py").read_text() == "repaired adapter"
    assert (tmp_path / "kernel" / "main.cpp").read_text() == "kernel content"
    spec_before = (tmp_path / "solution_spec.json").read_bytes()
    assert all("content" not in entry for entry in json.loads(spec_before)["sources"])
    assert initialize_operator_solution(solution)["initialized"] is False
    assert (tmp_path / "solution_spec.json").read_bytes() == spec_before
    assert pack_operator_solution(solution, tmp_path)["packed"] is True
    assert json.loads(solution.read_text())["sources"][0]["content"] == "repaired adapter"


def test_missing_legacy_content_does_not_create_partial_sources(tmp_path: Path) -> None:
    solution = tmp_path / "solution.json"
    solution.write_text(json.dumps({"sources": [
        {"path": "adapter.py", "content": "adapter"}, {"path": "missing.cpp"},
    ]}))

    result = initialize_operator_solution(solution)

    assert result["errors"]
    assert not (tmp_path / "adapter.py").exists()
    assert not (tmp_path / "solution_spec.json").exists()


def test_solution_symlink_cannot_overwrite_another_file(tmp_path: Path) -> None:
    solution = write_candidate(tmp_path)
    destination = tmp_path / "keep.json"
    destination.write_text("keep this file")
    solution.symlink_to(destination)

    assert pack_operator_solution(solution, tmp_path)["packed"] is False
    assert destination.read_text() == "keep this file"


def test_existing_spec_is_packaged_before_evaluation(tmp_path: Path) -> None:
    solution = write_candidate(tmp_path)

    assert initialize_operator_solution(solution)["initialized"] is False
    assert pack_operator_solution(solution, tmp_path)["packed"] is True
    validated = validate_operator_artifact(solution, tmp_path)
    assert validated["candidate_evaluable"] is True
    assert validated["rebuild_required"] is False


def test_evaluation_uses_frozen_packed_candidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    task_dir = tmp_path / "task"
    solution = write_candidate(task_dir)
    assert pack_operator_solution(solution, task_dir)["packed"]
    before = solution.read_bytes()
    (task_dir / "workload.jsonl").write_text('{"uuid": "case-001"}\n')

    def launch(command, **kwargs):
        snapshot = Path(command[command.index("--solution") + 1])
        traces = Path(command[command.index("-o") + 1])
        assert kwargs["env"]["SEAM_OPERATOR_EVALUATION_ROOT"] == str(traces.parent)
        assert snapshot != solution
        assert snapshot.read_bytes() == before
        assert snapshot.stat().st_mode & 0o222 == 0
        solution.write_text('{"sources": []}')
        assert snapshot.read_bytes() == before
        traces.write_text(json.dumps({"uuid": "case-001", "evaluation": {"status": "PASSED"}}) + "\n")
        return Mock(wait=Mock(return_value=0))

    monkeypatch.setenv("SEAM_ASCEND_DEVICE", "0")
    monkeypatch.setattr(subprocess, "Popen", launch)
    result = evaluate_and_summarize_operator(task_dir, solution, tmp_path, tmp_path / "output")

    assert result["operator_passed"] is True
    assert result["evaluated_solution_sha256"] == hashlib.sha256(before).hexdigest()
    manifest = json.loads(Path(result["failure_manifest_path"]).read_text())
    assert manifest["solution_sha256"] == result["evaluated_solution_sha256"]
    assert manifest["evaluated_solution_path"] == result["evaluated_solution_path"]
