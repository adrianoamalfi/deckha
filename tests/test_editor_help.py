"""Undo, and what the editor asks the daemon in order to explain a choice."""

import io

import pytest
from PIL import Image

from test_web import Site
from test_web_arrange import do, place, version
from test_web_controls import send
from test_web_pages import add, put, view


@pytest.fixture
def site(fake_ha, tmp_path):
    fake_ha.states["light.dim"] = {
        "entity_id": "light.dim",
        "state": "off",
        "attributes": {"supported_color_modes": ["brightness"]},
    }
    fake_ha.states["scene.movie"] = {"entity_id": "scene.movie", "state": "x", "attributes": {}}
    fake_ha.states["media_player.room"] = {
        "entity_id": "media_player.room",
        "state": "idle",
        "attributes": {},
    }
    fake_ha.states["sensor.indoor"] = {
        "entity_id": "sensor.indoor",
        "state": "21.4",
        "attributes": {"unit_of_measurement": "°C", "device_class": "temperature"},
    }
    return Site(fake_ha, tmp_path / "keys.yaml")


async def picture(s, url, body):
    async with s.http.post(url, json=body) as reply:
        data = await reply.read()
        return reply.status, data, reply.headers


async def move_key(s, source=0, target=4):
    body = {"kind": "keys", "from": place("home", source), "to": place("home", target)}
    status, answer = await do(s, "/api/move", body)
    assert status == 200, answer


@pytest.mark.parametrize("url", ["/api/undo", "/api/window/preview"])
async def test_the_new_requests_need_a_session(site, url):
    async with site as s:
        status, _ = await send(s, "POST", url, {})
        assert status == 401


async def test_a_move_can_be_undone_once(site):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        await move_key(s)
        status, body = await do(s, "/api/undo", {})
        assert status == 200, body
        assert s.path.read_text() == before
        assert 0 in s.bridge.config.keys and 4 not in s.bridge.config.keys
        status, body = await do(s, "/api/undo", {})
        assert (status, body["error"]) == (409, "There is nothing to undo any more")


async def test_a_file_changed_by_hand_is_not_undone(site):
    async with site as s:
        await s.sign_in()
        await move_key(s)
        old = await version(s)
        s.path.write_text(s.path.read_text() + "# mine\n")
        status, _ = await send(s, "POST", "/api/undo", {"version": old})
        assert status == 409
        status, _ = await do(s, "/api/undo", {})
        assert status == 409
        assert s.path.read_text().endswith("# mine\n")


async def test_a_removed_page_comes_back(site):
    async with site as s:
        await s.sign_in()
        name = await add(s, "Extra")
        before = s.path.read_text()
        status, _ = await send(s, "DELETE", f"/api/pages/{name}?version={await version(s)}")
        assert status == 200
        status, body = await do(s, "/api/undo", {})
        assert status == 200, body
        assert s.path.read_text() == before and name in s.bridge.config.pages


async def test_a_sub_page_says_where_it_is_opened_from(site):
    async with site as s:
        await s.sign_in()
        name = await add(s, "Lamps", sub=True)
        pages = {page["name"]: page for page in (await view(s))["pages"]}
        assert pages[name]["openedFrom"] == []
        status, body = await put(s, "/api/keys/3", "home", page_to=name)
        assert status == 200, body
        pages = {page["name"]: page for page in (await view(s))["pages"]}
        assert pages[name]["openedFrom"] == ["Home"]
        assert pages["home"]["openedFrom"] == []


@pytest.mark.parametrize(
    ("form", "level"),
    [
        ({"entity": "light.dim"}, "now"),
        ({"entity": "light.desk"}, "later"),  # off, and says nothing about dimming
        ({"entity": "scene.movie"}, "never"),
        ({"entity": "media_player.room"}, "later"),
        ({"entity": "media_player.room", "service": "media_next_track"}, "never"),
        ({"entity": "light.absent"}, "later"),
        ({"page_to": "next"}, "never"),
    ],
)
async def test_a_preview_says_whether_there_is_a_level(site, form, level):
    async with site as s:
        await s.sign_in()
        status, _, headers = await picture(s, "/api/preview", {"index": 1, **form})
        assert status == 200
        assert headers["X-Level"] == level


async def test_a_held_key_can_be_previewed_while_held(site):
    async with site as s:
        await s.sign_in()
        form = {"index": 1, "entity": "light.desk", "hold": True}
        _, waiting, _ = await picture(s, "/api/preview", form)
        status, held, _ = await picture(s, "/api/preview", form | {"held": True})
        assert status == 200 and held != waiting


def values_form(style="", **more):
    return {
        "view": "values",
        "style": style,
        "values": [{"entity": "sensor.indoor", "label": "In"}],
        "player": "",
    } | more


async def test_the_window_is_previewed_before_saving(site):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        drawn = {}
        for style in ("numbers", "arcs", "bars", "big"):
            status, drawn[style], _ = await picture(s, "/api/window/preview", values_form(style))
            assert status == 200
            assert Image.open(io.BytesIO(drawn[style])).size == (458, 196)
        assert len(set(drawn.values())) == 4
        assert s.path.read_text() == before


async def test_values_left_to_the_first_page_are_taken_from_it(site):
    async with site as s:
        await s.sign_in()
        status, body, _ = await picture(s, "/api/window/preview", values_form(values=None))
        assert status == 404 and b"Choose a value" in body


@pytest.mark.parametrize(
    ("form", "status", "words"),
    [
        (values_form(values=[]), 404, "Choose a value"),
        (values_form(view="playing"), 404, "Choose a media player"),
        (values_form(view="playing", player="media_player.room"), 404, "Nothing is playing"),
        (values_form(view="clock"), 400, "view"),
        (values_form(style="pie"), 400, "style"),
        (values_form(values="x"), 400, "values"),
        (values_form(player=3), 400, "player"),
        (values_form(view="weather"), 404, "Choose a weather"),
        (values_form(view="weather", weather="weather.home"), 404, "no weather"),
        (values_form(weather=3), 400, "weather"),
    ],
)
async def test_a_window_with_nothing_to_draw_says_why(site, form, status, words):
    async with site as s:
        await s.sign_in()
        found, body, _ = await picture(s, "/api/window/preview", form)
        assert found == status, body
        assert words.encode() in body


async def test_a_change_that_changes_nothing_leaves_nothing_to_undo(site):
    async with site as s:
        await s.sign_in()
        await move_key(s)
        status, _ = await send(s, "POST", "/api/copy", {"kind": "keys"} | place("home", 4))
        assert status == 200
        status, _ = await do(s, "/api/paste", {"kind": "keys"} | place("home", 4))
        assert status == 200
        status, _ = await do(s, "/api/undo", {})
        assert status == 409


async def test_the_weather_is_previewed_before_saving(site, fake_ha):
    async with site as s:
        await s.sign_in()
        fake_ha.states["weather.home"] = {
            "entity_id": "weather.home",
            "state": "sunny",
            "attributes": {"temperature": 19, "humidity": 55},
        }
        await fake_ha.push(fake_ha.states["weather.home"])
        before = s.path.read_text()
        status, body, _ = await picture(
            s, "/api/window/preview", values_form(view="weather", weather="weather.home")
        )
        assert status == 200
        assert Image.open(io.BytesIO(body)).size == (458, 196)
        assert s.path.read_text() == before
