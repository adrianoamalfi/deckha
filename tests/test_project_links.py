"""Anyone who meets DeckHA can find the project on GitHub and report a problem."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = "https://github.com/adrianoamalfi/deckha"
ISSUES = f"{REPOSITORY}/issues"


def text(path: str) -> str:
    return (ROOT / path).read_text()


def test_the_editor_links_to_the_project_and_its_issues():
    page = text("deckha/web/static/index.html")
    assert f'href="{REPOSITORY}"' in page
    assert f'href="{ISSUES}/new/choose"' in page
    assert page.count('rel="noopener noreferrer"') >= 2  # both open away from the editor


def test_the_documents_say_where_to_report_a_problem():
    for path in ("README.md", "site/src/content/docs/docs/troubleshooting.md"):
        assert ISSUES in text(path), path


def test_a_bug_report_asks_for_diagnostics_and_warns_about_the_token():
    form = yaml.safe_load(text(".github/ISSUE_TEMPLATE/bug_report.yml"))
    asked = str(form).lower()
    assert "diagnostics" in asked and "token" in asked
    assert yaml.safe_load(text(".github/ISSUE_TEMPLATE/feature_request.yml"))["body"]
