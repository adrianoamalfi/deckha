"""Moving, copying and duplicating controls and pages in keys.yaml."""

import pytest

from deckha.bridge.config import BridgeConfig
from deckha.web.store import ConfigStore, KeyForm, StaleConfig, ValuesForm

FILE = """\
# my deck
home_assistant:
  url: http://ha.local:8123
  token: secret-token

keys:
  # the lamp
  0_0:
    tap: {entity: light.lamp}   # main one
    label: Lamp
    hide: [state]
  0_1:
    tap:
      entity: lock.door
      service: unlock
    hold: true
  0_2: {page: media, label: Music}

dials:
  0: {entity: light.lamp}

buttons:
  0: {page: previous}
  1: {page: next}

pages:
  # more things
  second:
    title: Second
    keys:
      1_0:
        tap: {entity: switch.fan}
    dials:
      1: {entity: media_player.tv}

  media:
    title: Media
    sub: true
    keys:
      0_1:
        tap: {entity: media_player.tv}

  third:
    title: Third
"""


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(FILE, encoding="utf-8")
    return ConfigStore(path)


def now(store):
    return store.read().version


def text(store):
    return store.path.read_text(encoding="utf-8")


def test_a_key_moves_to_an_empty_place_with_everything_it_had(store):
    before = store.read().config.keys[1]
    config = store.move("keys", ("home", 1), ("home", 7), now(store))
    assert 1 not in config.keys
    assert config.keys[7] == before and config.keys[7].hold
    assert "# my deck" in text(store) and "# main one" in text(store)


def test_two_keys_change_places(store):
    old = store.read().config.keys
    config = store.move("keys", ("home", 0), ("home", 1), now(store))
    assert (config.keys[0], config.keys[1]) == (old[1], old[0])
    assert "# main one" in text(store)


def test_a_key_moves_to_another_page_and_back(store):
    lamp = store.read().config.keys[0]
    config = store.move("keys", ("home", 0), ("third", 4), now(store))
    assert config.pages["third"].keys == {4: lamp}
    assert 0 not in config.keys
    config = store.move("keys", ("third", 4), ("home", 0), now(store))
    assert config.keys[0] == lamp and config.pages["third"].keys == {}


def test_keys_change_places_between_pages(store):
    old = store.read().config
    config = store.move("keys", ("home", 0), ("second", 5), now(store))
    assert config.pages["second"].keys[5] == old.keys[0]
    assert config.keys[0] == old.pages["second"].keys[5]


def test_moving_the_only_key_of_a_section_leaves_a_good_file(store):
    config = store.move("keys", ("second", 5), ("home", 9), now(store))
    assert config.keys[9].tap["entity"] == "switch.fan"
    assert config.pages["second"].keys == {}


def test_knobs_and_buttons_move_too(store):
    config = store.move("dials", ("home", 0), ("home", 2), now(store))
    assert list(config.dials) == [2]
    config = store.move("buttons", ("home", 0), ("home", 1), now(store))
    assert (config.buttons[0].page, config.buttons[1].page) == ("next", "previous")


def test_moving_to_a_page_where_the_knob_was_inherited_gives_it_its_own(store):
    config = store.move("dials", ("second", 1), ("second", 0), now(store))
    assert list(config.pages["second"].dials) == [0]
    assert list(config.dials) == [0]


def test_only_a_control_of_that_page_can_be_moved(store):
    with pytest.raises(ValueError, match="nothing to move"):
        store.move("keys", ("home", 9), ("home", 10), now(store))
    with pytest.raises(ValueError, match="nothing to move"):
        store.move("dials", ("second", 0), ("second", 2), now(store))


@pytest.mark.parametrize(
    ("source", "target"),
    [(("media", 0), ("home", 5)), (("home", 0), ("media", 0)), (("home", 0), ("home", 13))],
)
def test_back_and_places_that_do_not_exist_are_refused(store, source, target):
    before = text(store)
    with pytest.raises(ValueError):
        store.move("keys", source, target, now(store))
    assert text(store) == before


def test_moving_onto_itself_changes_nothing(store):
    before = text(store)
    store.move("keys", ("home", 0), ("home", 0), now(store))
    assert text(store) == before


def test_a_move_on_an_old_file_is_refused(store):
    with pytest.raises(StaleConfig):
        store.move("keys", ("home", 0), ("home", 5), "0" * 16)


def test_a_copy_is_pasted_as_it_was_when_taken(store):
    clip = store.copy("keys", "home", 1)
    store.save_key(1, KeyForm(entity="light.other"), now(store))
    config = store.paste(clip, "third", 3, now(store))
    pasted = config.pages["third"].keys[3]
    assert (pasted.tap, pasted.hold) == ({"entity": "lock.door", "service": "unlock"}, True)
    assert config.keys[1].tap == {"entity": "light.other"}


def test_pasting_replaces_what_is_there(store):
    config = store.paste(store.copy("keys", "home", 0), "home", 1, now(store))
    assert config.keys[1] == config.keys[0]


def test_an_inherited_knob_is_copied_from_where_it_is_set(store):
    clip = store.copy("dials", "second", 0)
    config = store.paste(clip, "second", 2, now(store))
    assert config.pages["second"].dials[2] == config.dials[0]


