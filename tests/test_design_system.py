"""The design system's files: libraries as shipped, tokens, icons, and how they are served."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from test_web import Site

ROOT = Path(__file__).parents[1]
STATIC = ROOT / "deckha/web/static"
VENDOR = STATIC / "vendor"
UI = STATIC / "ui"


@pytest.fixture
def site(fake_ha, tmp_path):
    return Site(fake_ha, tmp_path / "keys.yaml")


def manifest():
    return json.loads((VENDOR / "MANIFEST.json").read_text())


def test_every_vendored_file_is_in_the_manifest_and_unchanged():
    listed = {}
    for name, library in manifest()["libraries"].items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", library["version"]), f"{name} is not pinned"
        assert library["license"] and library["integrity"].startswith("sha512-")
        listed |= library["files"]
    for target, found in listed.items():
        data = (VENDOR / target).read_bytes()
        assert hashlib.sha256(data).hexdigest() == found["sha256"], f"{target} was changed"
    on_disk = {path.name for path in VENDOR.iterdir()} - {"MANIFEST.json"}
    assert on_disk == set(listed)


def test_each_library_ships_its_licence():
    for name in manifest()["libraries"]:
        assert "licen" in (VENDOR / f"LICENSE-{name}").read_text().lower()


def test_vendored_code_does_not_reach_out_or_build_code_from_text():
    for path in VENDOR.glob("*.mjs"):
        text = path.read_text()
        assert not re.search(r"https?://(?!www\.w3\.org/)", text), f"{path.name} names an address"
        assert "eval(" not in text and "new Function" not in text  # the CSP forbids both


def test_a_module_finds_its_neighbour_without_an_import_map():
    assert 'from"./preact.mjs"' in (VENDOR / "hooks.mjs").read_text()
    for path in (*UI.glob("*.mjs"), *VENDOR.glob("*.mjs")):
        for found in re.findall(
            r'^(?:import|export)\b[^"\n]*?from\s*"([^"]+)"', path.read_text(), re.M
        ):
            assert found.startswith(("./", "../")), f"{path.name} imports {found}"


def test_the_tokens_are_the_only_place_with_colours():
    for path in UI.glob("*.css"):
        if path.name in ("tokens.css", "icons.css"):
            continue
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", path.read_text()), f"{path.name}: use a token"


def test_every_token_used_is_defined():
    tokens = (UI / "tokens.css").read_text()
    defined = set(re.findall(r"(--[a-z0-9-]+)\s*:", tokens))
    for path in (*UI.glob("*.css"), *UI.glob("*.mjs")):
        used = set(re.findall(r"var\((--[a-z0-9-]+)", path.read_text()))
        used = {name for name in used if not name.endswith("-")}  # built in a template
        assert used <= defined, f"{path.name}: {sorted(used - defined)}"


def test_every_icon_of_the_chrome_is_a_real_glyph_of_the_shipped_font():
    codes = json.loads((ROOT / "deckha/assets/materialdesignicons.json").read_text())
    found = re.findall(
        r'\.icon-([a-z0-9-]+)::before \{ content: "\\([0-9A-F]+)"', (UI / "icons.css").read_text()
    )
    assert len(found) > 10
    for name, code in found:
        assert int(code, 16) == codes[name], f"icon-{name} points at the wrong glyph"


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("/ui/tokens.css", "text/css"),
        ("/ui/html.mjs", "text/javascript"),
        ("/vendor/preact.mjs", "text/javascript"),
        ("/vendor/MANIFEST.json", "application/json"),
    ],
)
async def test_the_design_system_files_are_served_with_their_type(site, url, kind):
    async with site as s:
        async with s.http.get(url) as reply:
            assert reply.status == 200
            assert reply.headers["Content-Type"].startswith(kind)
            assert "default-src 'self'" in reply.headers["Content-Security-Policy"]


@pytest.mark.parametrize(
    "url", ["/ui/missing.css", "/ui/..%2Fapp.js", "/vendor/LICENSE-htm", "/ui/catalog.html"]
)
async def test_nothing_else_is_served_from_those_folders(site, url):
    async with site as s:
        async with s.http.get(url) as reply:
            assert reply.status == 404


async def test_the_catalog_is_off_unless_asked_for(site, monkeypatch):
    monkeypatch.delenv("DECKHA_CATALOG", raising=False)
    async with site as s:
        async with s.http.get("/catalog") as reply:
            assert reply.status == 404


async def test_the_catalog_is_served_in_development(site, monkeypatch):
    monkeypatch.setenv("DECKHA_CATALOG", "1")
    async with site as s:
        async with s.http.get("/catalog") as reply:
            assert reply.status == 200 and "DeckHA components" in await reply.text()
