"""What a knob adjusts for each kind of entity."""

import pytest

from deckha.bridge import knobs


def state(value="on", **attributes):
    return {"state": value, "attributes": attributes}


def light(value="on", brightness=128, modes=("brightness",)):
    return state(value, brightness=brightness, supported_color_modes=list(modes))


def test_light_brightness_as_percentage():
    level = knobs.read("light", light())
    assert (level.value, level.minimum, level.maximum, level.step) == (50, 0, 100, 5)
    assert (level.text(level.value), level.fraction(50), level.active) == ("50%", 0.5, True)


def test_a_light_that_is_off_starts_from_zero():
    level = knobs.read("light", light("off", brightness=None))
    assert (level.value, level.active, level.turned(1)) == (0, False, 5)
    assert level.command(5) == ("turn_on", {"brightness_pct": 5})


def test_a_light_turned_down_to_zero_is_switched_off():
    level = knobs.read("light", light(brightness=8))
    assert level.turned(-1) == 0
    assert level.command(0) == ("turn_off", {})
    assert level.text(0) == "OFF"


def test_volume_uses_percent_for_a_zero_to_one_attribute():
    level = knobs.read("media_player", state("playing", volume_level=0.41))
    assert (level.value, level.turned(1), level.turned(-1)) == (41, 46, 36)
    assert level.command(46) == ("volume_set", {"volume_level": 0.46})
    assert knobs.read("media_player", state(volume_level=0.98)).turned(1) == 100


def test_climate_follows_the_entity_limits_and_step():
    attributes = {"temperature": 29.5, "min_temp": 7.0, "max_temp": 30.0, "target_temp_step": 0.5}
    level = knobs.read("climate", state("off", **attributes))
    assert (level.value, level.turned(1), level.turned(1, times=3)) == (29.5, 30.0, 30.0)
    assert level.command(30.0) == ("set_temperature", {"temperature": 30.0})
    assert (level.text(29.5), level.text(30.0), level.active) == ("29.5°", "30°", False)


def test_cover_position():
    level = knobs.read("cover", state("open", current_position=100))
    assert level.turned(-1) == 90
    assert level.command(90) == ("set_cover_position", {"position": 90})


def test_configured_step_wins():
    assert knobs.read("light", light(), step=20).turned(1) == 70


@pytest.mark.parametrize(
    ("domain", "entity_state"),
    [
        ("light", light(brightness=None, modes=("onoff",))),
        ("media_player", state("off")),
        ("climate", state("heat_cool", temperature=None)),
        ("cover", state("open")),
        ("switch", state()),
    ],
)
def test_entities_without_an_adjustable_level(domain, entity_state):
    assert knobs.read(domain, entity_state) is None


@pytest.mark.parametrize(
    ("domain", "target", "entity_state", "reached"),
    [
        ("light", 50, light(brightness=128), True),
        ("light", 55, light(brightness=128), False),
        ("light", 0, light("off", brightness=None), True),
        ("media_player", 46, state(volume_level=0.4601), True),
        ("climate", 21.5, state("off", temperature=21.5), True),
        ("cover", 40, state("closing", current_position=90), True),
    ],
)
def test_reached(domain, target, entity_state, reached):
    assert knobs.reached(domain, entity_state, target) is reached
