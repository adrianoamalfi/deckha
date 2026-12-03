import pytest

from deckha.hid import backend
from deckha.hid.detect import find_decks
from deckha.hid.fake import FakeDeck


def test_fake_deck_emits_input_events():
    deck = FakeDeck()
    events = []
    for name in ("key_down", "dial_rotate", "dial_down", "button_down"):
        deck.on(name, lambda data, name=name: events.append((name, data)))
    deck.open()

    deck.press_key(3)
    deck.rotate_dial(1, -1)
    deck.press_dial(2)
    deck.press_button(1)

    assert events == [
        ("key_down", {"key": 3}),
        ("dial_rotate", {"dial": 1, "direction": -1}),
        ("dial_down", {"dial": 2}),
        ("button_down", {"button": 1}),
    ]


def test_fake_deck_refuses_output_when_closed():
    with pytest.raises(RuntimeError):
        FakeDeck().set_key_image(0, b"png")


def test_find_decks_reports_each_hid_interface():
    def enumerate_fn(vendor, product):
        assert (vendor, product) == (0x2207, 0x0019)
        return [
            {"path": b"b", "interface_number": 1, "usage_page": 1, "usage": 6,
             "product_string": "ulanzi"},
            {"path": b"a", "interface_number": 0, "usage_page": 12, "usage": 1,
             "product_string": "ulanzi"},
        ]  # fmt: skip

    found = find_decks(enumerate_fn)

    assert [(d.interface, d.usage_page, d.usage, d.path) for d in found] == [
        (0, 12, 1, b"a"),
        (1, 1, 6, b"b"),
    ]


def test_installed_hid_library_provides_enumerate():
    assert callable(backend.load().enumerate)


@pytest.mark.parametrize(
    ("platform", "module"), [("linux", "hidraw"), ("darwin", "hid"), ("win32", "hid")]
)
def test_linux_uses_the_hidraw_backend(platform, module):
    # The PyPI wheel's `hid` module on Linux uses libusb, which the udev rule does not cover.
    assert backend.load(platform, importer=lambda name: name) == module
