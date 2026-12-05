"""Page icons, and the dot saying that something is on behind a key that opens a page."""

import io

import pytest
from PIL import Image, ImageChops

from conftest import TOKEN, wait_until
from deckha.bridge import activity
from deckha.bridge.config import HOME, BridgeConfig, KeyBinding
from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer
from test_pages import Deck

CONNECTION = f'home_assistant: {{url: "http://ha.local:8123", token: "{TOKEN}"}}\n'


def load(tmp_path, body: str) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(CONNECTION + body)
    return BridgeConfig.load(path)


# --- the file ---


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("", None),
        ("dot: true", None),
        ("dot: false", ()),
        ("dot: off", ()),
        ("dot: [light.desk, cover.living]", ("light.desk", "cover.living")),
    ],
)
def test_what_counts_for_the_dot_of_a_page(tmp_path, written, expected):
    config = load(tmp_path, f"pages:\n  media:\n    sub: true\n    {written}\n")
    assert config.dot_on("media") == expected


def test_a_page_and_the_first_one_can_have_an_icon(tmp_path):
    config = load(
        tmp_path,
        "pages:\n  home: {icon: 'mdi:home', dot: false}\n  media: {icon: 'mdi:music'}\n  x: {}\n",
    )
    assert [config.icon_on(name) for name in (HOME, "media", "x")] == [
        "mdi:home",
        "mdi:music",
        None,
    ]
    assert config.dot_on(HOME) == () and config.dot_on("media") is None


@pytest.mark.parametrize(
    ("written", "complaint"),
    [
        ("icon: sofa.png", "pages.media.icon"),
        ("icon: mdi:no-such-icon", "pages.media.icon"),
        ("icon: 3", "pages.media.icon"),
        ("dot: yellow", "pages.media.dot"),
        ("dot: 1", "pages.media.dot"),
        ("dot: []", "write dot: false"),
        ("dot: [desk]", "pages.media.dot"),
        ("dot: [light.desk, light.desk]", "once"),
    ],
)
def test_wrong_page_settings_are_explained(tmp_path, written, complaint):
    with pytest.raises(ValueError, match=complaint):
        load(tmp_path, f"pages:\n  media:\n    {written}\n")


# --- what counts ---


@pytest.mark.parametrize(
    ("entity", "state", "attributes", "lit"),
    [
        ("light.a", "on", {}, True),
        ("light.a", "off", {}, False),
        ("light.a", "unavailable", {}, False),
        ("light.a", "unknown", {}, False),
        ("switch.a", "on", {}, True),
        ("input_boolean.a", "on", {}, True),
        ("fan.a", "off", {}, False),
        ("media_player.a", "playing", {}, True),
        ("media_player.a", "buffering", {}, True),
        ("media_player.a", "on", {}, False),
        ("media_player.a", "paused", {}, False),
        ("media_player.a", "idle", {}, False),
        ("climate.a", "heat", {"hvac_action": "heating"}, True),
        ("climate.a", "heat", {"hvac_action": "preheating"}, True),
        ("climate.a", "cool", {"hvac_action": "cooling"}, True),
        ("climate.a", "dry", {"hvac_action": "drying"}, True),
        ("climate.a", "heat", {"hvac_action": "idle"}, False),
        ("climate.a", "heat", {"hvac_action": "off"}, False),
        ("climate.a", "fan_only", {"hvac_action": "fan"}, False),
        ("climate.a", "heat", {}, True),
        ("climate.a", "off", {}, False),
        ("climate.a", "unavailable", {"hvac_action": "heating"}, False),
        ("cover.a", "open", {}, True),
        ("cover.a", "opening", {}, True),
        ("cover.a", "closing", {}, True),
        ("cover.a", "closed", {}, False),
        ("number.a", "5", {}, True),
        ("number.a", "0", {}, False),
        ("sensor.a", "21.5", {}, True),
        ("sensor.a", "-3", {}, False),
        ("sensor.a", "dry", {}, False),
        ("sensor.a", "nan", {}, False),
        ("binary_sensor.a", "on", {}, True),
        ("binary_sensor.a", "off", {}, False),
        ("lock.a", "unlocked", {}, True),
        ("lock.a", "locked", {}, False),
        ("vacuum.a", "cleaning", {}, True),
        ("vacuum.a", "docked", {}, False),
        ("alarm_control_panel.a", "armed_away", {}, True),
        ("alarm_control_panel.a", "disarmed", {}, False),
    ],
)
def test_when_an_entity_is_on_for_the_dot(entity, state, attributes, lit):
    found = {"entity_id": entity, "state": state, "attributes": attributes}
    assert activity.lit(entity, found) is lit


def test_a_missing_entity_is_not_on():
    assert activity.lit("light.a", None) is False


NESTED = """
pages:
  rooms:
    sub: true
    keys:
      1: {tap: {entity: light.one}}
      2: {tap: {entity: scene.movie}}
      3: {tap: {entity: cover.living}}
      4: {tap: {entity: sensor.room}}
      5: {tap: {entity: media_player.room, service: volume_up}}
      6: {page: inner}
      7: {page: elsewhere}
      8: {page: home}
      9: {page: quiet}
      10: {page: picked}
  inner:
    sub: true
    keys:
      1: {tap: {entity: climate.hall}}
      2: {page: rooms}
  elsewhere:
    keys:
      1: {tap: {entity: light.elsewhere}}
  quiet:
    sub: true
    dot: false
    keys:
      1: {tap: {entity: light.quiet}}
  picked:
    sub: true
    dot: [cover.garage]
    keys:
      1: {tap: {entity: light.unpicked}}
"""


