"""The web editor over HTTP, with a fake Home Assistant and a fake deck."""

import io

import pytest
from aiohttp import ClientSession, CookieJar
from aiohttp.test_utils import unused_port
from PIL import Image

from conftest import TOKEN, wait_until
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import CodePanel, DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.web.server import WebEditor

HEADERS = {"X-DeckHA": "1"}


class Site:
    def __init__(self, ha, path) -> None:
        path.write_text(
            f'home_assistant:\n  url: "{ha.url}"\n  token: "{TOKEN}"\n'
            "keys:\n  # desk\n  0_0:\n    label: Desk\n    tap: {entity: light.desk}\n"
        )
        self.path = path
        self.deck = FakeDeck()
        self.bridge = DeckBridge(BridgeConfig.load(path), deck=self.deck, retry_initial=0.02)
        self.port = unused_port()
        self.web = WebEditor(self.bridge, path, host="127.0.0.1", port=self.port)
        self.url = f"http://127.0.0.1:{self.port}"

    async def __aenter__(self):
        await self.bridge.start()
        await self.web.start()
        await wait_until(lambda: self.bridge.views.get(0) == "off")
        self.http = ClientSession(self.url, cookie_jar=CookieJar(unsafe=True), headers=HEADERS)
        return self

    async def __aexit__(self, *exc):
        await self.http.close()
        await self.web.stop()
        await self.bridge.stop()

    async def sign_in(self) -> None:
        async with self.http.post("/api/pair/request") as reply:
            assert reply.status == 200
        await wait_until(lambda: isinstance(self.bridge.panel, CodePanel))
        async with self.http.post("/api/pair", json={"code": self.bridge.panel.code}) as reply:
            assert reply.status == 200

    async def deck_view(self) -> dict:
        async with self.http.get("/api/deck") as reply:
            assert reply.status == 200
            return await reply.json()


@pytest.fixture
def site(fake_ha, tmp_path):
    fake_ha.states["light.desk"]["attributes"]["friendly_name"] = "Desk lamp"
    return Site(fake_ha, tmp_path / "keys.yaml")


PROTECTED = [
    ("GET", "/api/deck"),
    ("GET", "/api/entities"),
    ("GET", "/api/icons?q=lamp"),
    ("GET", "/api/keys/0.png"),
    ("POST", "/api/preview"),
    ("PUT", "/api/keys/0"),
    ("DELETE", "/api/keys/0?version=x"),
]


@pytest.mark.parametrize(("method", "url"), PROTECTED)
async def test_nothing_is_told_or_changed_without_signing_in(site, method, url):
    async with site as s:
        before = s.path.read_text()
        async with s.http.request(method, url, json={}) as reply:
            assert reply.status == 401
            assert "light" not in await reply.text()
        assert s.path.read_text() == before


async def test_the_code_on_the_deck_signs_in_and_disappears(site, caplog):
    async with site as s:
        async with s.http.post("/api/pair/request") as reply:
            body = await reply.json()
        await wait_until(lambda: isinstance(s.bridge.panel, CodePanel))
        code = s.bridge.panel.code
        assert code not in str(body)
        async with s.http.post("/api/pair", json={"code": "nope"}) as reply:
            assert reply.status == 403
        async with s.http.post("/api/pair", json={"code": code}) as reply:
            assert reply.status == 200
            cookie = reply.headers["Set-Cookie"]
            assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
        await wait_until(lambda: s.bridge.panel is None)
        await s.deck_view()
        assert code not in caplog.text
        async with s.http.post("/api/signout") as reply:
            assert reply.status == 200
        async with s.http.get("/api/deck") as reply:
            assert reply.status == 401


async def test_too_many_wrong_codes_say_how_long_to_wait(site):
    async with site as s:
        async with s.http.post("/api/pair/request"):
            pass
        for _ in range(5):
            async with s.http.post("/api/pair", json={"code": "x"}):
                pass
        async with s.http.post("/api/pair/request") as reply:
            assert reply.status == 429
            assert (await reply.json())["wait"] == 60


async def test_other_sites_cannot_make_the_browser_act(site):
    async with site as s:
        async with ClientSession(s.url) as plain, plain.post("/api/pair/request") as reply:
            assert reply.status == 403
        for headers in ({"Origin": "http://evil.example"}, {"Host": "evil.example"}):
            async with s.http.post("/api/pair/request", headers=headers) as reply:
                assert reply.status == 403
        assert s.bridge.panel is None


async def test_the_page_and_its_files_are_served_with_a_strict_policy(site):
    async with site as s:
        for url in ("/", "/app.css", "/app.js", "/inter.ttf", "/mdi.ttf"):
            async with s.http.get(url) as reply:
                assert reply.status == 200, url
                assert "default-src 'self'" in reply.headers["Content-Security-Policy"]
        async with s.http.get("/keys.yaml") as reply:
            assert reply.status == 404


