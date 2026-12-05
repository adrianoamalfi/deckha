"""Knobs given to a key: what the file says, and what a lamp or a fan has to adjust."""

import io

import pytest
from PIL import Image

from conftest import TOKEN
from deckha.bridge import params
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import KnobColumn
from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer

CONNECTION = f'home_assistant: {{url: "http://ha.local:8123", token: "{TOKEN}"}}\n'


def load(tmp_path, body: str) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(CONNECTION + body)
    return BridgeConfig.load(path)


def key(tmp_path, written: str):
    return load(tmp_path, f"keys:\n  0: {written}\n").keys[0]


# --- the file ---


def test_a_key_can_give_the_knobs_parameters_of_its_lamp(tmp_path):
    binding = key(tmp_path, "{tap: {entity: light.desk}, knobs: {0: brightness, 2: effect}}")
    assert binding.knobs == {0: "brightness", 2: "effect"}
    assert binding.activate == "first"


@pytest.mark.parametrize("activate", ["first", "every", "turning_on", "only"])
def test_what_a_touch_does_can_be_chosen(tmp_path, activate):
    written = f"{{tap: {{entity: fan.room}}, knobs: {{1: speed}}, activate: {activate}}}"
    assert key(tmp_path, written).activate == activate


def test_a_key_without_knobs_is_as_before(tmp_path):
    binding = key(tmp_path, "{tap: {entity: light.desk}}")
    assert binding.knobs == {} and binding.activate is None


def test_how_long_the_knobs_stay_is_ten_seconds_unless_written(tmp_path):
    assert load(tmp_path, "keys: {}\n").knob_seconds == 10
    assert load(tmp_path, "knob_seconds: 30\n").knob_seconds == 30


@pytest.mark.parametrize(
    ("written", "complaint"),
    [
        (
            "{tap: {entity: switch.a}, knobs: {0: brightness}}",
            "light, fan, climate or media player",
        ),
        ("{label: x, knobs: {0: brightness}}", "light, fan, climate or media player"),
        ("{page: next, knobs: {0: brightness}}", "light, fan, climate or media player"),
        ("{tap: {entity: light.a}, knobs: {3: brightness}}", "knobs.3: use 0, 1 or 2"),
        ("{tap: {entity: light.a}, knobs: {0: speed}}", "brightness, color_temp, color, effect"),
        ("{tap: {entity: fan.a}, knobs: {0: color}}", "speed, preset"),
        ("{tap: {entity: light.a}, knobs: {0: color, 1: color}}", "once"),
        ("{tap: {entity: light.a}, knobs: {}}", "at least one knob"),
        ("{tap: {entity: light.a}, knobs: [color]}", "knobs"),
        ("{tap: {entity: light.a}, knobs: {0: color}, activate: twice}", "activate"),
        ("{tap: {entity: light.a}, activate: every}", "only for a key with knobs"),
    ],
)
def test_wrong_knobs_are_explained(tmp_path, written, complaint):
    with pytest.raises(ValueError, match=complaint):
        key(tmp_path, written)


@pytest.mark.parametrize("written", ["0", "2", "700", "'10'", "true", ".inf"])
def test_a_wrong_time_for_the_knobs_is_refused(tmp_path, written):
    with pytest.raises(ValueError, match="knob_seconds"):
        load(tmp_path, f"knob_seconds: {written}\n")


# --- what an entity has ---


def lamp(state="on", **attributes) -> dict:
    return {"entity_id": "light.a", "state": state, "attributes": attributes}


COLOUR = {
    "supported_color_modes": ["color_temp", "hs"],
    "color_mode": "hs",
    "brightness": 128,
    "hs_color": [213.0, 80.0],
    "color_temp_kelvin": None,
    "min_color_temp_kelvin": 2200,
    "max_color_temp_kelvin": 6500,
    "effect_list": ["Off", "Rainbow", "Pulse"],
    "effect": "Rainbow",
}
WHITE = COLOUR | {"color_mode": "color_temp", "color_temp_kelvin": 3000, "hs_color": [28.0, 66.0]}
DARK = COLOUR | {
    "color_mode": None,
    "brightness": None,
    "hs_color": None,
    "color_temp_kelvin": None,
    "effect": None,
}


@pytest.mark.parametrize(
    ("domain", "attributes", "offered"),
    [
        ("light", {"supported_color_modes": ["onoff"]}, ()),
        ("light", {"supported_color_modes": ["brightness"]}, ("brightness",)),
        ("light", {"supported_color_modes": ["color_temp"]}, ("brightness", "color_temp")),
        ("light", {"supported_color_modes": ["hs", "white"]}, ("brightness", "color")),
        ("light", COLOUR, ("brightness", "color_temp", "color", "effect")),
        ("fan", {"supported_features": 1}, ("speed",)),
        ("fan", {"supported_features": 9, "preset_modes": ["Auto"]}, ("speed", "preset")),
        ("fan", {"supported_features": 0}, ()),
        ("light", {}, ("brightness", "color_temp", "color", "effect")),  # nothing known yet
        ("fan", {}, ("speed", "preset")),
        ("switch", {}, ()),
    ],
)
def test_only_what_an_entity_declares_is_offered(domain, attributes, offered):
    found = {"entity_id": f"{domain}.a", "state": "on", "attributes": attributes}
    assert params.offered(domain, found) == offered


def test_brightness_turns_as_it_does_on_a_knob_of_a_page():
    setting = params.read("brightness", lamp(**COLOUR))
    assert (setting.value, setting.text(setting.value)) == (50, "50%")
    assert setting.command(setting.turned(1, None)) == ("turn_on", {"brightness_pct": 55})
    assert setting.fraction(50) == 0.5


