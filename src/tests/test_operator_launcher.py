from pathlib import Path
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
    entry = tmp_path / "plugins/pi-seam/dist/workflow/operator.js"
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
    (tmp_path / "bwrap").symlink_to(node)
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
