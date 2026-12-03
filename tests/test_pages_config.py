"""Pages and sub-pages in keys.yaml."""

import pytest

from deckha.bridge.config import HOME, BridgeConfig

SOURCE = """
keys:
  0_0: {tap: {entity: light.desk}}
  0_1: {page: media}
dials:
  0: {entity: light.desk}
  1: {entity: climate.home}
buttons:
  0: {page: previous}
  1: {page: next}
pages:
  home: {title: Main}
  climate:
    title: Heating
    keys:
      0_0: {tap: {entity: climate.home}, style: gauge}
  media:
    sub: true
    keys:
      0_1: {tap: {entity: media_player.room, service: media_next_track}}
    dials:
      0: {entity: media_player.room}
"""


def load(tmp_path, text) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(text)
    return BridgeConfig.load(path)


def test_pages_and_their_controls(tmp_path):
    config = load(tmp_path, SOURCE)
    assert config.cycle() == [HOME, "climate"]
    assert [config.title(name) for name in (HOME, "climate", "media")] == [
        "Main",
        "Heating",
        "media",
    ]
    assert (config.is_sub(HOME), config.is_sub("media")) == (False, True)
    assert config.keys[1].page == "media"
    assert list(config.keys_on("climate")) == [0]
    media = config.keys_on("media")
    assert sorted(media) == [0, 1]
    assert media[0].page == "back"  # always the first key of a sub-page
    assert config.dials_on("media")[0].rotate == {"entity": "media_player.room"}
    assert config.dials_on("media")[1] is config.dials[1]
    assert config.dials_on("climate") == config.dials
    assert config.buttons_on("media") == config.buttons
    assert config.scope("dials", "media", 0) == "media"
    assert config.scope("dials", "media", 1) == HOME


def test_a_file_without_pages_has_one(tmp_path):
    config = load(tmp_path, "keys:\n  0: {tap: {entity: light.desk}}\n")
    assert config.cycle() == [HOME]
    assert config.keys_on(HOME) == config.keys


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("keys: {0: {page: nowhere}}", "no page named 'nowhere'"),
        ("buttons: {0: {page: nowhere}}", "no page named 'nowhere'"),
        ("keys: {0: {page: next, tap: {entity: light.a}}}", "either tap or page"),
        ("keys: {0: {page: next, hold: true}}", "hold"),
        ("keys: {0: {page: 5}}", "page"),
        ("dials: {0: {page: next}}", "not a known setting"),
        ("pages: {next: {}}", "reserved"),
        ("pages: {'My page': {}}", "lowercase"),
        ("pages: {a: {sub: yes please}}", "sub"),
        ("pages: {a: {title: 5}}", "title"),
        ("pages: {a: {kyes: {}}}", "did you mean keys"),
        ("pages: {home: {keys: {}}}", "only title"),
        ("pages: {a: {sub: true, keys: {0: {tap: {entity: light.a}}}}}", "Back"),
        ("pages: {a: {keys: {13: {}}}}", "does not exist"),
    ],
)
def test_mistakes_are_named(tmp_path, text, says):
    with pytest.raises(ValueError, match=says):
        load(tmp_path, text + "\n")


def test_a_gauge_can_be_previewed():
    binding = BridgeConfig._parse_key("preview", {"tap": {"entity": "light.a"}, "style": "gauge"})
    assert binding.style == "gauge"