def test_automatic_follows_the_keys_and_the_sub_pages_they_open(tmp_path):
    config = load(tmp_path, NESTED)
    assert activity.watched(config, "rooms") == {
        "light.one",
        "media_player.room",
        "climate.hall",
        "cover.garage",
    }
    # round a loop of sub-pages, whichever end it is entered from
    assert activity.watched(config, "inner") == activity.watched(config, "rooms")


def test_a_page_set_to_never_or_to_a_list_counts_only_that(tmp_path):
    config = load(tmp_path, NESTED)
    assert activity.watched(config, "quiet") == set()
    assert activity.watched(config, "picked") == {"cover.garage"}


# --- the picture ---


def face(**fields) -> Image.Image:
    png = KeyRenderer().render_key(label="Media", icon="mdi:sofa", opens=True, **fields)
    return Image.open(io.BytesIO(png)).convert("RGB")


@pytest.mark.parametrize(
    ("fields", "at"),
    [
        ({}, (28, 28)),
        ({"marked": True}, (28, 28)),
        ({"order": ("label", "icon", "state")}, (28, 168)),
        ({"hide": ("icon",)}, (28, 28)),
    ],
)
def test_the_dot_sits_clear_of_the_rest(fields, at):
    without, with_it = face(**fields), face(dot=True, **fields)
    assert without.getpixel(at) == tokens.BG
    assert with_it.getpixel(at) == tokens.ON
    box = ImageChops.difference(without, with_it).getbbox()
    assert box[2] - box[0] <= 2 * tokens.DOT_RADIUS + 2
    assert box[3] - box[1] <= 2 * tokens.DOT_RADIUS + 2


# --- on the deck ---

BODY = """
keys:
  0: {tap: {entity: light.desk}}
  1: {page: media}
  2: {page: other, icon: "mdi:star"}
  3: {page: next}
pages:
  media:
    sub: true
    icon: mdi:music
    keys:
      1: {tap: {entity: light.kitchen}}
      2: {page: deeper}
  deeper:
    sub: true
    keys:
      1: {tap: {entity: switch.pump}}
  other:
    icon: mdi:sofa
    dot: [cover.living]
    keys:
      1: {tap: {entity: light.kitchen}}
"""


def dotted(d: Deck, key: int) -> bool:
    image = Image.open(io.BytesIO(d.deck.images[key])).convert("RGB")
    return image.getpixel((28, 28)) == tokens.ON


class Rooms(Deck):
    def __init__(self, tmp_path, ha, body=BODY) -> None:
        super().__init__(tmp_path, ha, body)
        for entity_id, state in (("switch.pump", "off"), ("cover.living", "closed")):
            ha.states[entity_id] = {"entity_id": entity_id, "state": state, "attributes": {}}
        ha.states["media_player.room"]["state"] = "paused"


async def test_the_dot_follows_what_is_on_inside_without_opening_the_page(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        await d.on(HOME, 0, 1, 2, 3)
        assert not dotted(d, 1) and not dotted(d, 2)
        await fake_ha.change("switch.pump", "on")  # two pages down
        await wait_until(lambda: dotted(d, 1))
        assert not dotted(d, 2) and not dotted(d, 3)
        await fake_ha.change("switch.pump", "off")
        await wait_until(lambda: not dotted(d, 1))
        await fake_ha.change("light.kitchen", "on")
        await wait_until(lambda: dotted(d, 1))
        assert not dotted(d, 2)  # that page counts only the cover
        await fake_ha.change("cover.living", "open")
        await wait_until(lambda: dotted(d, 2))


async def test_no_dot_while_home_assistant_cannot_be_reached(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        await d.on(HOME, 0, 1, 2, 3)
        await fake_ha.change("light.kitchen", "on")
        await wait_until(lambda: dotted(d, 1))
        await fake_ha.stop()
        await wait_until(lambda: not dotted(d, 1))


async def test_the_icon_of_a_page_is_on_the_keys_that_open_it(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        await d.on(HOME, 0, 1, 2, 3)
        look = d.bridge.move_look
        assert look(KeyBinding(page="media")).icon == "mdi:music"
        assert look(KeyBinding(page="other", icon="mdi:star")).icon == "mdi:star"
        assert look(KeyBinding(page="deeper")).icon == "mdi:folder-outline"
        assert look(KeyBinding(page=HOME)).icon == "mdi:view-dashboard-outline"
        assert look(KeyBinding(page="next")).icon == "mdi:chevron-right"


async def test_a_key_to_the_page_being_shown_or_a_move_has_no_dot(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        await d.on(HOME, 0, 1, 2, 3)
        await fake_ha.change("light.desk", "on")
        look = d.bridge.move_look
        await wait_until(lambda: look(KeyBinding(page=HOME)).dot)
        assert not look(KeyBinding(page="next")).dot
        assert not look(KeyBinding(page="back")).dot