def test_brightness_of_a_lamp_that_is_off_starts_from_nothing():
    setting = params.read("brightness", lamp("off", **DARK))
    assert setting.command(setting.turned(1, None)) == ("turn_on", {"brightness_pct": 5})


@pytest.mark.parametrize("param", ["color_temp", "color", "effect"])
def test_a_lamp_that_is_off_cannot_be_asked_the_rest(param):
    assert params.read(param, lamp("off", **DARK)) is None


@pytest.mark.parametrize("param", ["color_temp", "color", "effect", "brightness"])
def test_nothing_is_read_of_an_entity_unavailable_or_without_it(param):
    assert params.read(param, lamp("unavailable", **COLOUR)) is None
    assert params.read(param, lamp(supported_color_modes=["onoff"])) is None


def test_colour_temperature_in_white_steps_from_where_it_is():
    setting = params.read("color_temp", lamp(**WHITE))
    assert setting.value == 3000
    assert setting.command(setting.turned(1, None)) == ("turn_on", {"color_temp_kelvin": 3100})


@pytest.mark.parametrize("direction", [1, -1])
def test_the_first_notch_of_temperature_takes_a_coloured_lamp_to_4000_kelvin(direction):
    setting = params.read("color_temp", lamp(**COLOUR))
    assert setting.value is None
    first = setting.turned(direction, None)
    assert first == 4000
    assert setting.turned(1, first) == 4100


def test_4000_kelvin_stays_within_what_the_lamp_can_do():
    setting = params.read("color_temp", lamp(**COLOUR | {"max_color_temp_kelvin": 3500}))
    assert setting.turned(1, None) == 3500


def test_colour_goes_round_in_steps_of_ten_degrees_keeping_the_saturation():
    setting = params.read("color", lamp(**COLOUR))
    assert setting.value == 213
    assert setting.command(setting.turned(1, None)) == ("turn_on", {"hs_color": [223, 80]})
    assert setting.turned(1, 355) == 5 and setting.turned(-1, 5) == 355
    assert setting.hue(213) == 213 and setting.fraction(180) == 0.5


@pytest.mark.parametrize(("last", "first"), [(None, 0), (210, 210)])
def test_the_first_notch_of_colour_takes_a_white_lamp_to_the_last_hue_or_red(last, first):
    setting = params.read("color", lamp(**WHITE), last_hue=last)
    assert setting.value is None
    assert setting.command(setting.turned(1, None)) == ("turn_on", {"hs_color": [first, 100]})


def test_a_colour_hardly_saturated_is_turned_in_full():
    setting = params.read("color", lamp(**COLOUR | {"hs_color": [100.0, 3.0]}))
    assert setting.command(110) == ("turn_on", {"hs_color": [110, 100]})


def test_colour_is_confirmed_by_a_near_hue_or_by_any_change_while_in_colour():
    setting = params.read("color", lamp(**COLOUR))
    assert setting.reached(lamp(**COLOUR | {"hs_color": [358.0, 80.0]}), 3, moved=False)
    assert not setting.reached(lamp(**COLOUR), 300, moved=False)
    assert setting.reached(lamp(**COLOUR | {"hs_color": [270.0, 80.0]}), 300, moved=True)
    assert not setting.reached(lamp(**WHITE), 30, moved=True)


def test_effects_are_stepped_through_without_going_round():
    setting = params.read("effect", lamp(**COLOUR))
    assert setting.text(setting.value) == "Rainbow"
    assert setting.command(setting.turned(1, None)) == ("turn_on", {"effect": "Pulse"})
    assert setting.turned(1, 2) == 2 and setting.turned(-1, 0) == 0
    assert setting.reached(lamp(**COLOUR | {"effect": "Pulse"}), 2, moved=False)
    assert not setting.reached(lamp(**COLOUR), 2, moved=True)


@pytest.mark.parametrize("direction", [1, -1])
def test_with_no_effect_the_first_notch_takes_the_first_one(direction):
    setting = params.read("effect", lamp(**COLOUR | {"effect": None}))
    assert setting.value is None
    assert setting.turned(direction, None) == 0


def fan(state="on", **attributes) -> dict:
    declared = {"supported_features": 9, "preset_modes": ["Auto", "Sleep"], "preset_mode": "Auto"}
    speed = {"percentage": 50, "percentage_step": 25}
    return {"entity_id": "fan.a", "state": state, "attributes": declared | speed | attributes}


def test_fan_speed_and_preset():
    speed = params.read("speed", fan())
    assert speed.command(speed.turned(1, None)) == ("set_percentage", {"percentage": 75})
    preset = params.read("preset", fan())
    assert preset.command(preset.turned(1, None)) == ("set_preset_mode", {"preset_mode": "Sleep"})
    assert params.read("preset", fan("off")) is None


def test_a_change_that_leaves_the_hue_alone_confirms_no_colour():
    setting = params.read("color", lamp(**COLOUR))
    assert not setting.reached(lamp(**COLOUR | {"brightness": 200}), 300, moved=True)


def test_a_colour_that_failed_says_so_in_words():
    def drawn(status: str) -> tuple:
        columns = (KnobColumn("Colour", hue=200, turning=True, status=status),)
        png = KeyRenderer().render_knobs("Desk", "light", columns * 3, active=True)
        return Image.open(io.BytesIO(png)).convert("RGB").getpixel((60, 99))

    assert drawn("") != drawn("error")
    assert drawn("error") == tokens.KNOBS_TURNING  # no swatch: the word is there instead
