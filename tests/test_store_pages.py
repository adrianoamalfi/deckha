"""Pages and page actions saved from the editor, with the file left as the user wrote it."""

import pytest

from deckha.bridge.config import HOME, BridgeConfig
from deckha.web.store import ConfigStore, DialForm, KeyForm, PageForm, StaleConfig

SOURCE = """# My deck
home_assistant:
  url: "http://ha.local:8123"
  token: "old-token-0123456789abcdef"

keys:
  0_0: {tap: {entity: light.desk}}   # desk
  0_1:
    page: "media"

dials:
  0:
    entity: light.desk

pages:
  # evenings
  media:
    title: "Media"   # the sofa
    sub: true
    keys:
      0_1:
        tap: {entity: media_player.room}
      # volume
      0_2:
        tap: {entity: media_player.room, service: volume_up}

  extra:
    keys:
      0_0: {tap: {entity: scene.movie}}

# the end
"""


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text(SOURCE)
    return file


def apply(path, method, *args, **kwargs):
    store = ConfigStore(path)
    return getattr(store, method)(*args, store.read().version, **kwargs)


def test_a_key_on_a_page_changes_that_block_only(path):
    form = KeyForm(entity="media_player.room", service="media_next_track")
    config = apply(path, "save_key", 3, form, page="media")
    assert config.pages["media"].keys[3].tap == {
        "entity": "media_player.room",
        "service": "media_next_track",
    }
    written = path.read_text()
    added = (
        '      0_3:\n        tap:\n          entity: "media_player.room"\n'
        "          service: media_next_track\n"
    )
    assert added in written
    assert written.replace(added, "") == SOURCE
    assert config.keys[0].tap == {"entity": "light.desk"}


def test_removing_a_page_key_keeps_the_rest(path):
    config = apply(path, "save_key", 2, None, page="media")
    assert sorted(config.pages["media"].keys) == [1]
    assert "# volume" in path.read_text() and "# the end" in path.read_text()
    assert sorted(config.pages["extra"].keys) == [0]


def test_choosing_another_action_drops_the_old_data(path):
    path.write_text(
        SOURCE.replace("service: volume_up}", "service: volume_set, volume_level: 0.2}")
    )
    same = KeyForm(entity="media_player.room", service="volume_set")
    assert (
        apply(path, "save_key", 2, same, page="media").pages["media"].keys[2].tap["volume_level"]
        == 0.2
    )
    usual = KeyForm(entity="media_player.room", service="")
    config = apply(path, "save_key", 2, usual, page="media")
    assert config.pages["media"].keys[2].tap == {"entity": "media_player.room"}


def test_a_key_and_a_button_can_open_a_page(path):
    config = apply(path, "save_key", 0, KeyForm(entity="", page="extra", label="More"))
    assert (config.keys[0].page, config.keys[0].tap) == ("extra", None)
    assert "# desk" in path.read_text()
    config = apply(path, "save_button", 1, KeyForm(entity="", page="next"))
    assert config.buttons[1].page == "next"
    config = apply(path, "save_key", 0, KeyForm(entity="light.desk"))
    assert (config.keys[0].page, config.keys[0].tap) == (None, {"entity": "light.desk"})


def test_a_page_can_redefine_a_knob_and_give_it_back(path):
    form = DialForm(turn="media_player.room")
    config = apply(path, "save_dial", 0, form, page="extra")
    assert config.dials_on("extra")[0].rotate == {"entity": "media_player.room"}
    assert config.dials[0].rotate == {"entity": "light.desk"}
    config = apply(path, "save_dial", 0, None, page="extra")
    assert config.dials_on("extra")[0].rotate == {"entity": "light.desk"}


def test_the_back_key_of_a_sub_page_cannot_be_taken(path):
    with pytest.raises(ValueError, match="Back"):
        apply(path, "save_key", 0, KeyForm(entity="light.desk"), page="media")
    assert path.read_text() == SOURCE


