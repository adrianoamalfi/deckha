"""Knobs, buttons, brightness and the Home Assistant connection over HTTP."""

import pytest
from aiohttp import ClientSession, CookieJar
from aiohttp.test_utils import unused_port

from conftest import TOKEN, FakeHA, wait_until
from deckha.bridge.config import TOKEN_PLACEHOLDER, BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.web.server import WebEditor
from test_web import HEADERS, Site


@pytest.fixture
def site(fake_ha, tmp_path):
    return Site(fake_ha, tmp_path / "keys.yaml")


class FirstRun(Site):
    """A host that was just installed: no token yet."""

    def __init__(self, ha, path) -> None:
        path.write_text(
            'home_assistant:\n  url: "http://homeassistant.local:8123"\n'
            f'  token: "{TOKEN_PLACEHOLDER}"\nbrightness: 80\nkeys:\n  0_0:\n'
            "    tap: {entity: light.desk}\n"
        )
        self.path = path
        self.deck = FakeDeck()
        self.bridge = DeckBridge(BridgeConfig.load(path), deck=self.deck, retry_initial=0.02)
        self.bridge.editor_address = lambda: "http://192.0.2.7:8080"
        self.port = unused_port()
        self.web = WebEditor(
            self.bridge, path, host="127.0.0.1", port=self.port, connection_pause=0
        )
        self.url = f"http://127.0.0.1:{self.port}"

    async def __aenter__(self):
        await self.bridge.start()
        await self.web.start()
        self.http = ClientSession(self.url, cookie_jar=CookieJar(unsafe=True), headers=HEADERS)
        return self


@pytest.fixture
def first(fake_ha: FakeHA, tmp_path):
    return FirstRun(fake_ha, tmp_path / "keys.yaml")


async def send(s: Site, method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    async with s.http.request(method, url, json=body) as reply:
        return reply.status, await reply.json()


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("PUT", "/api/dials/0"),
        ("DELETE", "/api/dials/0?version=x"),
        ("PUT", "/api/buttons/0"),
        ("DELETE", "/api/buttons/0?version=x"),
        ("PUT", "/api/brightness"),
        ("PUT", "/api/connection"),
    ],
)
async def test_the_new_changes_need_a_session(site, method, url):
    async with site as s:
        before = s.path.read_text()
        status, _ = await send(s, method, url, {})
        assert status == 401
        assert s.path.read_text() == before


async def test_knobs_are_saved_read_back_and_removed(site):
    async with site as s:
        await s.sign_in()
        view = await s.deck_view()
        assert [dial["binding"] for dial in view["dials"]] == [None] * 3
        assert [button["binding"] for button in view["buttons"]] == [None] * 2
        form = {"version": view["version"], "turn": "light.desk", "step": 2, "press": "other",
                "pressEntity": "scene.movie", "label": "Desk", "icon": "", "hold": False,
        }  # fmt: skip
        status, body = await send(s, "PUT", "/api/dials/1", form)
        assert status == 200, body
        view = await s.deck_view()
        saved = view["dials"][1]["binding"]
        assert (saved["turn"], saved["step"], saved["press"]) == ("light.desk", 2, "other")
        assert (saved["pressEntity"], saved["label"]) == ("scene.movie", "Desk")
        assert view["dials"][1]["glyph"]
        assert s.bridge.config.dials[1].press == {"entity": "scene.movie"}
        s.deck.rotate_dial(1, 1)
        await wait_until(lambda: s.bridge.panel is not None)

        status, _ = await send(s, "DELETE", f"/api/dials/1?version={view['version']}")
        assert status == 200
        assert 1 not in s.bridge.config.dials


async def test_buttons_and_brightness_are_saved(site):
    async with site as s:
        await s.sign_in()
        version = (await s.deck_view())["version"]
        form = {"version": version, "entity": "scene.movie", "label": "Movie", "hold": True}
        status, body = await send(s, "PUT", "/api/buttons/0", form)
        assert status == 200, body
        view = await s.deck_view()
        assert view["buttons"][0]["binding"] == {
            "entity": "scene.movie",
            "service": None,
            "page": "",
            "label": "Movie",
            "hold": True,
        }
        status, body = await send(
            s, "PUT", "/api/brightness", {"version": view["version"], "brightness": 30}
        )
        assert status == 200, body
        assert s.deck.brightness == 30
        assert (await s.deck_view())["brightness"] == 30


