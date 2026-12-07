"""Saving the wide window from the web editor."""

import pytest

from deckha.bridge.config import HOME, BridgeConfig, Window, WindowValue
from deckha.web.store import ConfigStore, PageForm, ValuesForm, WindowForm

FILE = """# My deck
home_assistant:
  url: "http://ha.local:8123"
  token: "t"   # keep

keys:
  0: {tap: {entity: light.desk}}   # desk

pages:
  media:   # the music page
    title: "Media"
    keys:
      0: {tap: {entity: media_player.room}}  # play

  garden:
    sub: true
"""

INDOOR = {"entity": "sensor.indoor", "label": "Indoor", "icon": None}
OUTDOOR = {"entity": "sensor.outdoor", "label": "", "icon": "mdi:thermometer"}


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(FILE)
    return ConfigStore(path)


def save_window(store, form) -> tuple[BridgeConfig, str]:
    config = store.save_window(form, store.read().version)
    return config, store.path.read_text()


def save_page(store, page, form) -> tuple[BridgeConfig, str]:
    config = store.save_window(None, store.read().version, page, form)
    return config, store.path.read_text()


def untouched(text: str) -> None:
    for line in FILE.splitlines():
        if line.strip() and "sub: true" not in line:
            assert line in text.splitlines(), line


def test_the_views_and_the_player_are_added_and_changed(store):
    config, text = save_window(store, WindowForm(["clock", "playing"], "media_player.room"))
    assert config.window == Window(("clock", "playing"), "media_player.room")
    assert "views: [clock, playing]" in text
    assert text.index("window:") < text.index("pages:")
    untouched(text)
    config, text = save_window(store, WindowForm(["values", "clock"]))
    assert config.window == Window(("values", "clock"), None)
    assert "  player:" not in text
    untouched(text)


def test_a_comment_in_the_window_section_stays(store):
    store.path.write_text(FILE + "\nwindow:\n  player: media_player.room  # mine\n")
    _, text = save_window(store, WindowForm(["clock"], "media_player.room"))
    assert "# mine" in text and "views: [clock]" in text


def test_the_values_of_the_first_page_and_its_view(store):
    config, text = save_page(store, HOME, ValuesForm([INDOOR, OUTDOOR], "values"))
    assert config.values == [
        WindowValue("sensor.indoor", "Indoor", None),
        WindowValue("sensor.outdoor", None, "mdi:thermometer"),
    ]
    assert config.window_on(HOME) == "values"
    untouched(text)
    config, text = save_page(store, HOME, ValuesForm([OUTDOOR], "clock"))
    assert [value.entity for value in config.values] == ["sensor.outdoor"]
    assert config.window_on(HOME) == "clock"
    untouched(text)
    config, text = save_page(store, HOME, ValuesForm([], ""))
    assert config.values == [] and config.window_on(HOME) is None
    assert "values" not in text and "home:" not in text
    assert text.rstrip() == FILE.rstrip()


def test_the_view_of_the_first_page_goes_next_to_its_title(store):
    store.path.write_text(FILE.replace("pages:\n", 'pages:\n  home:\n    title: "Start"\n'))
    config, text = save_page(store, HOME, ValuesForm(None, "playing"))
    assert (config.home_title, config.home_window) == ("Start", "playing")
    config, text = save_page(store, HOME, ValuesForm(None, ""))
    assert (config.home_title, config.home_window) == ("Start", None)


def test_a_page_without_a_pages_section_can_still_prefer_a_view(store):
    store.path.write_text(FILE.split("pages:")[0])
    config, _ = save_page(store, HOME, ValuesForm(None, "clock"))
    assert config.home_window == "clock"


@pytest.mark.parametrize("name", ["media", "garden"])
def test_a_page_gets_values_of_its_own_and_gives_them_up(store, name):
    config, text = save_page(store, name, ValuesForm([INDOOR], "values"))
    assert config.values_on(name) == [WindowValue("sensor.indoor", "Indoor", None)]
    assert config.window_on(name) == "values"
    assert config.pages["media"].title == "Media" and config.pages["garden"].sub
    untouched(text)
    config, text = save_page(store, name, ValuesForm([], "values"))
    assert config.pages[name].values == []
    config, text = save_page(store, name, ValuesForm(None, ""))
    assert config.pages[name].values is None and config.window_on(name) is None
    assert "values" not in text and "window" not in text
    untouched(text)


def test_what_was_written_about_a_value_stays_with_it(store):
    store.path.write_text(
        FILE + "\nvalues:\n  - entity: sensor.indoor   # by the window\n    label: Indoor\n"
    )
    config, text = save_page(store, HOME, ValuesForm([INDOOR, OUTDOOR], ""))
    assert "# by the window" in text and len(config.values) == 2


def test_saving_what_is_already_there_writes_nothing(store):
    save_page(store, "media", ValuesForm([INDOOR], "values"))
    before = store.path.stat().st_mtime_ns, store.path.read_text()
    save_page(store, "media", ValuesForm([INDOOR], "values"))
    save_page(store, HOME, ValuesForm(None, ""))
    assert (store.path.stat().st_mtime_ns, store.path.read_text()) == before


@pytest.mark.parametrize(
    "form",
    [
        WindowForm([]),
        WindowForm(["clock", "clock"]),
        WindowForm(["calendar"]),
        WindowForm(["clock"], "", "light.desk"),
        WindowForm(["clock"], "light.desk"),
    ],
)
def test_a_wrong_window_is_refused(store, form):
    with pytest.raises(ValueError):
        save_window(store, form)
    assert store.path.read_text() == FILE


@pytest.mark.parametrize(
    "form",
    [
        ValuesForm([INDOOR] * 4),
        ValuesForm([{"entity": "not an id"}]),
        ValuesForm([{"entity": "sensor.a", "icon": "/etc/passwd"}]),
        ValuesForm(["sensor.a"]),
        ValuesForm(None, "big"),
    ],
)
def test_wrong_values_are_refused(store, form):
    with pytest.raises(ValueError):
        save_page(store, "media", form)
    assert store.path.read_text() == FILE


def test_the_whole_window_is_saved_at_once(store):
    config = store.save_window(
        WindowForm(["values"]), store.read().version, "media", ValuesForm([INDOOR], "values")
    )
    assert config.window == Window(("values",), None)
    assert config.values_on("media")[0].entity == "sensor.indoor"
    untouched(store.path.read_text())


def test_clearing_the_first_name_keeps_the_view_of_the_first_page(store):
    save_page(store, HOME, ValuesForm(None, "clock"))
    store.save_page(HOME, PageForm("Start"), store.read().version)
    config = store.save_page(HOME, PageForm(""), store.read().version)
    assert (config.home_title, config.home_window) == (None, "clock")


def test_no_values_said_about_the_first_page_leaves_them(store):
    save_page(store, HOME, ValuesForm([INDOOR], ""))
    config, _ = save_page(store, HOME, ValuesForm(None, "values"))
    assert [value.entity for value in config.values] == ["sensor.indoor"]


def test_new_settings_are_placed_cleanly(store):
    store.path.write_text(FILE.replace("pages:\n", "# the other pages\npages:\n"))
    _, text = save_window(store, WindowForm(["clock"]))
    assert "# the other pages\npages:" in text
    _, text = save_page(store, "garden", ValuesForm([INDOOR], "values"))
    garden = text[text.index("  garden:") :].rstrip()
    assert "\n\n" not in garden, garden
