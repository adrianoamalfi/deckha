import io
import json
import queue
import threading
import time
import zipfile

import pytest

from deckha.hid.detect import DeckInterface
from deckha.hid.device import DeckDevice, DeckNotAvailableError
from deckha.hid.protocol import Command

APPROVED = {0x0001, 0x0002, 0x0003, 0x0006, 0x000A, 0x000D}
INTERFACES = [DeckInterface(b"path0", 0, 12, 1, "ulanzi"), DeckInterface(b"kbd", 1, 1, 6, "ulanzi")]


class FakeChannel:
    """Stands in for an opened hidapi handle."""

    def __init__(self, path: bytes) -> None:
        self.path = path
        self.written: list[bytes] = []
        self.incoming: queue.Queue = queue.Queue()
        self.closed = False
        self.fail_writes = False

    def read(self) -> bytes:
        try:
            item = self.incoming.get_nowait()
        except queue.Empty:
            return b""
        if isinstance(item, Exception):
            raise item
        return item

    def write(self, data: bytes) -> int:
        if self.fail_writes:
            return -1
        self.written.append(bytes(data))
        return len(data)

    def close(self) -> None:
        self.closed = True


def make_deck(**kwargs):
    channels: list[FakeChannel] = []

    def opener(path):
        channels.append(FakeChannel(path))
        return channels[-1]

    deck = DeckDevice(find=lambda: INTERFACES, opener=opener, **kwargs)
    return deck, channels


def commands(channel) -> list[int]:
    """Command ids of the packets that carry a header (continuations excluded)."""
    return [int.from_bytes(r[3:5], "big") for r in channel.written if r[1:3] == b"\x7c\x7c"]


def wait_for(predicate) -> None:
    deadline = time.monotonic() + 2
    while not predicate():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def test_open_uses_interface_zero_and_enables_input():
    deck, channels = make_deck()
    deck.open()
    try:
        assert channels[0].path == b"path0"
        assert {0x0002, 0x0003} <= set(commands(channels[0]))
    finally:
        deck.close()
    assert channels[0].closed


def test_every_report_has_report_id_and_full_packet():
    deck, channels = make_deck()
    deck.open()
    deck.set_brightness(150)
    deck.set_key_images({k: bytes([k]) * 3000 for k in range(13)})
    deck.set_key_image(2, b"png")
    deck.close()

    written = channels[0].written
    assert all(len(r) == 1025 and r[0] == 0 for r in written)
    assert set(commands(channels[0])) <= APPROVED
    assert {0x0001, 0x000A, 0x000D} <= set(commands(channels[0]))
    brightness = next(r for r in written if r[3:5] == b"\x00\x0a")
    assert brightness[9:12] == b"100"


def test_only_approved_commands_exist():
    assert {int(c) for c in Command if c < 0x0100} == APPROVED


def test_full_upload_covers_all_keys_and_blanks_the_wide_window():
    deck, channels = make_deck()
    deck.open()
    deck.set_key_images({0: b"png-zero"})
    deck.close()

    reports = channels[0].written
    start = next(i for i, r in enumerate(reports) if r[1:5] == b"\x7c\x7c\x00\x01")
    length = int.from_bytes(reports[start][5:9], "little")
    blob = reports[start][9:]
    i = start + 1
    while len(blob) < length:
        blob += reports[i][1:]
        i += 1
    with zipfile.ZipFile(io.BytesIO(blob[:length])) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert len(manifest) == 14
    assert "Icon" in manifest["3_2"]["ViewParam"][0]


def test_clock_is_refreshed_periodically():
    deck, channels = make_deck(clock_interval=0.02)
    deck.open()
    try:
        wait_for(lambda: commands(channels[0]).count(0x0006) >= 3)
    finally:
        deck.close()


def test_incoming_reports_are_emitted():
    deck, channels = make_deck()
    events = []
    deck.on("key_down", events.append)
    deck.open()
    try:
        head = b"\x7c\x7c\x01\x01\x04\x00\x00\x00\x01\x05\x01\x01"
        channels[0].incoming.put(head.ljust(1024, b"\x00"))
        wait_for(lambda: events)
    finally:
        deck.close()
    assert events == [{"key": 5}]


def test_read_failure_marks_the_deck_disconnected():
    deck, channels = make_deck()
    lost = threading.Event()
    deck.on("disconnected", lambda data: lost.set())
    deck.open()
    channels[0].incoming.put(OSError("unplugged"))
    assert lost.wait(2)
    assert not deck.connected
    deck.close()


def test_write_failure_raises():
    deck, channels = make_deck()
    deck.open()
    try:
        channels[0].fail_writes = True
        with pytest.raises(OSError):
            deck.set_brightness(10)
    finally:
        deck.close()


def test_missing_deck_raises_a_clear_error():
    deck = DeckDevice(find=lambda: [], opener=FakeChannel)
    assert deck.available() is False
    with pytest.raises(DeckNotAvailableError, match="No D200X"):
        deck.open()


def test_open_failure_raises_a_clear_error():
    def opener(path):
        raise OSError("denied")

    deck = DeckDevice(find=lambda: INTERFACES, opener=opener)
    with pytest.raises(DeckNotAvailableError, match="denied"):
        deck.open()


def test_every_incoming_report_is_exposed_raw_for_diagnosis():
    deck, channels = make_deck()
    raw = []
    deck.on("report", raw.append)
    deck.open()
    try:
        channels[0].incoming.put(b"\x01\x02\x03" + bytes(20))
        wait_for(lambda: raw)
    finally:
        deck.close()
    assert raw == [{"length": 23, "head": "010203" + "00" * 13}]


def test_failure_during_open_releases_the_handle():
    channels = []

    def opener(path):
        channels.append(FakeChannel(path))
        channels[0].fail_writes = True
        return channels[0]

    deck = DeckDevice(find=lambda: INTERFACES, opener=opener)
    with pytest.raises(DeckNotAvailableError, match="write failed"):
        deck.open()
    assert channels[0].closed and not deck.connected


def window_modes(channel) -> list[bytes]:
    return [r[9:11] for r in channel.written if r[1:5] == b"\x7c\x7c\x00\x06"]


def test_showing_a_window_picture_switches_to_background_mode_and_back():
    deck, channels = make_deck(clock_interval=0.02)
    deck.open()
    try:
        deck.set_window(b"png")
        written = len(channels[0].written)
        wait_for(lambda: len(window_modes(channels[0])) >= 4)
        assert set(window_modes(channels[0])[-2:]) == {b"2|"}
        assert 0x000D in commands(channels[0])

        deck.set_window(None)
        assert window_modes(channels[0])[-1] == b"20"
        # the old picture is blanked, or it would stay under the clock digits
        assert any(r[1:5] == b"\x7c\x7c\x00\x0d" for r in channels[0].written[written:])
        count = len(window_modes(channels[0]))
        wait_for(lambda: len(window_modes(channels[0])) >= count + 2)
        assert set(window_modes(channels[0])[count:]) == {b"20"}
    finally:
        deck.close()


def test_available_needs_the_protocol_interface():
    keyboard_only = [DeckInterface(b"kbd", 1, 1, 6, "ulanzi")]
    assert DeckDevice(find=lambda: keyboard_only, opener=FakeChannel).available() is False
    assert DeckDevice(find=lambda: INTERFACES, opener=FakeChannel).available() is True
