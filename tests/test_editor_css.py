import re
from pathlib import Path

UI = Path(__file__).parents[1] / "deckha/web/static/ui"


def rule(css: str, selector: str) -> str:
    found = re.search(rf"(?m)^\s*{re.escape(selector)}\s*\{{([^}}]*)\}}", css)
    assert found is not None, selector
    return found.group(1)


def test_compact_editor_buttons_keep_the_44px_target_minimum():
    css = (UI / "components.css").read_text()

    assert "--target: 2.75rem;" in (UI / "tokens.css").read_text()  # 44 px
    assert "min-height: var(--target);" in rule(css, ".ds-btn")
    assert "min-height" not in rule(css, ".ds-btn-small")  # compact, never lower
