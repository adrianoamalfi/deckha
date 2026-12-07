"""Looking for a newer release: only when asked, answered from a fake GitHub here."""

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from deckha import update
from test_web import Site
from test_web_controls import send

PAGE = "https://github.com/adrianoamalfi/deckha/releases/tag/"


def release(tag, **more):
    return {"tag_name": tag, "draft": False, "prerelease": False, "html_url": PAGE + tag,
            "body": "Notes"} | more  # fmt: skip


def test_versions_are_read_with_or_without_the_v():
    assert update.parse("v0.3.0") == (0, 3, 0) and update.parse("0.10.2") == (0, 10, 2)
    assert update.parse("v0.3") is None and update.parse("v0.3.0-rc1") is None


def test_the_newest_published_release_wins_prereleases_included():
    found = update.latest(
        [
            release("v0.2.0", prerelease=True),
            release("v0.10.0"),
            release("v0.9.0"),
            release("v9.9.9", draft=True),
            release("nightly"),
            release("v1.0.0", html_url="https://evil.example/v1.0.0"),
            "text",
            {"tag_name": 5},
        ]
    )
    assert found and found.tag == "v0.10.0" and found.notes == "Notes"
    assert update.latest([release("v0.2.0", prerelease=True)]).prerelease is True


@pytest.mark.parametrize("answer", [None, {}, [], ["x"], [release("bad")]])
def test_no_usable_release_is_none(answer):
    assert update.latest(answer) is None


async def serve(answer, status=200):
    calls = []

    async def handler(request):
        calls.append(request.headers.get("User-Agent"))
        return web.json_response(answer, status=status)

    app = web.Application()
    app.router.add_get("/releases", handler)
    server = TestServer(app)
    await server.start_server()
    return server, calls


async def test_a_newer_release_is_told_and_the_answer_is_kept():
    server, calls = await serve([release("v0.4.0"), release("v0.3.0")])
    try:
        found = update.Updates("0.3.0", str(server.make_url("/releases")))
        first = await found.check()
        assert first["newer"] is True and first["latest"]["version"] == "0.4.0"
        assert await found.check() == first and len(calls) == 1
        assert await found.check(force=True) == first and len(calls) == 1  # too soon to ask again
    finally:
        await server.close()


async def test_the_same_or_an_older_release_is_not_newer():
    server, _ = await serve([release("v0.3.0")])
    try:
        assert (await update.Updates("0.3.0", str(server.make_url("/releases"))).check())[
            "newer"
        ] is False
        assert (await update.Updates("0.4.0", str(server.make_url("/releases"))).check())[
            "newer"
        ] is False
    finally:
        await server.close()


@pytest.mark.parametrize(
    ("answer", "status", "said"),
    [([release("v0.4.0")], 403, "403"), ([], 200, "No release"), ({"x": 1}, 200, "No release")],
)
async def test_a_bad_answer_is_a_problem_not_a_failure(answer, status, said):
    server, _ = await serve(answer, status)
    try:
        found = await update.Updates("0.3.0", str(server.make_url("/releases"))).check()
        assert said in found["problem"] and found["latest"] is None and found["newer"] is False
    finally:
        await server.close()


async def test_a_host_that_cannot_be_reached_is_a_problem():
    found = await update.Updates("0.3.0", "http://127.0.0.1:9/releases").check()
    assert "cannot be reached" in found["problem"]
    again = await update.Updates("0.3.0", "http://127.0.0.1:9/releases").check()
    assert again["problem"]


async def test_a_failure_is_not_asked_again_at_once():
    found = update.Updates("0.3.0", "http://127.0.0.1:9/releases")
    assert "cannot be reached" in (await found.check())["problem"]
    assert "a moment ago" in (await found.check(force=True))["problem"]


async def test_the_editor_tells_about_updates_only_to_a_signed_in_user(site):
    server, calls = await serve([release("v0.9.0")])
    try:
        async with site as s:
            s.web.updates = update.Updates("0.3.0", str(server.make_url("/releases")))
            assert (await send(s, "GET", "/api/update"))[0] == 401 and not calls
            await s.sign_in()
            status, body = await send(s, "GET", "/api/update?force=1")
            assert status == 200 and body["newer"] is True and body["latest"]["tag"] == "v0.9.0"
    finally:
        await server.close()


@pytest.fixture
def site(fake_ha, tmp_path):
    return Site(fake_ha, tmp_path / "keys.yaml")
