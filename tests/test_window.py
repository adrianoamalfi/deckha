"""What the wide window can show, apart from the deck."""

from datetime import UTC, datetime

from deckha.bridge.window import (
    CLOCK,
    PLAYING,
    VALUES,
    VIEWS,
    WEATHER,
    Rotation,
    has_weather,
    now_playing,
    now_weather,
    reading,
)
from deckha.renderer import icons

NOW = datetime(2026, 12, 3, 12, 0, 30, tzinfo=UTC)


def all_but(*missing):
    return lambda view: view not in missing


def test_pressing_goes_round_the_views_that_have_something():
    rotation = Rotation()
    seen = [rotation.current(VIEWS, all_but(PLAYING, WEATHER))]
    for _ in range(3):
        rotation.press(VIEWS, all_but(PLAYING, WEATHER))
        seen.append(rotation.current(VIEWS, all_but(PLAYING, WEATHER)))
    assert seen == [CLOCK, VALUES, CLOCK, VALUES]


def test_a_page_shows_the_view_it_prefers_and_leaving_goes_back():
    rotation = Rotation()
    rotation.enter(VALUES)
    assert rotation.current(VIEWS, all_but()) == VALUES
    rotation.enter(None)
    assert rotation.current(VIEWS, all_but()) == CLOCK


def test_music_takes_the_window_until_it_stops():
    rotation = Rotation()
    rotation.press(VIEWS, all_but(PLAYING, WEATHER))  # values
    rotation.follow(True)
    assert rotation.current(VIEWS, all_but()) == PLAYING
    rotation.follow(False)
    assert rotation.current(VIEWS, all_but(PLAYING)) == VALUES


def test_pressing_during_music_moves_on_and_it_does_not_come_back_by_itself():
    rotation = Rotation()
    rotation.follow(True)
    rotation.press(VIEWS, all_but())
    assert rotation.current(VIEWS, all_but()) == VALUES
    rotation.follow(True)  # the same music, still playing
    assert rotation.current(VIEWS, all_but()) == VALUES


def test_music_starting_covers_a_preferred_view_and_a_later_arrival_does_not():
    rotation = Rotation()
    rotation.enter(VALUES)
    rotation.follow(True)
    assert rotation.current(VIEWS, all_but()) == PLAYING
    rotation.enter(VALUES)
    assert rotation.current(VIEWS, all_but()) == VALUES
    rotation.enter(None)
    assert rotation.current(VIEWS, all_but()) == PLAYING


def test_music_does_not_take_the_window_if_that_view_is_not_wanted():
    rotation = Rotation()
    rotation.follow(True)
    assert rotation.current((CLOCK, VALUES), all_but()) == CLOCK


def test_a_preferred_view_with_nothing_to_show_is_skipped():
    rotation = Rotation()
    rotation.enter(PLAYING)
    assert rotation.current(VIEWS, all_but(PLAYING)) == CLOCK


def player(state="playing", **attributes):
    return {"entity_id": "media_player.room", "state": state, "attributes": attributes}


def test_the_elapsed_time_moves_on_from_the_last_report():
    shown = now_playing(
        player(
            media_title="Song",
            media_artist="Band",
            media_duration=200,
            media_position=10,
            media_position_updated_at="2026-12-03T12:00:00+00:00",
        ),
        NOW,
    )
    assert (shown.title, shown.artist, shown.elapsed, shown.duration) == ("Song", "Band", 40, 200)


def test_a_paused_track_stays_where_it_is_and_never_passes_the_end():
    attributes = dict(media_duration=20, media_position=10)
    attributes["media_position_updated_at"] = "2026-12-03T12:00:00+00:00"
    assert now_playing(player("paused", **attributes), NOW).elapsed == 10
    assert now_playing(player(**attributes), NOW).elapsed == 20


