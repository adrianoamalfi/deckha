"""Orders from Home Assistant automations: what is accepted and what is refused."""

import pytest

from deckha.bridge import commands


def test_a_notice_gets_its_defaults():
    order = commands.parse({"command": "notify", "title": "Washer"})
    assert order == commands.Notify("Washer", "", "", 30.0, False, True)


def test_a_notice_with_everything():
    data = {"command": "notify", "title": " Door ", "message": "Somebody rang", "id": "bell",
            "seconds": 0, "alert": True, "wake": False}  # fmt: skip
    order = commands.parse(data)
    assert order == commands.Notify("Door", "Somebody rang", "bell", 0.0, True, False)


def test_long_texts_are_cut():
    order = commands.parse({"command": "notify", "title": "t" * 500, "message": "m" * 500})
    assert len(order.title) == 60 and len(order.message) == 120


def test_numbers_and_states_given_as_text_are_shown():
    order = commands.parse({"command": "notify", "title": 21.5, "message": 3})
    assert (order.title, order.message) == ("21.5", "3")


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"command": "dismiss"}, commands.Dismiss(None)),
        ({"command": "dismiss", "id": "bell"}, commands.Dismiss("bell")),
        ({"command": "page", "page": "media"}, commands.ShowPage("media", None, False)),
        (
            {"command": "page", "page": "home", "seconds": 5, "wake": True},
            commands.ShowPage("home", 5.0, True),
        ),
        ({"command": "highlight", "key": "1_0"}, commands.Highlight(5, "home", 60.0)),
        (
            {"command": "highlight", "key": 3, "page": "media", "seconds": 0},
            commands.Highlight(3, "media", 0.0),
        ),
        ({"command": "clear"}, commands.Clear(None, None)),
        ({"command": "clear", "key": "0_1"}, commands.Clear(1, "home")),
        ({"command": "clear", "page": "media"}, commands.Clear(None, "media")),
        ({"command": "wake"}, commands.Wake()),
        ({"command": "rest"}, commands.Sleep(0)),
        ({"command": "rest", "level": 10}, commands.Sleep(10)),
    ],
)
def test_orders_are_read(data, expected):
    assert commands.parse(data) == expected


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (None, "event_data"),
        ({}, "command"),
        ({"command": "explode"}, "command"),
        ({"command": "notify"}, "title"),
        ({"command": "notify", "title": "  "}, "title"),
        ({"command": "notify", "title": ["a"]}, "title"),
        ({"command": "notify", "title": "a", "seconds": -1}, "seconds"),
        ({"command": "notify", "title": "a", "seconds": True}, "seconds"),
        ({"command": "notify", "title": "a", "seconds": float("inf")}, "seconds"),
        ({"command": "notify", "title": "a", "wake": "yes"}, "wake"),
        ({"command": "notify", "title": "a", "colour": "red"}, "colour"),
        ({"command": "page"}, "page"),
        ({"command": "page", "page": "media", "seconds": 0}, "seconds"),
        ({"command": "highlight"}, "key"),
        ({"command": "highlight", "key": 13}, "key"),
        ({"command": "highlight", "key": "x_y"}, "key"),
        ({"command": "highlight", "key": True}, "key"),
        ({"command": "rest", "level": 101}, "level"),
        ({"command": "rest", "level": "5"}, "level"),
    ],
)
def test_mistakes_are_named(data, message):
    with pytest.raises(ValueError, match=message):
        commands.parse(data)


def test_a_refusal_does_not_repeat_long_texts():
    with pytest.raises(ValueError) as refusal:
        commands.parse({"command": "x" * 5000})
    assert len(str(refusal.value)) < 200
    with pytest.raises(ValueError) as refusal:
        commands.parse({"command": "wake", "y" * 5000: 1})
    assert len(str(refusal.value)) < 200
