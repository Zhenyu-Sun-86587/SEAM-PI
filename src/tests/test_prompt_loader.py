from pathlib import Path

import pytest

from workflow.prompt_loader import PromptLoader


def test_render_preserves_literal_json_and_reports_missing_input(tmp_path: Path) -> None:
    (tmp_path / "operator.md").write_text('{name}: {"passed": false}, {reason}')
    loader = PromptLoader(tmp_path)
    with pytest.raises(KeyError, match="reason"):
        loader.load_prompt("operator", {"name": "GELU"})
    assert loader.load_prompt("operator", {"name": "GELU", "reason": "timeout"}) == (
        'GELU: {"passed": false}, timeout'
    )


def test_missing_template(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        PromptLoader(tmp_path).load_prompt("missing")
