"""Knobs of a key set from the editor, with the file left as the user wrote it."""

import pytest
import yaml

from deckha import report
from deckha.web.store import BehaviourForm, ConfigStore, KeyForm, behaviour
from test_store_pages import SOURCE
from test_web import Site
from test_web_controls import send
from test_web_pages import put, view


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text(SOURCE)
    return file


def save(path, key: int = 0, **fields):
    store = ConfigStore(path)
    form = KeyForm(**({"entity": "light.desk"} | fields))
    return store.save_key(key, form, store.read().version)


def test_knobs_are_written_on_the_key_and_the_usual_touch_is_not(path):
    config = save(path, knobs={"0": "brightness", "2": "effect"}, activate="first")
    assert config.keys[0].knobs == {0: "brightness", 2: "effect"}
    written = path.read_text()
    assert "knobs: {0: brightness, 2: effect}} # desk" in written
    assert "activate" not in written


def test_another_touch_is_written_and_can_go_back_to_the_usual(path):
    save(path, knobs={"1": "color"}, activate="only")
    assert "activate: only" in path.read_text()
    assert save(path, knobs={"1": "color"}, activate="first").keys[0].activate == "first"


def test_a_form_that_says_nothing_of_the_knobs_leaves_them(path):
    save(path, knobs={"0": "brightness"}, activate="every")
    before = path.read_text()
    save(path)
    assert path.read_text() == before


def test_no_knobs_takes_both_settings_away(path):
    save(path, knobs={"0": "brightness"}, activate="every")
    save(path, knobs={})
    # the comment of the line may move along it, as when a long press is taken away
    assert " ".join(path.read_text().split()) == " ".join(SOURCE.split())


@pytest.mark.parametrize("fields", [{"entity": "fan.room"}, {"entity": "", "page": "media"}])
def test_knobs_do_not_follow_to_another_kind_of_thing(path, fields):
    save(path, knobs={"0": "color"}, activate="every")
    config = save(path, **fields)
    assert config.keys[0].knobs == {}
    assert "knobs" not in path.read_text() and "activate" not in path.read_text()


def test_a_parameter_of_the_wrong_kind_is_refused(path):
    with pytest.raises(ValueError, match="knobs"):
        save(path, knobs={"0": "preset"})
    assert path.read_text() == SOURCE


def timed(path, seconds):
    store = ConfigStore(path)
    shown = behaviour(store.read().config)
    form = BehaviourForm(shown["standby"], shown["homeAfter"], shown["rules"], seconds)
    return store.save_behaviour(form, store.read().version)


def test_how_long_the_knobs_stay_is_written_only_when_it_differs(path):
    assert timed(path, 10).knob_seconds == 10 and path.read_text() == SOURCE
    assert timed(path, 30).knob_seconds == 30
    assert "knob_seconds: 30\n" in path.read_text()
    assert timed(path, None).knob_seconds == 30  # a form that says nothing of it
    assert timed(path, 10).knob_seconds == 10


@pytest.mark.parametrize("seconds", [1, 601, "20", True])
def test_a_wrong_time_is_refused(path, seconds):
    with pytest.raises(ValueError, match="3 to 600"):
        timed(path, seconds)


def test_diagnostics_keep_which_knob_does_what(path):
    save(path, knobs={"0": "brightness", "1": "color"}, activate="turning_on")
    text = report.setup(yaml.safe_load(path.read_text()), report.Masker())
    assert "brightness" in text and "color" in text and "turning_on" in text
    assert "light.desk" not in text


@pytest.fixture
def site(fake_ha, tmp_path):
    fake_ha.states["light.desk"]["attributes"] = {
        "friendly_name": "Desk lamp",
        "supported_color_modes": ["hs"],
        "effect_list": ["Rainbow"],
    }
    fake_ha.states["light.plain"] = {
        "entity_id": "light.plain",
        "state": "off",
        "attributes": {"supported_color_modes": ["onoff"]},
    }
    return Site(fake_ha, tmp_path / "keys.yaml")


async def test_over_http(site):
    async with site as s:
        await s.sign_in()
        _, found = await send(s, "GET", "/api/entities")
        offered = {entity["id"]: entity["knobs"] for entity in found}
        assert offered["light.desk"] == ["brightness", "color", "effect"]
        assert offered["light.plain"] == []
        status, body = await put(
            s, "/api/keys/0", "home", entity="light.desk", knobs={"1": "color"}, activate="every"
        )
        assert status == 200, body
        binding = (await view(s))["keys"][0]["binding"]
        assert (binding["knobs"], binding["activate"]) == ({"1": "color"}, "every")
        assert (await view(s))["behaviour"]["knobSeconds"] == 10
        shown = await view(s)
        body = {"version": shown["version"]} | shown["behaviour"] | {"knobSeconds": 45}
        status, reply = await send(s, "PUT", "/api/behaviour", body)
        assert status == 200, reply
        assert s.bridge.config.knob_seconds == 45


@pytest.mark.parametrize(
    "fields", [{"knobs": ["color"]}, {"knobs": {"0": 3}}, {"activate": 1, "knobs": {"0": "color"}}]
)
async def test_nonsense_over_http_is_refused(site, fields):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        status, _ = await put(s, "/api/keys/0", "home", entity="light.desk", **fields)
        assert status == 400
        assert s.path.read_text() == before
