"""Fans, numbers and colour temperature: what a knob adjusts and what the deck shows."""

import pytest

from deckha.bridge import actions, knobs


def entity(state: str, **attributes) -> dict:
    return {"state": state, "attributes": attributes}


def fan(state="on", **attributes) -> dict:
    return entity(state, **({"supported_features": 1, "percentage": 33} | attributes))


def number(value="45", **attributes) -> dict:
    return entity(value, **({"min": 0, "max": 100, "step": 5} | attributes))


def white(state="on", **attributes) -> dict:
    usual = {
        "supported_color_modes": ["color_temp", "hs"],
        "color_temp_kelvin": 2700,
        "min_color_temp_kelvin": 2200,
        "max_color_temp_kelvin": 6500,
    }
    return entity(state, **(usual | attributes))


def test_a_fan_goes_through_the_speeds_it_has():
    level = knobs.read("fan", fan(percentage_step=100 / 3))
    assert level.turned(1) == 67 and level.turned(1, times=2) == 100
    assert level.turned(-1) == 0
    assert level.command(67) == ("set_percentage", {"percentage": 67})
    assert level.command(0) == ("turn_off", {})
    assert level.text(67) == "67%" and level.text(0) == "OFF"


def test_a_fan_that_is_off_starts_from_nothing():
    level = knobs.read("fan", fan("off", percentage=None, percentage_step=25))
    assert level.value == 0 and not level.active and level.turned(1) == 25


def test_a_fan_without_speeds_has_no_level():
    assert knobs.read("fan", entity("on", supported_features=0)) is None


@pytest.mark.parametrize("domain", ["number", "input_number"])
def test_a_number_moves_by_its_own_step_within_its_limits(domain):
    level = knobs.read(domain, number(unit_of_measurement="min"))
    assert level.value == 45 and level.turned(1) == 50 and level.turned(-1, times=20) == 0
    assert level.command(50) == ("set_value", {"value": 50})
    assert level.text(50) == "50 min" and level.fraction(50) == 0.5


def test_small_steps_and_large_numbers_are_written_plainly():
    level = knobs.read("number", number("0.2", min=0, max=1, step=0.1))
    assert level.turned(1) == 0.3 and level.text(0.3) == "0.3"
    large = knobs.read("number", number("1500000", max=2000000, step=1000, unit_of_measurement="W"))
    assert large.text(large.turned(1)) == "1501000 W"
    assert knobs.read("number", number("21", unit_of_measurement="°C")).text(21) == "21°C"


def test_a_written_step_wins_and_a_number_without_a_value_has_no_level():
    assert knobs.read("number", number(), step=1).turned(1) == 46
    assert knobs.read("number", number("unknown")) is None
    assert knobs.read("number", entity("4")) is None  # no limits: nothing to stay within


def test_colour_temperature_moves_in_kelvin_within_the_lamp_limits():
    level = knobs.read("light", white(), adjust="color_temp")
    assert level.value == 2700 and level.turned(1) == 2800
    assert level.turned(-1, times=20) == 2200
    assert level.command(2800) == ("turn_on", {"color_temp_kelvin": 2800})
    assert level.text(2800) == "2800 K" and level.active


@pytest.mark.parametrize(
    "state",
    [
        white("off"),
        white(color_temp_kelvin=None),  # showing a colour
        entity("on", supported_color_modes=["brightness"], brightness=100),
    ],
)
def test_colour_temperature_is_never_made_up(state):
    assert knobs.read("light", state, adjust="color_temp") is None


def test_what_the_lamp_can_do_later_is_known():
    assert knobs.may_have("light", white("off"), adjust="color_temp")
    plain = entity("on", supported_color_modes=["brightness"])
    assert not knobs.may_have("light", plain, adjust="color_temp")


def test_confirmation():
    assert knobs.reached("fan", fan(percentage=66), 67)
    assert knobs.reached("fan", fan("off", percentage=0), 0)
    assert knobs.reached("number", number("50.0"), 50)
    assert not knobs.reached("number", number("45"), 50)
    assert knobs.reached("light", white(color_temp_kelvin=2801), 2800, adjust="color_temp")
    assert not knobs.reached("light", white(), 2800, adjust="color_temp")


def test_a_number_only_shows_unless_a_service_is_written():
    assert actions.only_shows("number", {"entity": "number.x"})
    assert actions.only_shows("input_number", {"entity": "input_number.x"})
    assert not actions.only_shows("number", {"entity": "number.x", "service": "set_value"})
    assert not actions.only_shows("fan", {"entity": "fan.x"})
