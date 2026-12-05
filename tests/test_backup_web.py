"""Backup, restore and diagnostics through the web editor, with a fake Home Assistant."""

import pytest

from conftest import TOKEN, wait_until
from deckha.web import backup
from test_web import site  # noqa: F401 (fixture)

REQUESTS = [
    ("GET", "/api/backup"),
    ("GET", "/api/diagnostics"),
    ("POST", "/api/restore/check"),
    ("POST", "/api/restore?version=x"),
]
NEW = b"keys:\n  0_0: {label: Hall, tap: {entity: light.desk}}\nbrightness: 40\n"


@pytest.mark.parametrize(("method", "url"), REQUESTS)
async def test_only_who_signed_in_gets_or_changes_anything(site, method, url):  # noqa: F811
    async with site as s:
        before = s.path.read_text()
        async with s.http.request(method, url, data=NEW) as reply:
            assert reply.status == 401
            assert "light" not in await reply.text()
        assert s.path.read_text() == before


@pytest.mark.parametrize(
    ("url", "name", "held"),
    [
        ("/api/backup", "deckha-backup-", "light.desk"),
        ("/api/diagnostics", "deckha-diagnostics-", "## Machine"),
    ],
)
async def test_a_download_is_a_file_without_secrets(site, url, name, held):  # noqa: F811
    async with site as s:
        await s.sign_in()
        async with s.http.get(url) as reply:
            assert reply.status == 200
            assert f'attachment; filename="{name}' in reply.headers["Content-Disposition"]
            assert reply.headers["Cache-Control"] == "no-store"
            text = await reply.text()
        assert held in text and TOKEN not in text and "127.0.0.1" not in text


async def test_a_file_is_looked_at_then_restored_and_can_be_undone(site):  # noqa: F811
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        async with s.http.post("/api/restore/check", data=NEW) as reply:
            assert reply.status == 200
            assert await reply.json() == {"pages": 1, "keys": 1, "knobs": 0, "missing": []}
        assert s.path.read_text() == before
        version = (await s.deck_view())["version"]
        async with s.http.post(f"/api/restore?version={version}", data=NEW) as reply:
            assert reply.status == 200, await reply.text()
        view = await s.deck_view()
        assert view["keys"][0]["binding"]["label"] == "Hall" and view["brightness"] == 40
        assert view["ha"] == "online" and TOKEN in s.path.read_text()
        await wait_until(lambda: s.deck.brightness == 40)
        async with s.http.post("/api/undo", json={"version": view["version"]}) as reply:
            assert reply.status == 200
        assert s.path.read_text() == before


async def test_a_file_larger_than_other_requests_is_accepted_within_limits(site):  # noqa: F811
    async with site as s:
        await s.sign_in()
        large = NEW + b"# note\n" * 5000
        async with s.http.post("/api/restore/check", data=large) as reply:
            assert reply.status == 200, await reply.text()
        huge = NEW + b"#" * backup.LIMIT
        async with s.http.post("/api/restore/check", data=huge) as reply:
            assert reply.status == 400
            assert "too large" in (await reply.json())["error"]


async def test_a_wrong_file_and_a_stale_page_are_refused(site):  # noqa: F811
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        async with s.http.post("/api/restore/check", data=b"colour: red\n") as reply:
            assert reply.status == 400
            assert "colour" in (await reply.json())["error"]
        async with s.http.post("/api/restore?version=old", data=NEW) as reply:
            assert reply.status == 409
        assert s.path.read_text() == before
