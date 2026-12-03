"""A mistake in the configuration is reported, not silently ignored."""

import pytest

from deckha.bridge.config import BridgeConfig

LIGHT = "{entity: light.desk}"


def load(tmp_path, text: str) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(text)
    return BridgeConfig.load(path)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("brightnes: 50\n", r"brightnes is not a known setting.*did you mean brightness"),
        ("home_assistant: {adress: x}\n", r"home_assistant\.adress is not a known setting"),
        (f"keys:\n  0_0: {{lable: Desk, tap: {LIGHT}}}\n", r"keys\.0_0\.lable.*did you mean label"),
        (f"keys:\n  0_0: {{press: {LIGHT}}}\n", r"keys\.0_0\.press is not a known setting.*tap"),
        (f"dials:\n  0: {{tap: {LIGHT}}}\n", r"dials\.0\.tap is not a known setting"),
        ("dials:\n  0: {rotate: {entity: light.desk, stp: 5}}\n", r"dials\.0\.rotate\.stp"),
        ("dials:\n  0: {entity: light.desk, rotate: {entity: light.hall}}\n", r"dials\.0.*both"),
        ("dials:\n  0: {step: 5}\n", r"dials\.0\.step is not a known setting"),
        (f"buttons:\n  0: {{style: gauge, tap: {LIGHT}}}\n", r"buttons\.0\.style"),
        ("keys:\n  0: {tap: {entity: light.desk, servce: turn_on}}\n", r"servce.*service"),
        ("brightness: bright\n", r"brightness: expected a number from 0 to 100"),
        ("brightness: 150\n", r"brightness: expected a number from 0 to 100"),
        ("keys:\n  0: {label: 12}\n", r"keys\.0\.label: expected text"),
        ("keys:\n  0: {show_state: maybe}\n", r"keys\.0\.show_state: expected true or false"),
        ("keys: [a, b]\n", r"keys must be a group"),
        ("home_assistant: nowhere\n", r"home_assistant must be a group"),
        ("dials:\n  left: {}\n", r"dial 'left' does not exist"),
        ("keys:\n  a_b: {}\n", r"key 'a_b' does not exist"),
        ("keys:\n  0_1: {}\n  1: {}\n", r"keys\.1 and keys\.0_1 are the same key"),
        ("keys:\n  0_1: {label: a}\n  0_1: {label: b}\n", r"line 3.*'0_1' is written twice"),
    ],
)
def test_a_mistake_is_named(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        load(tmp_path, text)


def test_the_message_says_which_file(tmp_path):
    with pytest.raises(ValueError, match="keys.yaml"):
        load(tmp_path, "brightnes: 50\n")


@pytest.mark.parametrize(
    "text",
    [
        "home_assistant:\n  url: http://x\n  tokn: s3cr3t-value\n",
        "home_assistant:\n  token: s3cr3t-value\n  token: s3cr3t-value\n",
        "home_assistant: s3cr3t-value\n",
    ],
)
def test_the_token_is_never_quoted(tmp_path, text):
    with pytest.raises(ValueError) as error:
        load(tmp_path, text)
    assert "s3cr3t" not in str(error.value)


def test_service_data_is_still_passed_through(tmp_path):
    config = load(tmp_path, "keys:\n  0: {tap: {entity: light.desk, brightness_pct: 40}}\n")
    assert config.keys[0].tap["brightness_pct"] == 40


def test_empty_sections_and_bare_keys_are_fine(tmp_path):
    config = load(tmp_path, "keys:\n  0:\ndials:\nbrightness: 0\n")
    assert list(config.keys) == [0] and config.brightness == 0


def test_a_duplicate_says_which_file(tmp_path):
    with pytest.raises(ValueError, match=r"keys\.yaml: line 3"):
        load(tmp_path, "keys:\n  0_1: {label: a}\n  0_1: {label: b}\n")


def test_nested_merges_are_not_taken_for_duplicates(tmp_path):
    text = """
keys:
  0: &base {label: a}
  1:
    <<: &mid {<<: *base, label: b}
  2: *mid
"""
    config = load(tmp_path, text)
    assert [config.keys[i].label for i in (0, 1, 2)] == ["a", "b", "b"]


@pytest.mark.parametrize("section", ["dials", "buttons"])
def test_a_key_address_is_not_a_dial_or_button(tmp_path, section):
    with pytest.raises(ValueError, match="does not exist"):
        load(tmp_path, f"{section}:\n  0_1: {{}}\n")