async def test_the_deck_view_lists_the_keys_and_never_the_token(site):
    async with site as s:
        await s.sign_in()
        view = await s.deck_view()
        assert len(view["keys"]) == 13
        assert view["keys"][0]["binding"]["entity"] == "light.desk"
        assert view["keys"][0]["binding"]["label"] == "Desk"
        assert view["keys"][1]["binding"] is None
        assert (view["deck"], view["ha"], view["error"]) == (True, "online", None)
        assert TOKEN not in str(view)
        async with s.http.get("/api/keys/0.png") as reply:
            assert await reply.read() == s.deck.images[0]
        async with s.http.get("/api/keys/1.png") as reply:
            assert reply.status == 404


async def test_entities_and_icons_can_be_searched(site):
    async with site as s:
        await s.sign_in()
        async with s.http.get("/api/entities") as reply:
            entities = {entity["id"]: entity for entity in await reply.json()}
        assert entities["light.desk"]["name"] == "Desk lamp"
        assert entities["light.desk"]["risk"] is None
        assert entities["lock.door"]["risk"] is None  # its default service locks
        assert entities["cover.garage"]["risk"]
        async with s.http.get("/api/icons?q=lightbulb") as reply:
            found = await reply.json()
        assert 0 < len(found) <= 48
        assert all("lightbulb" in icon["name"] for icon in found)


async def test_a_preview_changes_nothing(site):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        form = {"index": 0, "entity": "light.desk", "label": "Other", "icon": "mdi:fan"}
        async with s.http.post("/api/preview", json=form) as reply:
            assert reply.status == 200
            picture = await reply.read()
        assert Image.open(io.BytesIO(picture)).size == (196, 196)
        assert picture != s.deck.images[0]
        assert s.path.read_text() == before


async def test_saving_updates_the_file_and_the_deck(site, caplog):
    async with site as s:
        await s.sign_in()
        version = (await s.deck_view())["version"]
        form = {"version": version, "entity": "scene.movie", "label": "Movie", "hold": False}
        async with s.http.put("/api/keys/1", json=form) as reply:
            assert reply.status == 200, await reply.text()
        await wait_until(lambda: s.bridge.views.get(1) == "neutral")
        assert "# desk" in s.path.read_text()
        assert s.bridge.config.keys[1].tap == {"entity": "scene.movie"}
        version = (await s.deck_view())["version"]
        async with s.http.delete(f"/api/keys/1?version={version}") as reply:
            assert reply.status == 200
        await wait_until(lambda: 1 not in s.bridge.views)
        assert "scene.movie" not in s.path.read_text()
        assert TOKEN not in caplog.text


@pytest.mark.parametrize(
    "wrong",
    [
        {"entity": "nonsense"},
        {"entity": "light.desk", "icon": "/etc/passwd"},
        {"entity": "light.desk", "label": 5},
        {"entity": "light.desk", "hold": "yes"},
        {},
    ],
)
async def test_a_wrong_value_is_refused(site, wrong):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        version = (await s.deck_view())["version"]
        for request in (
            s.http.put("/api/keys/0", json=wrong | {"version": version}),
            s.http.post("/api/preview", json=wrong | {"index": 0}),
        ):
            async with request as reply:
                assert reply.status == 400
                assert (await reply.json())["error"]
        assert s.path.read_text() == before


async def test_an_old_page_cannot_overwrite_a_newer_file(site):
    async with site as s:
        await s.sign_in()
        version = (await s.deck_view())["version"]
        s.path.write_text(s.path.read_text() + "# by hand\n")
        form = {"version": version, "entity": "light.desk"}
        async with s.http.put("/api/keys/0", json=form) as reply:
            assert reply.status == 409


async def test_a_broken_file_is_explained_without_its_content(site):
    async with site as s:
        await s.sign_in()
        s.path.write_text(f'home_assistant:\n  token: "{TOKEN}\n')
        view = await s.deck_view()
        assert "Invalid YAML" in view["error"]
        assert view["version"] is None
        assert TOKEN not in str(view)


async def test_without_a_deck_no_code_is_made(site):
    async with site as s:
        s.deck.connected = False
        async with s.http.post("/api/pair/request") as reply:
            assert reply.status == 503
        s.deck.connected = True


async def test_a_busy_port_does_not_stop_the_deck(site, caplog):
    async with site as s:
        second = WebEditor(s.bridge, s.path, host="127.0.0.1", port=s.port)
        await second.start()
        assert "web editor is not available" in caplog.text
        await second.stop()


async def test_an_impossible_port_does_not_stop_the_deck(site, caplog):
    async with site as s:
        second = WebEditor(s.bridge, s.path, host="127.0.0.1", port=70000)
        await second.start()
        assert "web editor is not available" in caplog.text
        await second.stop()