def test_a_stream_without_length_has_no_progress():
    shown = now_playing(player(friendly_name="Radio", media_position="soon"), NOW)
    assert (shown.title, shown.elapsed, shown.duration) == ("Radio", None, None)


def sensor(state, **attributes):
    return {"state": state, "attributes": attributes}


def test_values_are_written_short_with_their_unit():
    cases = (
        ("sensor.t", sensor("21.44", unit_of_measurement="°C"), "21.4°"),
        ("sensor.h", sensor("48.0", unit_of_measurement="%"), "48%"),
        ("sensor.p", sensor("1250", unit_of_measurement="W"), "1250 W"),
        ("weather.home", sensor("rainy", temperature=9), "9°"),
        ("climate.room", sensor("heat", current_temperature=19.5), "19.5°"),
        ("binary_sensor.front", sensor("on", device_class="door"), "OPEN"),
        ("light.desk", sensor("on", brightness=128), "50%"),
        ("switch.fan", sensor("off"), "OFF"),
        ("sensor.mode", sensor("not_home"), "Not home"),
    )
    for entity, state, expected in cases:
        assert reading(entity, state, True, False).value == expected, entity


def test_a_value_that_cannot_be_read_says_why():
    assert reading("sensor.t", None, False, False).status == "offline"
    assert reading("sensor.t", None, True, False).status == "missing"
    assert reading("sensor.t", None, True, True).status == "starting"
    assert reading("sensor.t", sensor("unavailable"), True, False).value == "N/A"


def test_every_value_gets_an_icon_of_the_bundled_set():
    states = (
        ("sensor.x", sensor("1")),
        ("sensor.t", sensor("1", device_class="temperature")),
        ("weather.home", sensor("partlycloudy")),
        ("binary_sensor.x", sensor("on")),
        ("light.desk", sensor("on")),
    )
    for entity, state in states:
        assert icons.known(reading(entity, state, True, False).icon), entity


def test_a_view_switched_off_is_not_kept_on_the_window():
    rotation = Rotation()
    rotation.press(VIEWS, all_but(PLAYING))  # values
    assert rotation.current((CLOCK, PLAYING), all_but(PLAYING)) == CLOCK


def test_the_weather_is_read_from_the_entity():
    shown = now_weather(
        {
            "state": "partlycloudy",
            "attributes": {
                "temperature": 21.4,
                "humidity": 62,
                "wind_speed": 12.0,
                "wind_speed_unit": "km/h",
            },
        }
    )
    assert shown.temperature == "21.4°"
    assert shown.condition == "Partly cloudy"
    assert shown.icon == "mdi:weather-partly-cloudy"
    assert shown.details == "62% · 12 km/h"


def test_the_weather_without_numbers_still_names_the_condition():
    shown = now_weather({"state": "exceptional", "attributes": {}})
    assert (shown.temperature, shown.condition, shown.details) == ("", "Exceptional", "")
    assert icons.known(shown.icon)


def test_every_weather_icon_exists():
    for condition in ("clear-night", "cloudy", "fog", "hail", "lightning", "lightning-rainy",
                      "partlycloudy", "pouring", "rainy", "snowy", "snowy-rainy", "sunny",
                      "windy", "windy-variant"):  # fmt: skip
        assert icons.known(now_weather({"state": condition, "attributes": {}}).icon), condition


def test_no_weather_when_the_entity_says_nothing():
    assert not has_weather(None)
    assert not has_weather({"state": "unavailable", "attributes": {}})
    assert not has_weather({"state": "unknown", "attributes": {}})
    assert has_weather({"state": "sunny", "attributes": {}})


def test_pressing_goes_to_the_weather_when_there_is_some():
    rotation = Rotation()
    seen = [rotation.current(VIEWS, all_but(PLAYING))]
    for _ in range(3):
        rotation.press(VIEWS, all_but(PLAYING))
        seen.append(rotation.current(VIEWS, all_but(PLAYING)))
    assert seen == [CLOCK, VALUES, WEATHER, CLOCK]
