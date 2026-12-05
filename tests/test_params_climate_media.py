"""What a thermostat or a player has for the knobs."""

import io

import pytest
from PIL import Image

from deckha.bridge import params
from deckha.bridge.core import KnobColumn
from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer
from test_params import key

HEATER = {
    "supported_features": 401,  # target, preset, off, on
    "hvac_modes": ["heat", "off"],
    "preset_modes": ["none", "away"],
    "preset_mode": "none",
    "temperature": 21.0,
    "current_temperature": 19.5,
    "target_temp_step": 0.5,
    "min_temp": 7,
    "max_temp": 30,
}
TV = {
    "supported_features": 4 | 1 | 8 | 2048 | 16384,
    "volume_level": 0.4,
    "source": "HDMI 1",
    "source_list": ["HDMI 1", "HDMI 2", "TV"],
}
MUSIC = {
    "supported_features": 4 | 16 | 32 | 2048,
    "volume_level": 0.4,
    "source": "Kitchen",
    "source_list": ["Kitchen", "Desk"],
    "media_title": "Blue in Green",
}


def state(entity_id: str, value: str, attributes: dict) -> dict:
    return {"entity_id": entity_id, "state": value, "attributes": dict(attributes)}


def heater(value: str = "off", **extra) -> dict:
    return state("climate.room", value, HEATER | extra)


# --- the file ---


@pytest.mark.parametrize(
    "written",
    [
        "{tap: {entity: climate.a}, knobs: {0: temperature, 1: mode, 2: preset}}",
        "{tap: {entity: climate.a}, knobs: {0: fan_mode}, hold: true}",
        "{tap: {entity: media_player.a}, knobs: {0: volume, 1: track, 2: source}}",
        "{tap: {entity: media_player.a, service: media_next_track}, knobs: {0: volume}}",
    ],
)
def test_a_thermostat_or_a_player_can_give_the_knobs_its_parameters(tmp_path, written):
    assert key(tmp_path, written).knobs


@pytest.mark.parametrize(
    ("written", "complaint"),
    [
        ("{tap: {entity: climate.a}, knobs: {0: volume}}", "temperature, mode, fan_mode, preset"),
        ("{tap: {entity: media_player.a}, knobs: {0: mode}}", "volume, track, source"),
    ],
)
def test_a_parameter_of_another_kind_is_refused(tmp_path, written, complaint):
    with pytest.raises(ValueError, match=complaint):
        key(tmp_path, written)


# --- what is offered ---


def test_a_thermostat_offers_what_it_declares():
    assert params.offered("climate", heater()) == ("temperature", "mode", "preset")
    fanned = heater(supported_features=409, fan_modes=["low", "high"], fan_mode="low")
    assert params.offered("climate", fanned) == ("temperature", "mode", "fan_mode", "preset")


@pytest.mark.parametrize(
    ("value", "attributes", "found"),
    [
        ("on", TV, ("volume", "source")),
        ("playing", MUSIC, ("volume", "track", "source")),
        ("idle", {"supported_features": 2048}, ("volume", "track", "source")),
        ("off", {"supported_features": 4}, ("volume", "track", "source")),
    ],
)
def test_a_player_at_rest_may_declare_almost_nothing_so_all_is_offered(value, attributes, found):
    assert params.offered("media_player", state("media_player.a", value, attributes)) == found


# --- what is read and sent ---


def test_the_temperature_of_a_thermostat_that_is_off_can_still_be_set():
    setting = params.read("temperature", heater())
    assert setting.text(setting.value) == "21°"
    assert setting.turned(1, None) == 21.5
    assert setting.command(21.5) == ("set_temperature", {"temperature": 21.5})
    assert setting.reached(heater(temperature=21.5), 21.5, True)


@pytest.mark.parametrize(
    ("param", "asked", "command"),
    [
        ("mode", 0, ("set_hvac_mode", {"hvac_mode": "heat"})),
        ("preset", 1, ("set_preset_mode", {"preset_mode": "away"})),
        ("fan_mode", 1, ("set_fan_mode", {"fan_mode": "high"})),
    ],
)
def test_the_lists_of_a_thermostat(param, asked, command):
    found = heater(supported_features=409, fan_modes=["low", "high"], fan_mode="low")
    assert params.read(param, found).command(asked) == command


def test_the_mode_of_a_thermostat_is_its_state():
    setting = params.read("mode", heater())
    assert (setting.names, setting.value) == (("heat", "off"), 1)
    assert setting.reached(heater("heat"), 0, True)
    assert not setting.reached(heater(), 0, True)
    other = params.read("mode", heater(hvac_modes=["off", "heat_cool"]))
    assert other.text(1) == "heat cool"


@pytest.mark.parametrize(
    ("value", "name", "starts"),
    [("off", "heat", True), ("off", "off", False), ("heat", "cool", False), ("heat", "off", False)],
)
def test_which_mode_switches_a_thermostat_on(value, name, starts):
    assert params.switches_on(heater(value), name) is starts


def test_the_volume_and_the_source_of_a_player():
    found = state("media_player.a", "playing", MUSIC)
    volume = params.read("volume", found)
    assert (volume.text(volume.value), volume.turned(1, None)) == ("40%", 45)
    assert volume.command(45) == ("volume_set", {"volume_level": 0.45})
    source = params.read("source", found)
    assert source.command(1) == ("select_source", {"source": "Desk"})
    assert source.reached(state("media_player.a", "playing", MUSIC | {"source": "Desk"}), 1, True)


@pytest.mark.parametrize("param", ["volume", "source", "track"])
def test_a_player_that_is_off_has_nothing_to_change(param):
    found = state("media_player.a", "off", MUSIC)
    assert params.read(param, found) is None if param != "track" else params.skip(found, 1) is None


@pytest.mark.parametrize(
    ("direction", "service"), [(1, "media_next_track"), (-1, "media_previous_track")]
)
def test_a_notch_of_the_track_knob_skips_one_way_or_the_other(direction, service):
    assert params.skip(state("media_player.a", "playing", MUSIC), direction) == service
    assert params.skip(state("media_player.a", "on", TV), direction) is None
    assert params.skip(None, direction) is None


# --- the window ---


def test_a_value_waiting_to_be_confirmed_says_how():
    columns = (KnobColumn("Mode", "heat", status="pending", ask="PRESS"),) + (
        KnobColumn("—", mine=False),
    ) * 2

    def lit(shown) -> bool:
        data = KeyRenderer().render_knobs("Room", "climate", shown)
        picture = Image.open(io.BytesIO(data)).convert("RGB")
        inside = picture.crop((30, 150, 130, 180))
        return any(
            abs(sum(colour) - sum(tokens.PENDING)) < 6 and colour[2] > 230
            for _, colour in inside.getcolors(maxcolors=4096)
        )

    assert lit(columns)
    assert not lit((columns[0]._replace(ask=""),) + columns[1:])
