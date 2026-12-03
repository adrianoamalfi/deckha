"""Knobs, buttons and settings saved from the editor, with the file left as the user wrote it."""

import pytest

from deckha.bridge.config import BridgeConfig
from deckha.web.store import ConfigStore, DialForm, KeyForm

TOKEN = "old-token-0123456789abcdef"
SOURCE = f"""# My deck
home_assistant:
  url: "http://ha.local:8123"   # the hub
  token: "{TOKEN}"

brightness: 80   # evenings: 40

# Knobs
dials:
  0:
    entity: light.desk   # the desk
    step: 5
  1:
    rotate: {{entity: media_player.room}}
    press: {{entity: scene.movie}}

# Buttons
buttons:
  0:
    label: Night
    tap: {{entity: scene.night, service: turn_on, transition: 3}}
"""


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text(SOURCE)
    return file


def apply(path, method, *args) -> BridgeConfig:
    store = ConfigStore(path)
    return getattr(store, method)(*args, store.read().version)


def dial(path, index, form):
    return apply(path, "save_dial", index, form)


def test_a_knob_label_changes_one_line_only(path):
    dial(path, 0, DialForm(turn="light.desk", step=5, press="same", label="Desk"))
    assert path.read_text() == SOURCE.replace("    step: 5\n", '    step: 5\n    label: "Desk"\n')


def test_a_knob_can_press_something_else(path):
    config = dial(path, 0, DialForm(turn="light.desk", press="other", press_entity="scene.movie"))
    assert config.dials[0].rotate == {"entity": "light.desk"}
    assert config.dials[0].press == {"entity": "scene.movie"}
    assert "# the desk" in path.read_text()


def test_a_knob_that_does_nothing_when_pressed(path):
    config = dial(path, 0, DialForm(turn="light.desk", step=2, press="none", hold=True))
    assert config.dials[0].rotate == {"entity": "light.desk", "step": 2}
    assert config.dials[0].press is None
    assert config.dials[0].hold is False
    text = path.read_text()
    assert "# the desk" in text and "# Buttons" in text


def test_a_knob_only_to_press(path):
    config = dial(path, 2, DialForm(turn="", press="other", press_entity="scene.movie", hold=True))
    assert config.dials[2].rotate is None
    assert config.dials[2].press == {"entity": "scene.movie"}
    assert config.dials[2].hold is True


def test_a_new_knob_is_written_in_the_short_form(path):
    config = dial(path, 2, DialForm(turn="climate.home", press="same"))
    assert config.dials[2].press == {"entity": "climate.home"}
    assert 'entity: "climate.home"' in path.read_text()
    assert path.read_text().index("climate.home") < path.read_text().index("# Buttons")


def test_the_long_form_stays_long(path):
    config = dial(path, 1, DialForm(turn="media_player.room", step=2, press="same"))
    assert config.dials[1].rotate == {"entity": "media_player.room", "step": 2}
    assert config.dials[1].press == {"entity": "media_player.room"}


def test_removing_a_knob_keeps_the_comments(path):
    config = dial(path, 1, None)
    assert 1 not in config.dials
    assert "# Knobs" in path.read_text() and "# Buttons" in path.read_text()


@pytest.mark.parametrize(
    "form",
    [
        DialForm(turn="", press="same"),
        DialForm(turn="", press="none"),
        DialForm(turn="light.desk", press="other"),
        DialForm(turn="light.desk", press="sometimes"),
        DialForm(turn="light.desk", step=-1),
        DialForm(turn="light.desk", icon="/etc/passwd"),
    ],
)
def test_an_impossible_knob_is_refused(path, form):
    with pytest.raises(ValueError):
        dial(path, 0, form)
    assert path.read_text() == SOURCE


def test_a_button_keeps_its_service_data(path):
    config = apply(path, "save_button", 0, KeyForm(entity="scene.late", label="Late"))
    assert config.buttons[0].tap == {"entity": "scene.late", "service": "turn_on", "transition": 3}
    config = apply(path, "save_button", 1, KeyForm(entity="light.desk", hold=True))
    assert config.buttons[1].hold is True
    assert 1 not in apply(path, "save_button", 1, None).buttons


def test_brightness_keeps_its_comment(path):
    assert apply(path, "save_brightness", 35).brightness == 35
    assert path.read_text() == SOURCE.replace("brightness: 80", "brightness: 35")


def test_brightness_can_be_added(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text("keys:\n  0: {tap: {entity: light.a}}\n")
    assert apply(file, "save_brightness", 0).brightness == 0


@pytest.mark.parametrize("value", [-1, 101])
def test_brightness_has_limits(path, value):
    with pytest.raises(ValueError):
        apply(path, "save_brightness", value)


def test_the_connection_changes_two_lines(path):
    config = apply(path, "save_connection", "http://other:8123", "new-token-abc")
    assert (config.ha_url, config.ha_token) == ("http://other:8123", "new-token-abc")
    expected = SOURCE.replace(
        '"http://ha.local:8123"   ', '"http://other:8123"      '
    )  # same column
    assert path.read_text() == expected.replace(TOKEN, "new-token-abc")


@pytest.mark.parametrize("source", ["brightness: 5\n", "home_assistant:\nbrightness: 5\n"])
def test_the_connection_can_be_added(tmp_path, source):
    file = tmp_path / "keys.yaml"
    file.write_text(source)
    config = apply(file, "save_connection", "http://ha:8123", "t0ken")
    assert (config.ha_url, config.ha_token, config.brightness) == ("http://ha:8123", "t0ken", 5)


def test_a_bad_connection_is_refused_without_echoing_the_token(path):
    with pytest.raises(ValueError) as error:
        apply(path, "save_connection", "ha.local", "secret token with spaces")
    assert "secret" not in str(error.value)
    assert path.read_text() == SOURCE


@pytest.mark.parametrize(
    ("line", "saved"),
    [
        ("brightness:   # evenings", "brightness: 35 # evenings"),
        ("brightness: # evenings", "brightness: 35 # evenings"),
        ("brightness: ~", "brightness: 35"),
    ],
)
def test_brightness_keeps_the_comment_of_an_empty_line(tmp_path, line, saved):
    file = tmp_path / "keys.yaml"
    file.write_text(f"{line}\nkeys:\n")
    assert apply(file, "save_brightness", 35).brightness == 35
    assert file.read_text() == f"{saved}\nkeys:\n"
