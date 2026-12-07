"""Saving keys from the web editor: the file stays the user's, and never becomes invalid."""

import os
import stat
from pathlib import Path

import pytest

from deckha.bridge.config import BridgeConfig
from deckha.web.store import ConfigStore, KeyForm, StaleConfig

TOKEN = "secret-token-0123456789abcdef"
SOURCE = f"""# My deck
home_assistant:
  url: "http://ha.local:8123"
  token: "{TOKEN}"   # keep private

keys:
  # the desk
  0_0:
    label: "Desk"
    tap: {{entity: light.desk, service: turn_on, brightness_pct: 40}}
    show_state: true

  1_0:
    icon: lamp.png
    tap:
      entity: "light.lamp"

  2_2:
    style: gauge
    hold: true
    tap:
      entity: "climate.home"

dials:
  0:
    entity: "light.desk"   # knob
"""


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text(SOURCE, encoding="utf-8")
    file.chmod(0o640)
    return file


def save(path, index, form):
    store = ConfigStore(path)
    return store.save_key(index, form, store.read().version)


def test_changing_a_label_leaves_everything_else_as_written(path):
    save(path, 0, KeyForm(entity="light.desk", label="Table"))
    text = path.read_text()
    assert text == SOURCE.replace('label: "Desk"', 'label: "Table"')


def test_the_previous_file_is_kept_with_the_same_permissions(path):
    save(path, 0, KeyForm(entity="light.desk", label="Table"))
    backup = path.with_name("keys.yaml.bak")
    assert backup.read_text() == SOURCE
    assert stat.S_IMODE(backup.stat().st_mode) == 0o640
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert sorted(p.name for p in path.parent.iterdir()) == ["keys.yaml", "keys.yaml.bak"]


def test_the_same_kind_of_entity_keeps_the_service_and_its_data(path):
    config = save(path, 0, KeyForm(entity="light.other", label="Desk"))
    assert config.keys[0].tap == {
        "entity": "light.other",
        "service": "turn_on",
        "brightness_pct": 40,
    }


def test_another_kind_of_entity_drops_them(path):
    config = save(path, 0, KeyForm(entity="scene.movie", label="Desk"))
    assert config.keys[0].tap == {"entity": "scene.movie"}
    assert config.keys[0].show_state is True


def test_a_new_key_is_written_by_row_and_column(path):
    config = save(path, 6, KeyForm(entity="switch.fan", label="on", icon="mdi:fan", hold=True))
    assert config.keys[6].label == "on"  # text, not the YAML 1.1 word for true
    assert config.keys[6].hold is True
    assert "1_1:" in path.read_text()
    assert "# knob" in path.read_text()


def test_empty_choices_remove_settings(path):
    config = save(path, 12, KeyForm(entity="climate.home", style="", label="", hold=False))
    key = config.keys[12]
    assert (key.style, key.label, key.hold) == (None, None, False)


def test_an_image_icon_is_kept_unless_changed(path):
    assert save(path, 5, KeyForm(entity="light.lamp", icon=None)).keys[5].icon == "lamp.png"
    assert save(path, 5, KeyForm(entity="light.lamp", icon="")).keys[5].icon is None


def test_a_key_can_be_emptied(path):
    config = save(path, 5, None)
    assert 5 not in config.keys
    assert "# the desk" in path.read_text()
    assert "# knob" in path.read_text()


