"""Run Pi's read-only diagnosis and triage modes; only Python writes reports."""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from pathlib import Path

from npu_pool import run_with_pg_timeout

AGENT_JS = Path(__file__).resolve().parents[2] / "plugins/pi-seam/dist/agent.js"


def add_model_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", default=os.environ.get("SEAM_PROVIDER", "chuangzhi"))
    parser.add_argument("--model", default=os.environ.get("SEAM_MODEL", "deepseek-v4-flash-0731"))
    parser.add_argument("--base-url", default=os.environ.get("SEAM_BASE_URL", "https://apicz.boyuerichdata.com/v1"))
    parser.add_argument("--api-key-env", default=os.environ.get("SEAM_API_KEY_ENV", "CHUANGZHI_KEY"))
    parser.add_argument("--profile", help=argparse.SUPPRESS)  # Legacy CLI compatibility only.


def run_readonly_agent(
    mode: str, task: Path, prompt: str, args: argparse.Namespace, log_path: Path,
) -> dict | None:
    if not os.environ.get(args.api_key_env):
        return None
    env = os.environ.copy()
    env.update(
        SEAM_PROVIDER=args.provider,
        SEAM_MODEL=args.model,
        SEAM_BASE_URL=args.base_url,
        SEAM_API_KEY_ENV=args.api_key_env,
        NO_PROXY="127.0.0.1,localhost,::1",
        no_proxy="127.0.0.1,localhost,::1",
    )
    timeout = max(30, args.timeout)
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".prompt.txt", encoding="utf-8") as tmp:
            tmp.write(prompt)
            tmp.flush()
            rc, stdout, stderr, timed_out = run_with_pg_timeout(
                ["node", str(AGENT_JS), mode, tmp.name], cwd=task, env=env, timeout=timeout,
            )
    except OSError as exc:
        log_path.write_text(f"Pi {mode} failed: {exc}\n", encoding="utf-8")
        return None

    log = stdout + ("\n" + stderr if stderr else "")
    if timed_out:
        log += f"\n[{mode}_agent timed out after {timeout}s]\n"
    log_path.write_text(log, encoding="utf-8")
    if rc != 0 or timed_out:
        return None

    # Models sometimes fence an otherwise valid JSON answer. Never parse stderr.
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", stdout.strip(), re.I | re.S)
    try:
        result = json.loads(fenced.group(1) if fenced else stdout)
    except json.JSONDecodeError:
        return None
    return result if isinstance(result, dict) else None