def test_a_new_page_gets_a_name_from_its_title(path):
    store = ConfigStore(path)
    config, name = store.add_page(PageForm(title="Café & lights", sub=True), store.read().version)
    assert name == "cafe-lights"
    assert config.pages[name].sub and config.title(name) == "Café & lights"
    assert list(config.pages) == ["media", "extra", name]
    config, again = store.add_page(PageForm(title="Media"), store.read().version)
    assert again == "media-2"
    config = store.save_key(0, KeyForm(entity="light.desk"), store.read().version, page=again)
    assert config.pages[again].keys[0].tap == {"entity": "light.desk"}


@pytest.mark.parametrize("title", ["Next", "Yes", "123", "!!!", "x" * 60, "Home"])
def test_any_title_makes_a_usable_page(path, title):
    store = ConfigStore(path)
    config, name = store.add_page(PageForm(title=title), store.read().version)
    assert config.title(name) == title


@pytest.mark.parametrize("pages", ["", "pages:\n", "pages: {}\n"])
def test_the_first_added_page_creates_the_section(tmp_path, pages):
    path = tmp_path / "keys.yaml"
    path.write_text(
        SOURCE.split("pages:")[0].replace('    page: "media"\n', "    label: x\n") + pages
    )
    store = ConfigStore(path)
    _, name = store.add_page(PageForm(title="More"), store.read().version)
    config = store.save_key(4, KeyForm(entity="light.desk"), store.read().version, page=name)
    assert config.pages["more"].keys[4].tap == {"entity": "light.desk"}


def test_a_page_title_and_kind_can_change(path):
    config = apply(path, "save_page", "extra", PageForm(title="Scenes"))
    assert config.title("extra") == "Scenes"
    assert path.read_text() == SOURCE.replace("  extra:\n", '  extra:\n    title: "Scenes"\n')
    config = apply(path, "save_page", "media", PageForm(title="Media"))
    assert not config.pages["media"].sub and "# the sofa" in path.read_text()


def test_the_first_page_can_be_titled_and_untitled(path):
    config = apply(path, "save_page", HOME, PageForm(title="Start"))
    assert config.title(HOME) == "Start"
    config = apply(path, "save_page", HOME, PageForm())
    assert config.title(HOME) == "Home"
    assert BridgeConfig.load(path).pages.keys() == {"media", "extra"}
    with pytest.raises(ValueError, match="sub-page"):
        apply(path, "save_page", HOME, PageForm(sub=True))


def test_a_page_in_use_is_not_removed(path):
    with pytest.raises(ValueError, match="Key 2 on page Home opens this page"):
        apply(path, "delete_page", "media")
    assert path.read_text() == SOURCE


def test_removing_pages_down_to_none(path):
    config = apply(path, "delete_page", "extra")
    assert list(config.pages) == ["media"] and "# the end" in path.read_text()
    apply(path, "save_key", 1, None)
    config = apply(path, "delete_page", "media")
    assert not config.pages and "pages:" not in path.read_text()


def test_unknown_pages_and_stale_files_are_refused(path):
    with pytest.raises(ValueError, match="does not exist"):
        apply(path, "save_key", 0, None, page="nowhere")
    with pytest.raises(StaleConfig):
        ConfigStore(path).save_key(3, KeyForm(entity="light.desk"), "old", page="extra")


def test_windows_line_endings_stay(path):
    path.write_bytes(SOURCE.replace("\n", "\r\n").encode())
    apply(path, "save_key", 5, KeyForm(entity="light.desk"), page="extra")
    content = path.read_bytes()
    assert content.count(b"\r\n") == content.count(b"\n")


def test_a_page_sharing_a_block_is_left_to_the_user(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(
        "keys:\n  0: &desk\n    tap: {entity: light.desk}\n"
        "pages:\n  extra:\n    keys:\n      1: *desk\n"
    )
    with pytest.raises(ValueError, match="by hand"):
        apply(path, "save_key", 2, KeyForm(entity="light.desk"), page="extra")
