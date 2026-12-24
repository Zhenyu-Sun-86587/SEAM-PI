"""Hardware-free contracts for the shared evaluator and its two CLIs."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from textwrap import dedent
from unittest.mock import Mock

import pytest
import yaml

from eval import kernel_eval, npu_pool


@pytest.fixture
def task(tmp_path: Path, monkeypatch) -> Path:
    task = tmp_path / "op"
    task.mkdir()
    (task / "solution.json").write_text(json.dumps({
        "sources": [{"path": "adapter.py", "content": "def run(x): return x"}],
    }))
    (task / "workload.jsonl").write_text("".join(json.dumps({"uuid": f"w{i}"}) + "\n" for i in range(10)))
    for name in ("FULL", "SMOKE", "WORKLOAD", "SMOKE_WORKLOAD", "COMPILE"):
        monkeypatch.delenv(f"SEAM_{name}_TIMEOUT", raising=False)
    for name in ("BENCHMARK_REFERENCE", "WARMUP_RUNS", "EVAL_ITERATIONS", "EVAL_SEED"):
        monkeypatch.delenv(f"SEAM_{name}", raising=False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("SEAM_NPU_POOL_DIR", str(tmp_path / "pool"))
    monkeypatch.setenv("SEAM_NPU_POOL", "6")
    monkeypatch.setenv("PATH", str(tmp_path))
    uv = tmp_path / "uv"
    uv.write_text(f"#!{sys.executable}\n" + dedent("""\
        import json, os, sys
        from pathlib import Path

        def option(key):
            return sys.argv[sys.argv.index(key) + 1]

        assert sys.argv[1:4] == ['run', 'npu-kernelbench', 'eval']
        assert Path.cwd() == Path(__file__).parent
        assert option('--runner') == 'persistent'
        assert option('--npu-ids') == os.environ['ASCEND_RT_VISIBLE_DEVICES']
        config = json.loads((Path(sys.argv[4]) / 'config.json').read_text())
        assert config['iterations'] == int(os.environ.get('EXPECTED_ITERATIONS', 1))
        print(option('--npu-ids'), option('--timeout'), option('--compile-timeout'))
        print('warning: test build', file=sys.stderr)
        rows = (Path(sys.argv[4]) / 'workload.jsonl').read_text().splitlines()
        if '--limit' in sys.argv:
            rows = rows[:int(option('--limit'))]
        with Path(option('-o')).open('w') as traces:
            for row in rows[:int(os.environ['FAKE_ROWS'])]:
                workload = json.loads(row)
                status = os.environ.get('LAST_STATUS', 'PASSED') if workload['uuid'] == 'w9' else 'PASSED'
                print(json.dumps({'workload': workload, 'evaluation': {'status': status}}), file=traces)
        sys.exit(int(os.environ.get('FAKE_EXIT', '0')))
    """))
    uv.chmod(0o755)
    return task


def test_auto_pool_is_shared_across_launcher_temp_dirs(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("SEAM_NPU_POOL_DIR", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "workflow"))
    workflow_pool = npu_pool.default_pool_dir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "autonomous"))
    assert npu_pool.default_pool_dir() == workflow_pool
    monkeypatch.setenv("SEAM_NPU_POOL_DIR", str(tmp_path / "explicit"))
    assert npu_pool.default_pool_dir() == tmp_path / "explicit"


def test_complete_trace_with_failures_is_not_a_pass() -> None:
    assert kernel_eval.score_traces(2, 3, 3, "full") == {
        "workload_pass_rate": 0.6667,
        "trace_complete": True,
        "smoke_passed": False,
        "operator_passed": False,
    }


@pytest.mark.parametrize("mode,rows,expected,smoke_passed,operator_passed", [
    ("full", 4, 10, False, False),
    ("smoke", 2, 2, True, False),
    ("full", 10, 10, False, True),
])
def test_api_and_cli_score_the_same_traces(
    task: Path, tmp_path: Path, capsys, mode, rows, expected, smoke_passed, operator_passed,
) -> None:
    out = tmp_path / "api"
    out.mkdir()
    env = {"FAKE_ROWS": "10" if mode == "smoke" else str(rows), "ASCEND_RT_VISIBLE_DEVICES": "99"}
    handler = signal.getsignal(signal.SIGTERM)
    api = kernel_eval.evaluate(
        task=task, solution=task / "solution.json", kernelbench_root=tmp_path,
        output_dir=out, device="auto", mode=mode, env=env,
    )
    assert not capsys.readouterr().out
    assert signal.getsignal(signal.SIGTERM) == handler
    assert env["ASCEND_RT_VISIBLE_DEVICES"] == "99"
    assert api["schema"] == "kernelbench.feedback.v1" and api["status"] == "completed"
    assert api["device"] == 6 and api["build"]["warnings"] == 1
    assert api["timeouts"]["suite_timeout"] == (900 if mode == "smoke" else 2400)
    assert (out / "stdout.log").read_text().strip() == ("6 300 600" if mode == "smoke" else "6 900 600")
    assert ("--limit" in api["command"]) is (mode == "smoke")
    assert json.loads((out / "feedback.json").read_text()) == api
    assert Path(api["artifacts"]["traces"]) == out / "traces.jsonl"
    assert (out / "work").is_dir() and (out / "profile").is_dir()

    metrics = api["metrics"]
    assert metrics["passed_workloads"] == metrics["total_workloads"] == rows
    assert metrics["expected_workloads"] == expected and metrics["full_expected_workloads"] == 10
    assert metrics["workload_pass_rate"] == 1.0  # Even when only 4 of 10 ran.
    assert metrics["trace_complete"] is (rows == expected)
    assert metrics["smoke_passed"] is smoke_passed
    assert metrics["operator_passed"] is operator_passed
    assert metrics["coverage"]["missing_workloads"] == [f"w{i}" for i in range(rows, expected)]
    assert (task / "best" / "score.json").is_file() is operator_passed

    history = tmp_path / "feedback.jsonl"
    history.write_text("{}\n")
    cli_root = tmp_path / "cli"
    (task / "config.json").unlink()
    proc = subprocess.run(
        [sys.executable, kernel_eval.__file__, mode, "--task", task, "--kernelbench-root", tmp_path,
         "--device", "auto", "--output-dir", cli_root, "--feedback", history],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cli = json.loads(proc.stdout)
    assert history.read_text() == "{}\n" + proc.stdout
    run = Path(cli["artifacts"]["traces"]).parent
    assert run.parent == cli_root and run.name.startswith(mode + "-")
    assert json.loads((run / "feedback.json").read_text()) == cli
    for key in ("schema", "kind", "status", "candidate_id", "metrics", "timeouts", "summary", "device"):
        assert cli[key] == api[key]


def test_existing_task_config_takes_precedence(task: Path, tmp_path: Path, monkeypatch) -> None:
    config = task / "config.json"
    config.write_text('{"iterations": 7, "seed": 15}\n')
    monkeypatch.setenv("SEAM_EVAL_ITERATIONS", "3")
    result = kernel_eval.evaluate(
        task=task, solution=task / "solution.json", kernelbench_root=tmp_path,
        output_dir=tmp_path / "out", device="0", env={"EXPECTED_ITERATIONS": "7", "FAKE_ROWS": "10"},
    )
    assert result["metrics"]["operator_passed"]
    assert config.read_text() == '{"iterations": 7, "seed": 15}\n'


@pytest.mark.parametrize("rows,last_status,rate,passed", [
    (4, "PASSED", 1.0, False),
    (10, "INCORRECT_NUMERICAL", 0.9, False),
    (10, "PASSED", 1.0, True),
    (0, "PASSED", 0.0, False),
])
def test_workflow_and_autonomous_full_agree(
    task: Path, tmp_path: Path, rows: int, last_status: str, rate: float, passed: bool,
) -> None:
    workflow = Path(__file__).resolve().parents[1] / "workflow"
    definition = yaml.safe_load((workflow / "npu_kernelbench_custom_op.yaml").read_text())
    phases = definition["sub_workflows"]["operator_repair_loop"]["phases"]
    request = {
        "action": "builtin", "output_dir": str(tmp_path / "run"),
        "execution": {
            "phase": next(p for p in phases if p["id"] == "evaluate_operator"),
            "scope": {
                "context": {"OPERATOR_TASK_DIR": str(task), "KERNELBENCH_ROOT": str(tmp_path)},
                "loop_vars": {},
                "loop_state": {"operator_artifact_state": {"candidate_evaluable": True}},
            },
        },
    }
    env = {**os.environ, "FAKE_ROWS": str(rows), "LAST_STATUS": last_status, "SEAM_ASCEND_DEVICE": "auto"}
    proc = subprocess.run(
        [sys.executable, workflow / "bridge.py"], input=json.dumps(request),
        cwd=task, env=env, capture_output=True, text=True, timeout=10, check=True,
    )
    output = json.loads(proc.stdout)["output"]
    feedback = json.loads(Path(output["feedback_path"]).read_text())
    assert json.loads((task / "config.json").read_text()) == {
        "benchmark_reference": True, "warmup_runs": 0, "iterations": 1, "seed": 200,
    }
    cli = subprocess.run(
        [sys.executable, kernel_eval.__file__, "full", "--task", task,
         "--kernelbench-root", tmp_path, "--device", "auto"],
        cwd=task, env=env, capture_output=True, text=True, timeout=10, check=True,
    )
    autonomous = json.loads(cli.stdout)
    for key in ("kind", "candidate_id", "status", "metrics", "timeouts", "device", "attribution"):
        assert feedback[key] == autonomous[key]
    assert output["workload_pass_rate"] == rate
    assert output["operator_passed"] is passed
    assert output["not_run_count"] == 10 - rows
    assert output["trace_complete"] is (rows == 10)
    assert output["evaluation_valid"] is bool(rows)
    assert output["npu_ids"] == ["6"]
    assert output["timeouts"]["suite_timeout"] == 2400
    snapshot = Path(feedback["artifacts"]["solution"])
    assert snapshot == Path(output["evaluation_dir"]) / "solution.json"
    assert snapshot.read_bytes() == (task / "solution.json").read_bytes()
    manifest = json.loads(Path(output["failure_manifest_path"]).read_text())
    assert manifest["feedback_path"] == output["feedback_path"]
    assert manifest["failure_origins"] == autonomous["metrics"]["failure_origins"]


def test_legacy_command_preserves_trace_path_timeout_and_exit_code(task: Path, tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_kernelbench_operator.py"
    output = tmp_path / "custom.jsonl"
    (tmp_path / "traces.jsonl").write_text("unrelated")
    proc = subprocess.run(
        [sys.executable, script, task, task / "solution.json", tmp_path, output, "--timeout", "37"],
        env={**os.environ, "FAKE_ROWS": "4", "FAKE_EXIT": "7", "ASCEND_RT_VISIBLE_DEVICES": "3"},
        capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode == 7 and proc.stdout.strip() == "3 37 600"
    assert len(output.read_text().splitlines()) == 4
    assert (tmp_path / "traces.jsonl").read_text() == "unrelated"


def test_timeout_cleans_up_and_ignores_stale_traces(task: Path, tmp_path: Path, monkeypatch) -> None:
    out = tmp_path / "retry"
    out.mkdir()
    (out / "traces.jsonl").write_text('{"evaluation":{"status":"PASSED"}}\n' * 10)
    launch, stop = Mock(), Mock()
    launch.return_value.wait.side_effect = subprocess.TimeoutExpired("uv", 70)
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(kernel_eval, "kill_process_group", stop)
    result = kernel_eval.evaluate(
        task=task, solution=task / "solution.json", kernelbench_root=tmp_path,
        output_dir=out, device="0", timeout=10,
    )
    assert launch.call_args.kwargs["start_new_session"]
    launch.return_value.wait.assert_called_once_with(timeout=70)
    stop.assert_called_once_with(launch.return_value, grace_s=15.0)
    assert result["status"] == "timeout" and result["exit_code"] == 124
    assert result["metrics"]["total_workloads"] == 0
    assert not result["metrics"]["operator_passed"] and not (task / "best").exists()
