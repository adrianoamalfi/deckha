"""Minimum and maximum of a value in the wide window: very small, very large."""

import pytest

from deckha.bridge.config import BridgeConfig
from deckha.web.store import ConfigStore, ValuesForm, WindowForm

BASE = (
    "home_assistant:\n  url: http://ha.local:8123\n  token: t\n"
    "keys:\n  0_0:\n    tap: {entity: light.a}\n"
)
HUGE = 10**400


def written(tmp_path, text=""):
    path = tmp_path / "keys.yaml"
    path.write_text(BASE + text, encoding="utf-8")
    return path


def save(store, low, high):
    values = ValuesForm([{"entity": "sensor.a", "min": low, "max": high}], "", "arcs")
    return store.save_window(
        WindowForm(["clock", "values"], ""), store.read().version, values=values
    )


@pytest.mark.parametrize(("low", "high"), [(0, 0.00005), (-0.00001, 1), (0, 1e21), (2.5e-7, 3e-7)])
def test_a_limit_written_with_an_exponent_is_saved_and_read_back(tmp_path, low, high):
    path = written(tmp_path)
    store = ConfigStore(path)
    save(store, low, high)
    (value,) = BridgeConfig.load(path).values
    assert (value.low, value.high) == (low, high)
    save(store, low, high)  # and the file can be saved again


@pytest.mark.parametrize("text", ["1e-5", "1E-5", "2.5e+3"])
def test_an_exponent_written_by_hand_is_a_number(tmp_path, text):
    path = written(tmp_path, f"values:\n  - {{entity: sensor.a, max: {text}}}\n")
    (value,) = BridgeConfig.load(path).values
    assert value.high == float(text)


@pytest.mark.parametrize("limit", [str(HUGE), "1e400", '"12"', "e5"])
def test_what_is_no_usable_number_is_reported_in_the_file(tmp_path, limit):
    path = written(tmp_path, f"values:\n  - {{entity: sensor.a, min: {limit}}}\n")
    with pytest.raises(ValueError, match="min: expected a number"):
        BridgeConfig.load(path)


@pytest.mark.parametrize("limit", [HUGE, -HUGE, float("inf"), "1e-5", True])
def test_what_is_no_usable_number_is_refused_from_the_editor(tmp_path, limit):
    path = written(tmp_path)
    before = path.read_text()
    with pytest.raises(ValueError, match="Minimum and maximum must be numbers"):
        save(ConfigStore(path), limit, None)
    assert path.read_text() == before
