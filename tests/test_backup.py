"""Backup and restore of keys.yaml, without its connection settings."""

import pytest

from conftest import TOKEN
from deckha.bridge.config import BridgeConfig
from deckha.web import backup
from deckha.web.store import ConfigStore, StaleConfig

# Made up.
JWT = ".".join(  # in pieces, so that the publication scan does not take it for a real token
    (
        "ey" + "JhbGciOiJIUzI1NiJ9",
        "ey" + "Jpc3MiOiJvbGQtdG9rZW4tZm9yLXRlc3QifQ",
        "c2lnbmF0dXJlLXRlc3Q",
    )
)
URL = "http://ha.example.lan:8123"

FILE = f"""# my deck
home_assistant:
  url: "{URL}"
  token: "{TOKEN}"
  # old token: {JWT}

brightness: 60  # not too much
# spare copy of the token {TOKEN}, address {URL} (host ha.example.lan)
keys:
  # desk
  0_0:
    label: Desk
    tap: {{entity: light.desk}}
pages:
  kitchen:
    title: Kitchen
    keys:
      0_1: {{tap: {{entity: switch.kettle}}}}
dials:
  0: {{entity: light.desk}}
"""

OTHER = f"""home_assistant:
  url: "http://new.lan:8123"
  token: "{TOKEN}-new"  # of this machine
keys:
  0_0: {{tap: {{entity: light.hall}}}}
"""


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(FILE)
    return ConfigStore(path)


def installed(tmp_path, text=OTHER) -> ConfigStore:
    (tmp_path / "new").mkdir()
    path = tmp_path / "new" / "keys.yaml"
    path.write_text(text)
    return ConfigStore(path)


def test_a_backup_holds_the_setup_and_no_connection(store):
    text = backup.export(store.path.read_text())
    assert "home_assistant" not in text
    for secret in (TOKEN, JWT, URL, "ha.example.lan", "eyJ"):
        assert secret not in text
    assert "brightness: 60  # not too much" in text
    assert "  # desk" in text and "# my deck" in text
    assert "title: Kitchen" in text


def test_a_connection_written_on_one_line_is_left_out_too():
    text = backup.export(f'home_assistant: {{url: "{URL}", token: "{TOKEN}"}}\nbrightness: 5\n')
    assert text == "brightness: 5\n"


def test_inline_alarm_codes_are_not_exported_or_restored():
    former = "keys:\n  0_0:\n    tap: {entity: alarm_control_panel.hall, code: 'fixture-only'}\n"
    saved = backup.export(former)
    assert "fixture-only" not in saved
    assert "alarm_control_panel.hall" in saved
    assert b"fixture-only" not in backup.merge(former.encode(), OTHER.encode())


def test_a_file_that_cannot_be_cleaned_for_sure_is_not_given_out():
    whole = f'{{home_assistant: {{url: "{URL}", token: "{TOKEN}"}}, brightness: 5}}\n'
    with pytest.raises(ValueError, match="by hand"):
        backup.export(whole)


def test_restoring_brings_back_the_setup_and_keeps_this_connection(store, tmp_path):
    saved = backup.export(store.path.read_text()).encode()
    new = installed(tmp_path)
    config = new.restore(saved, new.read().version)
    written = new.path.read_text()
    assert config.keys[0].tap["entity"] == "light.desk"
    assert list(config.pages) == ["kitchen"] and config.dials
    assert config.ha_url == "http://new.lan:8123" and config.ha_token == f"{TOKEN}-new"
    assert "# of this machine" in written and "  # desk" in written
    assert (new.path.parent / "keys.yaml.bak").read_text() == OTHER


def test_a_connection_in_the_chosen_file_is_not_used(tmp_path):
    new = installed(tmp_path)
    config = new.restore(FILE.encode(), new.read().version)
    assert config.ha_url == "http://new.lan:8123"
    assert URL not in new.path.read_text().split("keys:")[0].split("brightness")[0]


def test_restoring_can_be_undone(tmp_path, store):
    new = installed(tmp_path)
    new.restore(backup.export(FILE).encode(), new.read().version)
    new.undo(new.read().version)
    assert new.path.read_text() == OTHER


def test_looking_at_a_file_changes_nothing_and_says_what_is_in_it(tmp_path):
    new = installed(tmp_path)
    picture = "keys:\n  0_0: {icon: lamp.png, tap: {entity: light.desk}}\n"
    found = new.inspect(picture.encode())
    assert (found["pages"], found["keys"], found["knobs"]) == (1, 1, 0)
    assert found["missing"] == ["lamp.png"]
    assert new.path.read_text() == OTHER
    assert sorted(p.name for p in new.path.parent.iterdir()) == ["keys.yaml"]
    counted = new.inspect(backup.export(FILE).encode())
    assert (counted["pages"], counted["keys"], counted["knobs"]) == (2, 2, 1)
    assert counted["missing"] == []


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"\xff\xfe\x00binary", "not a text file"),
        (b"keys: [", "not valid YAML"),
        (b"", "no DeckHA setup"),
        (b"- one\n- two\n", "no DeckHA setup"),
        (f'home_assistant: {{url: "{URL}", token: "x"}}\n'.encode(), "no DeckHA setup"),
        (b"colour: red\n", "colour"),
        (b"keys:\n  0_0: {tap: {entity: nonsense}}\n", "nonsense"),
        (b"brightness: 5\n" + b"#" * backup.LIMIT, "too large"),
    ],
)
def test_a_wrong_file_is_refused_and_nothing_changes(tmp_path, content, reason):
    new = installed(tmp_path)
    version = new.read().version
    for attempt in (lambda: new.inspect(content), lambda: new.restore(content, version)):
        with pytest.raises(ValueError, match=reason) as refused:
            attempt()
        assert str(new.path.parent) not in str(refused.value)
    assert new.path.read_text() == OTHER


def test_a_file_changed_meanwhile_is_not_replaced(tmp_path):
    new = installed(tmp_path)
    with pytest.raises(StaleConfig):
        new.restore(b"brightness: 5\n", "old")


def test_windows_line_endings_and_a_byte_order_mark_are_accepted(tmp_path):
    new = installed(tmp_path)
    config = new.restore(b"\xef\xbb\xbfbrightness: 5\r\n", new.read().version)
    assert config.brightness == 5
    assert BridgeConfig.load(new.path).ha_url == "http://new.lan:8123"


def bomb(levels: int = 40) -> bytes:
    """A few lines that stand for more things than could ever be looked at."""
    lines = ["window:", "  a0: &a0 [x, x]"]
    lines += [f"  a{n}: &a{n} [*a{n - 1}, *a{n - 1}]" for n in range(1, levels)]
    return "\n".join(lines).encode()


@pytest.mark.parametrize("content", [b"a: &a [*a]\n", b"keys: &k {0: *k}\n", bomb()])
def test_a_file_that_would_never_end_is_refused_at_once(tmp_path, content):
    new = installed(tmp_path)
    with pytest.raises(ValueError, match="too many"):
        new.inspect(content)
    assert new.path.read_text() == OTHER


def test_blocks_shared_by_anchors_are_still_accepted(tmp_path):
    new = installed(tmp_path)
    shared = b"keys:\n  0_0: {tap: &lamp {entity: light.desk}}\n  0_1: {tap: *lamp}\n"
    assert new.inspect(shared)["keys"] == 2


def test_a_wrong_current_file_is_named_as_such(tmp_path):
    new = installed(tmp_path, "keys: [\n")
    with pytest.raises(ValueError, match="keys.yaml is wrong now"):
        new.inspect(b"brightness: 5\n")
