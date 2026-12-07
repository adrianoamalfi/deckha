"""The wide window in the config file."""

import pytest

from deckha.bridge.config import HOME, BridgeConfig, Window, WindowValue


def load(tmp_path, body: str) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(f'home_assistant: {{url: "http://ha.local:8123", token: "t"}}\n{body}')
    return BridgeConfig.load(path)


def test_a_file_that_says_nothing_leaves_the_window_a_clock(tmp_path):
    config = load(tmp_path, "pages:\n  media: {}\n")
    assert config.window_settings() is None


def test_the_views_the_player_and_the_values_of_each_page(tmp_path):
    config = load(
        tmp_path,
        """
window:
  views: [clock, values]
  player: media_player.room
values:
  - {entity: sensor.indoor, label: Indoor, icon: "mdi:thermometer"}
pages:
  home: {window: values}
  media:
    window: playing
  garden:
    values:
      - entity: sensor.outdoor
  empty:
    values: []
""",
    )
    assert config.window_settings() == Window(("clock", "values"), "media_player.room")
    assert config.window_on(HOME) == "values"
    assert config.window_on("media") == "playing"
    assert config.values_on("media") == [WindowValue("sensor.indoor", "Indoor", "mdi:thermometer")]
    assert [value.entity for value in config.values_on("garden")] == ["sensor.outdoor"]
    assert config.values_on("empty") == []


@pytest.mark.parametrize(
    "body",
    [
        "window: {}\n",
        "values:\n  - entity: sensor.indoor\n",
        "pages:\n  media: {window: playing}\n",
        "pages:\n  media:\n    values:\n      - entity: sensor.indoor\n",
    ],
)
def test_any_word_about_the_window_puts_it_to_use(tmp_path, body):
    assert load(tmp_path, body).window_settings() == Window()


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ("window: {views: []}\n", "window.views"),
        ("window: {views: [clock, calendar]}\n", "window.views"),
        ("window: {weather: light.desk}\n", "window.weather"),
        ("window: {weather: sensor.outside}\n", "window.weather"),
        ("window: {views: [clock, clock]}\n", "once"),
        ("window: {player: light.desk}\n", "window.player"),
        ("window: {view: [clock]}\n", "did you mean views"),
        ("values: {entity: sensor.a}\n", "expected a list"),
        ("values: [{entity: sensor.a}, {entity: sensor.b}, {entity: s.c}, {entity: s.d}]\n", "3"),
        ("values: [{label: Indoor}]\n", "value 1"),
        ("values: [{entity: sensor.a, icon: mdi:no-such-icon}]\n", "icon"),
        ("pages:\n  media: {window: big}\n", "pages.media.window"),
        ("pages:\n  home: {values: []}\n", "only title, icon, dot and window"),
    ],
)
def test_mistakes_about_the_window_are_explained(tmp_path, body, said):
    with pytest.raises(ValueError, match=said):
        load(tmp_path, body)


def test_a_weather_entity_is_kept(tmp_path):
    settings = load(tmp_path, "window: {weather: weather.home}\n").window_settings()
    assert settings.weather == "weather.home"
    assert load(tmp_path, "window: {views: [weather]}\n").window_settings().views == ("weather",)
