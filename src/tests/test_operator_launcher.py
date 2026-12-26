from pathlib import Path
import json
import os
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "src" / "workflow" / "run_operator.sh"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(LAUNCHER), *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_operator_launcher_help_documents_usage() -> None:
    result = _run("--help")
    assert result.returncode == 0
    assert "OPERATOR_TASK_DIR" in result.stdout
    assert "--target-soc" in result.stdout


def test_operator_launcher_requires_task_and_kernelbench() -> None:
    result = _run()
    assert result.returncode == 2
    assert "Usage:" in result.stderr


def test_operator_launcher_rejects_missing_task_files(tmp_path: Path) -> None:
    task = tmp_path / "GELU"
    task.mkdir()
    bench = tmp_path / "bench"
    bench.mkdir()
    (bench / "pyproject.toml").write_text("[project]\nname='bench'\n", encoding="utf-8")
    result = _run(str(task), str(bench), "--target-soc", "Ascend910B3")
    assert result.returncode == 2
    assert "definition.json" in result.stderr


@pytest.mark.parametrize("device,visible", [("auto", ""), ("3", "3")])
def test_operator_launcher_starts_pi_directly_and_preserves_loopback_proxy_exclusions(
    tmp_path: Path, device: str, visible: str,
) -> None:
    task = tmp_path / "level1" / "Abs"
    task.mkdir(parents=True)
    (task / "definition.json").write_text("{}", encoding="utf-8")
    (task / "workload.jsonl").write_text("{}\n", encoding="utf-8")
    bench = tmp_path / "bench"
    bench.mkdir()
    (bench / "pyproject.toml").write_text("[project]\nname='bench'\n", encoding="utf-8")
    capture = tmp_path / "captured.txt"
    # Exercise the launcher without requiring Node, an npm build or a model in pytest.
    launcher = tmp_path / "src/workflow/run_operator.sh"
    launcher.parent.mkdir(parents=True)
    launcher.write_bytes(LAUNCHER.read_bytes())
    entry = tmp_path / "src/workflow/pi/dist/operator.js"
    entry.parent.mkdir(parents=True)
    entry.touch()
    node = tmp_path / "node"
    node.write_text(
        "#!/bin/sh\n"
        "printf 'NO_PROXY=%s\\nno_proxy=%s\\nURL=%s\\n' \"$NO_PROXY\" \"$no_proxy\" \"$SEAM_BASE_URL\" > \"$CAPTURE\"\n"
        "printf 'DEVICE=%s\\nVISIBLE=%s\\n' \"$SEAM_ASCEND_DEVICE\" \"$ASCEND_RT_VISIBLE_DEVICES\" >> \"$CAPTURE\"\n"
        "printf 'ARG=%s\\n' \"$@\" >> \"$CAPTURE\"\n",
        encoding="utf-8",
    )
    node.chmod(0o755)
    env = os.environ.copy()
    env.pop("ASCEND_RT_VISIBLE_DEVICES", None)
    env.update(
        {
            "PATH": f"{tmp_path}:{env['PATH']}",
            "SEAM_BASE_URL": "http://127.0.0.1:8002/v1",
            "SEAM_PYTHON": sys.executable,
            "CAPTURE": str(capture),
            "NO_PROXY": "existing-no-proxy",
            "no_proxy": "existing-lower-proxy",
        }
    )

    result = subprocess.run(
        [
            "bash",
            str(launcher),
            str(task),
            str(bench),
            "--target-soc",
            "Ascend910B3",
            "--device",
            device,
            "--operator-constraints",
            str(ROOT / "docs/operator_constraints.example.json"),
            "--run-id",
            "pi-launch",
            "--operator-output-dir",
            str(tmp_path / "operator-output"),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )

    assert result.returncode == 0, result.stderr
    captured = capture.read_text(encoding="utf-8")
    assert "existing-no-proxy" in captured
    assert "existing-lower-proxy" in captured
    assert "127.0.0.1" in captured
    assert "localhost" in captured
    assert "::1" in captured
    assert "URL=http://127.0.0.1:8002/v1" in captured
    assert f"DEVICE={device}\nVISIBLE={visible}\n" in captured
    assert f"ARG={entry}\nARG=pi-launch\nARG={tmp_path}/operator-output/workspace\n" in captured
    assert "ARG=Ascend910B3\nARG=level1\n" in captured
    assert "--patch" not in captured


def test_controlled_batch_continues_after_failures_and_preserves_results(tmp_path: Path) -> None:
    """Only replace the external Pi process. Both shell entry points and the recorder are real."""
    folder = tmp_path / "src/workflow"
    (folder / "pi/dist").mkdir(parents=True)
    (folder / "pi/dist/operator.js").touch()
    for name in ("run_operator_levels.sh", "run_operator.sh", "operator_batch.py"):
        (folder / name).write_bytes((LAUNCHER.parent / name).read_bytes())
    node = tmp_path / "node"
    node.write_text(f"#!{sys.executable}\n" + r'''
import json, os, sys, hashlib
from pathlib import Path
_, _, run_id, workspace, output, kb, soc, level, policy, executable, timeout, workflow = sys.argv
assert workflow == 'controlled' and level == 'level1' and soc == 'Ascend910B2C'
assert Path(os.environ['SEAM_CONTROLLED_BUDGET']).read_text() == '{"tokens":80000}'
assert os.environ['SEAM_CONTROLLED_KB'].endswith('my-index.sqlite')
assert os.environ['SEAM_ASCEND_DEVICE'] == '7'
assert not (Path(workspace) / 'solution.json').exists()
name = Path(output).parent.name
if name == 'C': sys.exit(2)
status = {'A':'failed', 'B':'blocked', 'D':'complete', 'E':'complete'}[name]
data = dict(reason={'A':'budget_exhausted','B':'evaluation_unavailable','D':'verified_twice','E':'verified_twice'}[name],
            operator_passed=status == 'complete')
base = Path(output)/'run-root'/run_id
(base/'controlled').mkdir(parents=True)
if name == 'A':
    records = base / 'controlled/records'
    records.mkdir()
    for i, action in enumerate(('fast', 'full', 'full')):
        (records/f'timeout-{i}.json').write_text(json.dumps(dict(
            action=action, version_id='v1', candidate_sha256='a'*64)))
if name == 'E':
    (Path(workspace)/'solution.json').write_text('{}')
    data['candidate_sha256'] = hashlib.sha256(b'{}').hexdigest()
(base/'state.json').write_text(json.dumps(dict(status=status,runId=run_id,workflow='npu_kernelbench_controlled',
                                             state={'controlled':data})))
request = dict(spent=37, output=0 if name == 'A' else 37, usageMissing=name == 'A')
(base/'controlled/decisions.jsonl').write_text(json.dumps(dict(event='model_request', request=request))+'\n')
sys.exit(0 if status == 'complete' else 1)
''')
    node.chmod(0o755)
    bench = tmp_path / "bench"
    bench.mkdir()
    (bench / "pyproject.toml").write_text("")
    for task in "ABCDE":
        source = bench / "data/kernel_generator/level1" / task
        source.mkdir(parents=True)
        for name in ("definition.json","workload.jsonl","solution.json"):
            (source / name).write_text("{}\n")
    budget = tmp_path / "limits.json"
    budget.write_text('{"tokens":80000}')
    batch = tmp_path / "results"
    command = [
        "bash", str(folder / "run_operator_levels.sh"), str(bench), "--levels", "1",
        "--target-soc", "Ascend910B2C", "--device", "7", "--python", sys.executable,
        "--workflow", "controlled", "--controlled-budget", str(budget),
        "--controlled-kb", str(tmp_path / "my-index.sqlite"), "--output-root", str(batch),
        "--operator-constraints", str(ROOT / "docs/operator_constraints.example.json"),
    ]
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    assert result.returncode == 1, result.stderr
    manifest = batch / "operator_batch.jsonl"
    before = manifest.read_bytes()
    rows = [json.loads(line) for line in before.splitlines()]
    assert [r["status"] for r in rows] == ["failed", "blocked", "launcher_error", "launcher_error", "complete"]
    assert [r["reason"] for r in rows[2:4]] == ["missing_state", "inconsistent_delivery"]
    assert rows[-1]["generated"] == 37 and rows[0]["fast"] == []
    assert rows[-1]["reported_generation"] == 37 and rows[-1]["missing_usage"] == 0
    assert rows[0]["reported_generation"] == 0 and rows[0]["missing_usage"] == 1
    assert "| 0 / 37 / 1 |" in (batch / "operator_batch_report.md").read_text()
    assert [t["action"] for t in rows[0]["timeouts"]] == ["fast", "full", "full"]
    assert rows[0]["full"] == [] and rows[-1]["timeouts"] == []
    for item in rows[0]["timeouts"]:
        assert ((batch / rows[0]["log"]).parent / item["record"]).is_file()
    assert "| 宿主超时 × 1 | 宿主超时 × 2 | 未评测 |" in (batch / "operator_batch_report.md").read_text()
    assert all((batch / row["log"]).is_file() for row in rows)
    assert "总计 5 题，通过 1 题" in (batch / "operator_batch_report.md").read_text()
    assert subprocess.run(command, env=env, capture_output=True).returncode == 2
    assert before == manifest.read_bytes()