def test_copying_nothing_is_refused(store):
    with pytest.raises(ValueError, match="nothing to copy"):
        store.copy("keys", "home", 11)
    with pytest.raises(ValueError):
        store.copy("keys", "media", 0)


def test_a_page_is_duplicated_after_itself(store):
    config, name = store.duplicate_page("second", now(store))
    assert list(config.pages) == ["second", name, "media", "third"]
    assert config.title(name) == "Second copy"
    assert config.pages[name].keys == config.pages["second"].keys
    assert config.pages[name].dials == config.pages["second"].dials
    assert "# more things" in text(store)


def test_a_sub_page_stays_one_when_duplicated(store):
    config, name = store.duplicate_page("media", now(store))
    assert config.is_sub(name)


def test_the_first_page_is_duplicated_with_its_keys(store):
    config, name = store.duplicate_page("home", now(store))
    assert config.title(name) == "Home copy"
    assert config.pages[name].keys == config.keys
    assert config.pages[name].dials == {}  # followed from the first page anyway


def test_duplicating_a_page_with_nothing_in_it(store):
    config, name = store.duplicate_page("third", now(store))
    assert config.pages[name].keys == {}


def test_pages_are_put_in_another_order(store):
    config = store.reorder_page("third", "second", now(store))
    assert list(config.pages) == ["third", "second", "media"]
    config = store.reorder_page("third", None, now(store))
    assert list(config.pages) == ["second", "media", "third"]
    assert BridgeConfig.load(store.path).pages["second"].keys
    assert "# more things\n  second:" in text(store)


def test_the_first_page_stays_first(store):
    with pytest.raises(ValueError, match="first page"):
        store.reorder_page("home", None, now(store))
    with pytest.raises(ValueError, match="first page"):
        store.reorder_page("third", "home", now(store))


def test_putting_a_page_where_it_is_changes_nothing(store):
    before = text(store)
    store.reorder_page("second", "media", now(store))
    store.reorder_page("third", None, now(store))
    assert text(store) == before


def test_the_key_form_writes_hidden_parts_and_order(store):
    form = KeyForm(entity="light.lamp", hide=["label"], order=["label", "icon", "state"])
    config = store.save_key(0, form, now(store))
    assert (config.keys[0].hide, config.keys[0].order) == (("label",), ("label", "icon", "state"))
    config = store.save_key(0, KeyForm(entity="light.lamp"), now(store))
    assert config.keys[0].hide == ("label",)  # not said: left as it is
    form = KeyForm(entity="light.lamp", hide=[], order=["state", "icon", "label"])
    config = store.save_key(0, form, now(store))
    assert "hide" not in text(store) and "order" not in text(store)


def test_a_page_key_keeps_its_parts(store):
    config = store.save_key(2, KeyForm(entity="", page="media", hide=["label"]), now(store))
    assert config.keys[2].hide == ("label",)


@pytest.mark.parametrize(
    "form",
    [
        KeyForm(entity="light.a", hide=["state", "icon", "label"]),
        KeyForm(entity="light.a", hide=["colour"]),
        KeyForm(entity="light.a", order=["icon"]),
    ],
)
def test_wrong_parts_from_the_editor_are_refused(store, form):
    with pytest.raises(ValueError):
        store.save_key(0, form, now(store))


def test_the_window_form_writes_style_and_limits(store):
    values = ValuesForm(
        values=[{"entity": "sensor.power", "min": 0, "max": 3000}], window="", style="arcs"
    )
    config = store.save_window(None, now(store), values=values)
    assert config.style_on("home") == "arcs"
    assert (config.values[0].low, config.values[0].high) == (0, 3000)
    config = store.save_window(None, now(store), "second", ValuesForm(None, "", "bars"))
    assert [config.style_on(page) for page in ("home", "second", "third")] == [
        "arcs",
        "bars",
        "arcs",
    ]
    config = store.save_window(None, now(store), "second", ValuesForm(None, "", ""))
    assert config.style_on("second") == "arcs"
    values = ValuesForm(values=[{"entity": "sensor.power"}], window="", style="")
    config = store.save_window(None, now(store), values=values)
    assert (config.values[0].low, config.style_on("home")) == (None, "numbers")
    assert "values_style" not in text(store) and "min" not in text(store)


def test_a_style_not_said_is_left_as_it_is(store):
    store.save_window(None, now(store), values=ValuesForm(None, "", "big"))
    config = store.save_window(None, now(store), values=ValuesForm(None, "values"))
    assert config.values_style == "big"


@pytest.mark.parametrize(
    "values",
    [
        ValuesForm(None, "", "pie"),
        ValuesForm([{"entity": "sensor.a", "min": "1"}]),
        ValuesForm([{"entity": "sensor.a", "min": 9, "max": 1}]),
        ValuesForm([{"entity": "sensor.a", "max": float("nan")}]),
    ],
)
def test_wrong_styles_and_limits_from_the_editor_are_refused(store, values):
    with pytest.raises(ValueError):
        store.save_window(None, now(store), values=values)
