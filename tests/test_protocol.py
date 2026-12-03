import io
import json
import zipfile

import pytest

from deckha.hid import protocol
from deckha.hid.protocol import Command


def report(command: int, body: bytes) -> bytes:
    """An incoming report as documented: magic, command (BE), length (LE), body."""
    head = b"\x7c\x7c" + command.to_bytes(2, "big") + len(body).to_bytes(4, "little")
    return (head + body).ljust(1024, b"\x00")


def test_packet_layout():
    packet = protocol.build_packet(Command.SET_BRIGHTNESS, b"70")
    assert len(packet) == 1024
    assert packet[:10] == b"\x7c\x7c\x00\x0a\x02\x00\x00\x0070"
    assert set(packet[10:]) == {0}


def test_packet_rejects_oversized_payload():
    with pytest.raises(ValueError):
        protocol.build_packet(Command.SET_BRIGHTNESS, b"x" * 1017)


def test_upload_is_split_with_one_header_and_raw_continuations():
    blob = bytes(range(1, 101)) * 25  # 2500 bytes
    first, *rest = protocol.split_upload(Command.SET_KEYS, blob)

    assert int.from_bytes(first[4:8], "little") == 2500
    assert first[8:] == blob[:1016]
    assert [len(p) for p in rest] == [1024, 1024]
    assert (rest[0] + rest[1])[: 2500 - 1016] == blob[1016:]


@pytest.mark.parametrize("bad", [0x00, 0x7C])
@pytest.mark.parametrize("offset", [1016, 2040])
def test_upload_safety_detects_forbidden_bytes_at_chunk_starts(bad, offset):
    blob = bytearray(b"a" * 3000)
    assert protocol.is_upload_safe(bytes(blob))
    blob[offset] = bad
    assert not protocol.is_upload_safe(bytes(blob))


def test_keys_zip_has_manifest_by_column_and_row():
    blob = protocol.build_keys_zip({0: b"png-a", 7: b"png-b", 13: b"png-wide"})

    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert set(manifest) == {"0_0", "2_1", "3_2"}
        icon = manifest["2_1"]["ViewParam"][0]["Icon"]
        assert archive.read(icon) == b"png-b"
        assert manifest["2_1"]["State"] == 0


def test_keys_zip_is_always_safe_even_for_awkward_content():
    for size in range(900, 1300, 7):
        blob = protocol.build_keys_zip({k: bytes(size) + bytes([k]) * size for k in range(13)})
        assert protocol.is_upload_safe(blob)


def test_keys_zip_rejects_unknown_key():
    with pytest.raises(ValueError):
        protocol.build_keys_zip({14: b"png"})


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ((1, 0, 1, 1), ("key_down", {"key": 0})),
        ((1, 12, 1, 0), ("key_up", {"key": 12})),
        ((1, 13, 1, 1), ("key_down", {"key": 13})),
        ((1, 15, 1, 1), ("button_down", {"button": 0})),
        ((1, 16, 1, 0), ("button_up", {"button": 1})),
        ((1, 17, 2, 1), ("dial_down", {"dial": 0})),
        ((1, 19, 2, 0), ("dial_up", {"dial": 2})),
        ((1, 17, 2, 2), ("dial_rotate", {"dial": 0, "direction": -1, "held": False})),
        ((1, 18, 2, 3), ("dial_rotate", {"dial": 1, "direction": 1, "held": False})),
        ((1, 18, 2, 4), ("dial_rotate", {"dial": 1, "direction": -1, "held": True})),
        ((1, 19, 2, 5), ("dial_rotate", {"dial": 2, "direction": 1, "held": True})),
    ],
)
def test_input_reports_become_events(body, expected):
    assert protocol.parse_report(report(0x0101, bytes(body))) == expected


def test_device_info_report():
    name, data = protocol.parse_report(report(0x0303, b'{"error":0,"fw":"1.2"}'))
    assert (name, data) == ("device_info", {"info": '{"error":0,"fw":"1.2"}'})


@pytest.mark.parametrize(
    "raw",
    [report(0x0101, bytes((1, 14, 1, 1))), report(0x010B, b""), report(0x0101, b"\x01")],
)
def test_unrecognised_reports_are_reported_with_their_bytes(raw):
    name, data = protocol.parse_report(raw)
    assert name == "unknown"
    assert data["report"].startswith("7c7c")


@pytest.mark.parametrize("raw", [b"", b"\x00" * 1024, b"\x7c\x7c"])
def test_noise_is_ignored(raw):
    assert protocol.parse_report(raw) is None


def test_clock_payload():
    assert protocol.clock_payload("09:05:00") == b"203|0|0|09:05:00|0|24H|"


def test_background_mode_payload_carries_every_field():
    # A shorter "2|" makes the firmware draw its statistics over the picture (seen on device).
    assert protocol.background_payload("09:05:00") == b"2|0|0|09:05:00|0"
