"""The wide window in the web editor's interface."""

import io

import pytest
from PIL import Image

from conftest import TOKEN, wait_until
from deckha.bridge.window import Readings
from deckha.hid.layout import WIDE_KEY, WIDE_SIZE
from test_web import Site
from test_web_controls import send
from test_web_pages import add, view

INDOOR = {"entity": "sensor.indoor", "label": "Indoor"}


@pytest.fixture
def site(fake_ha, tmp_path):
    fake_ha.states["sensor.indoor"] = {
        "entity_id": "sensor.indoor",
        "state": "21.4",
        "attributes": {"unit_of_measurement": "°C", "friendly_name": "Indoor"},
    }
    fake_ha.states["media_player.room"] = {
        "entity_id": "media_player.room",
        "state": "idle",
        "attributes": {},
    }
    return Site(fake_ha, tmp_path / "keys.yaml")


async def save(s: Site, page: str = "home", **changes) -> tuple[int, dict]:
    shown = await view(s, page)
    window = shown["window"]
    body = {
        "version": shown["version"],
        "page": page,
        "views": window["views"],
        "player": window["player"],
        "weather": window["weather"],
        "preferred": window["preferred"],
        "values": window["values"] if window["own"] else None,
    } | changes
    return await send(s, "PUT", "/api/window", body)


@pytest.mark.parametrize(
    ("method", "url"),
    [("PUT", "/api/window"), ("GET", "/api/window.png")],
)
async def test_the_window_needs_a_session(site, method, url):
    async with site as s:
        before = s.path.read_text()
        status, _ = await send(s, method, url, {} if method == "PUT" else None)
        assert status == 401
        assert s.path.read_text() == before


async def test_a_window_not_in_use_shows_the_clock(site):
    async with site as s:
        await s.sign_in()
        window = (await view(s))["window"]
        assert (window["on"], window["shows"], window["stamp"]) == (False, "clock", None)
        status, _ = await send(s, "GET", "/api/window.png")
        assert status == 404


async def test_choosing_values_and_a_view_puts_them_on_the_deck(site):
    async with site as s:
        await s.sign_in()
        status, body = await save(
            s,
            views=["clock", "values"],
            player="media_player.room",
            values=[INDOOR],
            preferred="values",
        )
        assert status == 200, body
        await wait_until(lambda: isinstance(s.bridge.panel, Readings))
        window = (await view(s))["window"]
        assert window == {
            "on": True,
            "views": ["clock", "values"],
            "player": "media_player.room",
            "weather": "",
            "preferred": "values",
            "own": True,
            "values": [
                {"entity": "sensor.indoor", "label": "Indoor", "icon": "", "min": None, "max": None}
            ],
            "style": "numbers",
            "shows": "values",
            "stamp": window["stamp"],
        }
        async with s.http.get("/api/window.png") as reply:
            picture = await reply.read()
        assert Image.open(io.BytesIO(picture)).size == WIDE_SIZE
        assert picture == s.deck.window
        s.deck.press_key(WIDE_KEY)
        await wait_until(lambda: s.deck.window is None)


async def test_a_page_says_whether_the_values_are_its_own(site):
    async with site as s:
        await s.sign_in()
        name = await add(s, "Garden")
        await save(s, values=[INDOOR])
        window = (await view(s, name))["window"]
        assert window["own"] is False and window["values"][0]["label"] == "Indoor"
        status, body = await save(s, name, values=[])
        assert status == 200, body
        window = (await view(s, name))["window"]
        assert window["own"] is True and window["values"] == []
        status, _ = await save(s, name, values=None)
        assert status == 200
        assert (await view(s, name))["window"]["own"] is False


@pytest.mark.parametrize(
    "changes",
    [
        {"views": []},
        {"views": "clock"},
        {"views": [3]},
        {"player": 3},
        {"weather": 3},
        {"weather": "light.desk"},
        {"values": "sensor.indoor"},
        {"values": [{"entity": 3}]},
        {"preferred": "big"},
        {"page": "nowhere"},
    ],
)
async def test_wrong_window_settings_are_refused(site, changes):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        status, reply = await save(s, **changes)
        assert status == 400, reply
        assert TOKEN not in str(reply)
        assert s.path.read_text() == before


async def test_entities_that_can_only_be_read_are_offered_for_values_only(site):
    async with site as s:
        await s.sign_in()
        _, keys = await send(s, "GET", "/api/entities")
        _, readable = await send(s, "GET", "/api/entities?read=1")
        assert "sensor.indoor" not in [entity["id"] for entity in keys]
        assert "sensor.indoor" in [entity["id"] for entity in readable]


async def test_a_weather_entity_and_view_are_saved_and_shown_again(site):
    async with site as s:
        await s.sign_in()
        status, body = await save(
            s, views=["clock", "weather"], weather="weather.home", preferred=""
        )
        assert status == 200, body
        assert 'weather: "weather.home"' in s.path.read_text()
        window = (await view(s))["window"]
        assert window["weather"] == "weather.home"
        assert window["views"] == ["clock", "weather"]
        status, body = await save(s, weather="")
        assert status == 200, body
        assert "weather:" not in s.path.read_text()