@pytest.mark.parametrize(
    ("url", "form"),
    [
        ("/api/dials/3", {"turn": "light.desk", "press": "same"}),
        ("/api/dials/0", {"turn": "light.desk", "press": "same", "step": "2"}),
        ("/api/dials/0", {"turn": "light.desk", "press": "same", "step": True}),
        ("/api/buttons/2", {"entity": "light.desk"}),
        ("/api/buttons/0", {"entity": ""}),
        ("/api/brightness", {"brightness": 101}),
        ("/api/brightness", {"brightness": "50"}),
    ],
)
async def test_impossible_changes_are_refused(site, url, form):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        version = (await s.deck_view())["version"]
        status, body = await send(s, "PUT", url, {"version": version, **form})
        assert status in (400, 404), body
        assert s.path.read_text() == before


async def test_the_first_connection_is_made_from_the_editor(first, fake_ha, caplog):
    async with first as s:
        await s.sign_in()
        view = await s.deck_view()
        assert view["connection"] == {
            "url": "http://homeassistant.local:8123",
            "hasToken": False,
            "problem": "setup",
        }
        form = {"version": view["version"], "url": f"{fake_ha.url}/", "token": f" {TOKEN} "}
        status, body = await send(s, "PUT", "/api/connection", form)
        assert status == 200, body
        await wait_until(lambda: s.bridge.views.get(0) == "off")
        view = await s.deck_view()
        assert view["connection"] == {"url": fake_ha.url, "hasToken": True, "problem": None}
        assert view["ha"] == "online"
        assert TOKEN not in str(view) and TOKEN not in str(body) and TOKEN not in caplog.text
        assert BridgeConfig.load(s.path).ha_token == TOKEN


@pytest.mark.parametrize(
    ("url", "token", "says"),
    [
        ("HA", "wrong-token-123", "rejected"),
        ("http://127.0.0.1:1", TOKEN, "does not answer"),
        ("ha.local", TOKEN, "http://"),
        ("http://homeassistant.local:8123", "", "paste"),
        ("HA", "", "address"),
    ],
)
async def test_a_connection_that_does_not_work_is_not_saved(
    first, fake_ha, caplog, url, token, says
):
    async with first as s:
        await s.sign_in()
        before = s.path.read_text()
        form = {"version": (await s.deck_view())["version"], "token": token,
                "url": fake_ha.url if url == "HA" else url}  # fmt: skip
        status, body = await send(s, "PUT", "/api/connection", form)
        assert status == 400
        assert says.lower() in body["error"].lower()
        assert s.path.read_text() == before
        assert s.bridge.problem == "setup"
        assert token == "" or (token not in str(body) and token not in caplog.text)


async def test_the_stored_token_is_only_used_for_the_stored_address(site, fake_ha):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        version = (await s.deck_view())["version"]
        form = {"version": version, "url": "http://127.0.0.1:1", "token": ""}
        status, body = await send(s, "PUT", "/api/connection", form)
        assert status == 400 and "token" in body["error"]
        form["url"] = fake_ha.url
        status, body = await send(s, "PUT", "/api/connection", form)
        assert status == 200, body
        assert s.path.read_text() == before
        await wait_until(lambda: s.bridge.ha.online)


async def test_connection_tests_are_spaced_out(site, fake_ha):
    async with site as s:
        await s.sign_in()
        version = (await s.deck_view())["version"]
        form = {"version": version, "url": fake_ha.url, "token": "wrong-token-123"}
        assert (await send(s, "PUT", "/api/connection", form))[0] == 400
        status, body = await send(s, "PUT", "/api/connection", form)
        assert status == 429
        assert 0 < body["wait"] <= 5


async def test_a_knob_written_without_actions_does_not_break_the_page(site):
    async with site as s:
        await s.sign_in()
        s.path.write_text(s.path.read_text() + "dials:\n  0:\n    label: Spare\n")
        dial = (await s.deck_view())["dials"][0]
        assert (dial["binding"]["turn"], dial["binding"]["press"]) == ("", "none")
