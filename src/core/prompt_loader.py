"""Render the prompt templates used by the operator workflow."""

import re
from pathlib import Path


class PromptLoader:
    def __init__(self, prompts_dir: str | Path | None = None) -> None:
        if prompts_dir is None:
            prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
        self.prompts_dir = Path(prompts_dir)

    def load_prompt(self, phase_id: str, context: dict[str, str] | None = None) -> str:
        template = (self.prompts_dir / f"{phase_id}.md").read_text(encoding="utf-8")
        values = context or {}
        missing = [key for key in re.findall(r"\{(\w+)\}", template) if key not in values]
        if missing:
            raise KeyError(
                f"Missing context key(s) for prompt '{phase_id}': {', '.join(missing)}. "
                f"Provided keys: {list(values)}"
            )
        for key, value in values.items():
            template = template.replace(f"{{{key}}}", str(value))
        return template