def test_a_file_without_keys_gets_them(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text("brightness: 50\n")
    assert save(file, 0, KeyForm(entity="light.a")).keys[0].tap == {"entity": "light.a"}


@pytest.mark.parametrize(
    "form",
    [
        KeyForm(entity="not an entity"),
        KeyForm(entity="light.a", icon="mdi:no-such-icon-here"),
        KeyForm(entity="light.a", icon="/etc/passwd"),
        KeyForm(entity="light.a", style="round"),
        KeyForm(entity="light.a", label="x" * 101),
    ],
)
def test_a_wrong_value_leaves_the_file_alone(path, form):
    with pytest.raises(ValueError) as error:
        save(path, 0, form)
    assert TOKEN not in str(error.value)
    assert path.read_text() == SOURCE
    assert [p.name for p in path.parent.iterdir()] == ["keys.yaml"]


def test_a_file_changed_meanwhile_is_not_overwritten(path):
    store = ConfigStore(path)
    version = store.read().version
    path.write_text(SOURCE + "# edited by hand\n")
    with pytest.raises(StaleConfig):
        store.save_key(0, KeyForm(entity="light.desk"), version)
    assert path.read_text().endswith("# edited by hand\n")


def test_an_invalid_file_is_reported_without_its_content(path):
    path.write_text(f'home_assistant:\n  token: "{TOKEN}\n')
    with pytest.raises(ValueError) as error:
        ConfigStore(path).read()
    assert TOKEN not in str(error.value)


def test_shared_blocks_are_not_changed_behind_the_users_back(tmp_path):
    file = tmp_path / "keys.yaml"
    text = "keys:\n  0: {tap: &t {entity: light.a}}\n  1: {tap: *t}\n"
    file.write_text(text)
    with pytest.raises(ValueError, match="by hand"):
        save(file, 0, KeyForm(entity="light.b"))
    assert file.read_text() == text
    assert BridgeConfig.load(file).keys[1].tap == {"entity": "light.a"}


SECTIONS = """keys:
  0_0:
    label: A
    tap:
      entity: light.a

  # about B
  0_1:
    tap:
      entity: light.b   # inline b

# Dials: three knobs
dials:
  0:
    entity: light.a
"""


def written(tmp_path, text, index, form):
    file = tmp_path / "keys.yaml"
    file.write_bytes(text.encode())
    save(file, index, form)
    return file.read_bytes().decode()


def test_adding_a_key_leaves_the_comments_where_they_were(tmp_path):
    text = written(tmp_path, SECTIONS, 7, KeyForm(entity="light.c"))
    added = '\n  1_2:\n    tap:\n      entity: "light.c"\n'
    assert text == SECTIONS.replace("# inline b\n", "# inline b\n" + added)


def test_new_settings_go_inside_their_key(tmp_path):
    text = written(tmp_path, SECTIONS, 1, KeyForm(entity="light.b", label="B", hold=True))
    assert text == SECTIONS.replace("# inline b\n", '# inline b\n    label: "B"\n    hold: true\n')


@pytest.mark.parametrize(
    ("index", "gone"),
    [
        (0, "  0_0:\n    label: A\n    tap:\n      entity: light.a\n"),
        (1, "  0_1:\n    tap:\n      entity: light.b   # inline b\n"),
    ],
)
def test_removing_a_key_keeps_every_comment_around_it(tmp_path, index, gone):
    assert written(tmp_path, SECTIONS, index, None) == SECTIONS.replace(gone, "")


def test_wider_indentation_and_windows_line_ends_survive(tmp_path):
    source = "keys:\r\n    0:\r\n        tap:\r\n            entity: light.a\r\n"
    text = written(tmp_path, source, 0, KeyForm(entity="light.a", label="A"))
    assert text == source + '        label: "A"\r\n'


@pytest.mark.parametrize("source", ["keys:\n", "keys: {}\n", "brightness: 5"])
def test_the_first_key_can_be_added(tmp_path, source):
    file = tmp_path / "keys.yaml"
    file.write_text(source)
    assert save(file, 0, KeyForm(entity="light.a")).keys[0].tap == {"entity": "light.a"}


def test_keys_written_on_one_line_are_left_to_the_user(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text("keys: {0: {tap: {entity: light.a}}}\n")
    with pytest.raises(ValueError, match="by hand"):
        save(file, 1, KeyForm(entity="light.b"))


def test_a_replaced_token_does_not_linger_in_the_copy(path):
    store = ConfigStore(path)
    save(path, 0, KeyForm(entity="light.desk", label="Before"))
    store.save_connection("http://ha.local:8123", "new-token-9876543210", store.read().version)
    backup = path.with_name("keys.yaml.bak")
    assert not backup.exists() or TOKEN not in backup.read_text()
    assert sorted(p.name for p in path.parent.iterdir()) == ["keys.yaml"]


def test_the_copy_is_never_open_to_more_people_than_the_file(path, monkeypatch):
    path.chmod(0o600)
    seen = []
    real = Path.chmod

    def spy(self, mode, **kwargs):
        if self.name.startswith(".keys-"):
            seen.append(stat.S_IMODE(self.stat().st_mode))
        return real(self, mode, **kwargs)

    monkeypatch.setattr(Path, "chmod", spy)
    previous = os.umask(0o022)
    try:
        save(path, 0, KeyForm(entity="light.desk", label="Again"))
    finally:
        os.umask(previous)
    assert seen == [0o600, 0o600]
    assert stat.S_IMODE(path.with_suffix(".yaml.bak").stat().st_mode) == 0o600
