"""Values in the wide window as numbers, arcs, bars or one large reading."""

import io

import pytest
from PIL import Image

from deckha.bridge.config import BridgeConfig
from deckha.bridge.window import Reading, reading
from deckha.renderer.render import KeyRenderer

BASE = "home_assistant:\n  url: http://ha.local:8123\n  token: t\n"
STYLES = ("numbers", "arcs", "bars", "big")


def load(tmp_path, text):
    path = tmp_path / "keys.yaml"
    path.write_text(BASE + text, encoding="utf-8")
    return BridgeConfig.load(path)


def test_numbers_unless_said_otherwise(tmp_path):
    config = load(tmp_path, "values:\n  - {entity: sensor.a}\n")
    assert config.style_on("home") == "numbers"


def test_a_page_without_a_style_uses_that_of_the_first(tmp_path):
    config = load(
        tmp_path,
        "values_style: arcs\nvalues:\n  - {entity: sensor.a}\n"
        "pages:\n  one: {title: One}\n  two: {values_style: bars}\n",
    )
    assert [config.style_on(page) for page in ("home", "one", "two")] == ["arcs", "arcs", "bars"]


def test_a_style_alone_turns_the_window_on(tmp_path):
    assert load(tmp_path, "pages:\n  two: {values_style: bars}\n").window_settings()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("values_style: pie\n", "values_style: expected"),
        ("pages:\n  two: {values_style: 3}\n", "pages.two.values_style: expected"),
        ("values:\n  - {entity: sensor.a, min: low}\n", "min: expected a number"),
        ("values:\n  - {entity: sensor.a, max: true}\n", "max: expected a number"),
        ("values:\n  - {entity: sensor.a, min: .nan}\n", "min: expected a number"),
        ("values:\n  - {entity: sensor.a, min: 5, max: 5}\n", "max must be greater than min"),
    ],
)
def test_wrong_styles_and_limits_are_refused(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        load(tmp_path, text)


def test_limits_are_read(tmp_path):
    (value,) = load(tmp_path, "values:\n  - {entity: sensor.a, min: -5, max: 3.5}\n").values
    assert (value.low, value.high) == (-5, 3.5)


def level(entity, state, low=None, high=None, **attributes):
    found = reading(
        entity, {"state": state, "attributes": attributes}, True, False, low=low, high=high
    )
    return found.fraction


@pytest.mark.parametrize(
    ("entity", "state", "attributes", "expected"),
    [
        ("sensor.a", "48", {"unit_of_measurement": "%"}, 0.48),
        ("sensor.a", "10", {"unit_of_measurement": "°C"}, 0.25),
        ("sensor.a", "68", {"unit_of_measurement": "°F"}, 0.5),
        ("climate.a", "heat", {"current_temperature": 30}, 0.75),
        ("climate.a", "heat", {"current_temperature": 68, "max_temp": 95}, 0.5),
        ("weather.a", "sunny", {"temperature": 20}, 0.5),
        ("light.a", "on", {"brightness": 51}, 0.2),
        ("light.a", "off", {}, 0.0),
        ("sensor.a", "150", {"unit_of_measurement": "%"}, 1.0),
        ("sensor.a", "-10", {"unit_of_measurement": "°C"}, 0.0),
        # nothing says where these end: no level is made up
        ("sensor.a", "1200", {"unit_of_measurement": "W"}, None),
        ("sensor.a", "7", {}, None),
        ("binary_sensor.a", "on", {}, None),
        ("sensor.a", "unavailable", {"unit_of_measurement": "%"}, None),
    ],
)
def test_where_a_value_stands(entity, state, attributes, expected):
    assert level(entity, state, **attributes) == pytest.approx(expected)


def test_limits_given_for_a_value_win(tmp_path):
    assert level("sensor.a", "1500", 0, 3000, unit_of_measurement="W") == 0.5
    assert level("sensor.a", "20", 18, 22, unit_of_measurement="°C") == 0.5
    assert level("sensor.a", "50", 40, None, unit_of_measurement="%") == pytest.approx(1 / 6)
    # one limit where nothing gives the other
    assert level("sensor.a", "50", None, 100) is None


def test_a_limit_that_leaves_no_room_gives_no_level():
    assert level("sensor.a", "50", 100, None, unit_of_measurement="%") is None


@pytest.fixture(scope="module")
def renderer():
    return KeyRenderer()


def drawn(renderer, rows, style):
    return Image.open(io.BytesIO(renderer.render_values(tuple(rows), style))).convert("RGB")


ROWS = [
    Reading("Room", "21.4°", "mdi:thermometer", fraction=0.5),
    Reading("Humidity", "48%", "mdi:water-percent", fraction=0.48),
    Reading("Power", "1.2 kW", "mdi:flash"),
]


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("count", [1, 2, 3])
def test_every_style_draws_any_number_of_values(renderer, style, count):
    assert drawn(renderer, ROWS[:count], style).size == (458, 196)


@pytest.mark.parametrize("style", ["arcs", "bars", "big"])
def test_the_level_shows(renderer, style):
    more = [ROWS[0]._replace(fraction=0.9), *ROWS[1:]]
    assert drawn(renderer, ROWS, style).tobytes() != drawn(renderer, more, style).tobytes()


@pytest.mark.parametrize("style", ["arcs", "bars", "big"])
def test_no_level_is_not_an_empty_level(renderer, style):
    empty = [ROWS[2]._replace(fraction=0.0)]
    assert drawn(renderer, [ROWS[2]], style).tobytes() != drawn(renderer, empty, style).tobytes()


@pytest.mark.parametrize("style", STYLES)
def test_a_value_that_cannot_be_read_has_no_level(renderer, style):
    gone = Reading("Room", "NOT FOUND", "mdi:thermometer", "missing", 0.5)
    assert (
        drawn(renderer, [gone], style).tobytes()
        == drawn(renderer, [gone._replace(fraction=None)], style).tobytes()
    )


def test_the_large_style_shows_only_the_first_value(renderer):
    assert drawn(renderer, ROWS, "big").tobytes() == drawn(renderer, ROWS[:1], "big").tobytes()
