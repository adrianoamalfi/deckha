"""Characterization tests for scaffold modules kept in increment 001."""

import io
from pathlib import Path

import pytest
from PIL import Image

from deckha.bridge.config import BridgeConfig
from deckha.renderer.render import KeyRenderer

EXAMPLE = Path(__file__).parent.parent / "examples" / "keys.yaml"


def test_example_config_loads():
    config = BridgeConfig.load(EXAMPLE)
    assert (len(config.keys), len(config.dials), len(config.buttons)) == (11, 3, 1)


@pytest.mark.parametrize(("key_id", "index"), [("0_0", 0), ("1_2", 7), ("3", 3), (4, 4)])
def test_key_addressing(tmp_path, key_id, index):
    path = tmp_path / "keys.yaml"
    path.write_text(f"keys:\n  {key_id!r}:\n    label: x\n")
    assert list(BridgeConfig.load(path).keys) == [index]


@pytest.mark.parametrize(
    "text",
    ["keys:\n  2_3:\n    label: x\n", "keys:\n  14: {}\n", "dials:\n  3: {}\n",
     "buttons:\n  2: {}\n"],
)  # fmt: skip
def test_controls_that_do_not_exist_are_rejected(tmp_path, text):
    path = tmp_path / "keys.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match="does not exist"):
        BridgeConfig.load(path)


def test_missing_config_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        BridgeConfig.load(tmp_path / "missing.yaml")


VIEWS = [
    *("on", "off", "neutral", "pending", "error", "unavailable", "missing", "offline"),
    "starting",
]


def test_every_view_renders_as_a_distinct_196px_key():
    renderer = KeyRenderer()
    images = [renderer.render_key(label="Desk", view=view) for view in VIEWS]
    assert {Image.open(io.BytesIO(png)).size for png in images} == {(196, 196)}
    assert len(set(images)) == len(VIEWS)


def test_views_differ_in_shape_not_only_in_colour():
    renderer = KeyRenderer()
    grey = [
        Image.open(io.BytesIO(renderer.render_key(label="Desk", view=v))).convert("1").tobytes()
        for v in VIEWS
    ]
    assert len(set(grey)) == len(VIEWS)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "empty"),
        ("keys: {}\n", "home_assistant.url"),
        ("home_assistant: {url: 'http://x', token: YOUR_LONG_LIVED_ACCESS_TOKEN}\n", "token"),
        ("keys:\n  0: {tap: {service: toggle}}\n", "entity"),
        ("keys:\n  0: {tap: {entity: desk}}\n", "entity"),
    ],
)
def test_unusable_config_is_explained(tmp_path, text, problem):
    path = tmp_path / "keys.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match=problem):
        BridgeConfig.load(path).require_connection()


def test_yaml_error_does_not_quote_the_token(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text('home_assistant:\n  token: "s3cr3t-value\n  url: x\n')
    with pytest.raises(ValueError, match="Invalid YAML") as error:
        BridgeConfig.load(path)
    assert "s3cr3t" not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.parametrize(
    ("action", "problem"),
    [
        ("{entity: light.desk, entity_id: lock.door}", "entity_id"),
        ("{entity: light.desk, area_id: hall}", "area_id"),
        ("{entity: light.desk, service: '../lock/unlock'}", "service"),
    ],
)
def test_an_action_cannot_reach_beyond_its_entity(tmp_path, action, problem):
    path = tmp_path / "keys.yaml"
    path.write_text(f"keys:\n  0:\n    tap: {action}\n")
    with pytest.raises(ValueError, match=problem):
        BridgeConfig.load(path)


def test_unknown_mdi_icon_is_rejected_with_its_place(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text("keys:\n  0_1: {icon: 'mdi:not-a-real-icon'}\n")
    with pytest.raises(ValueError, match=r"keys\.0_1\.icon.*not-a-real-icon"):
        BridgeConfig.load(path)


def test_icon_files_are_relative_to_the_config_file(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text("keys:\n  0: {icon: 'mine.png'}\n")
    assert BridgeConfig.load(path).directory == tmp_path


def test_a_knob_needs_only_an_entity(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text("dials:\n  0: {entity: light.desk, step: 10, label: Desk}\n")
    knob = BridgeConfig.load(path).dials[0]
    assert knob.rotate == {"entity": "light.desk", "step": 10}
    assert knob.press == {"entity": "light.desk"}
    assert knob.label == "Desk"


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("{entity: desk}", r"dials\.0.*entity"),
        ("{entity: light.desk, step: -1}", "step"),
        ("{rotate: {entity: light.desk, param: brightness}}", "param"),
        ("{rotate: {entity: light.desk, service: turn_on}}", "service"),
    ],
)
def test_unusable_knob_settings(tmp_path, text, problem):
    path = tmp_path / "keys.yaml"
    path.write_text(f"dials:\n  0: {text}\n")
    with pytest.raises(ValueError, match=problem):
        BridgeConfig.load(path)


def test_a_key_can_be_an_instrument(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text("keys:\n  2_0: {style: gauge, tap: {entity: light.desk}}\n")
    assert BridgeConfig.load(path).keys[10].style == "gauge"


@pytest.mark.parametrize("key", ["{style: dial, tap: {entity: light.desk}}", "{style: gauge}"])
def test_wrong_instrument_settings_are_refused(tmp_path, key):
    path = tmp_path / "keys.yaml"
    path.write_text(f"keys:\n  2_0: {key}\n")
    with pytest.raises(ValueError, match=r"keys\.2_0\.style"):
        BridgeConfig.load(path)
