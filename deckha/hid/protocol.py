"""D200X wire protocol: pure functions, no I/O.

Reverse engineered by redphx/strmdck (D200) and doitian/ulanzi-studio-niri
(D200X); not a vendor specification.

Packet (1024 bytes): 7c 7c | command u16 BE | length u32 LE | 1016 bytes of data.
A key upload is a ZIP: the first packet carries the header and its first 1016
bytes, the following packets are raw 1024-byte slices.
"""

from __future__ import annotations

import io
import json
import random
import string
import struct
import zipfile
from collections.abc import Mapping
from enum import IntEnum

from deckha.hid.layout import key_position

MAGIC = b"\x7c\x7c"
PACKET_SIZE = 1024
HEADER_SIZE = 8
PAYLOAD_SIZE = PACKET_SIZE - HEADER_SIZE
# Firmware defect: a continuation packet must not start with one of these bytes.
_FORBIDDEN_CHUNK_STARTS = (0x00, 0x7C)

# The record that closes a ZIP archive without a comment, and a file offset inside one.
_END = struct.Struct("<4s4H2LH")
_END_SIZE = _END.size
_OFFSET = struct.Struct("<L")


class Command(IntEnum):
    """Every command this project is allowed to send, plus the ones it understands."""

    SET_KEYS = 0x0001
    ENABLE_INPUT = 0x0002  # knobs and plain buttons stay silent without it
    GET_INFO = 0x0003
    SET_CLOCK_WINDOW = 0x0006
    SET_BRIGHTNESS = 0x000A
    UPDATE_KEYS = 0x000D

    IN_INPUT = 0x0101
    IN_INFO = 0x0303


def build_packet(command: Command, payload: bytes = b"", length: int | None = None) -> bytes:
    if len(payload) > PAYLOAD_SIZE:
        raise ValueError(f"Payload of {len(payload)} bytes exceeds {PAYLOAD_SIZE}")
    total = len(payload) if length is None else length
    header = MAGIC + command.to_bytes(2, "big") + total.to_bytes(4, "little")
    return (header + payload).ljust(PACKET_SIZE, b"\x00")


def split_upload(command: Command, blob: bytes) -> list[bytes]:
    packets = [build_packet(command, blob[:PAYLOAD_SIZE], length=len(blob))]
    for offset in range(PAYLOAD_SIZE, len(blob), PACKET_SIZE):
        packets.append(blob[offset : offset + PACKET_SIZE].ljust(PACKET_SIZE, b"\x00"))
    return packets


def is_upload_safe(blob: bytes) -> bool:
    return all(
        blob[offset] not in _FORBIDDEN_CHUNK_STARTS
        for offset in range(PAYLOAD_SIZE, len(blob), PACKET_SIZE)
    )


def build_keys_zip(images: Mapping[int, bytes | None]) -> bytes:
    """ZIP with a manifest and one PNG per key; a key mapped to None is blanked."""
    manifest: dict[str, dict] = {}
    files: dict[str, bytes] = {}
    for key, png in sorted(images.items()):
        view = {}
        if png is not None:
            name = f"icons/{key}-{zipfile.crc32(png):08x}.png"
            files[name] = png
            view["Icon"] = name
        manifest[key_position(key)] = {"State": 0, "ViewParam": [view]}
    files["manifest.json"] = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()

    return _with_filler(files)


def _with_filler(files: Mapping[str, bytes]) -> bytes:
    """The archive of these files, with as long a filler in front as the deck requires."""
    body = _zip(files)
    blob = body
    # A filler file written first shifts every later byte until no chunk starts badly. The
    # files are compressed once: each try only puts another filler in front of them.
    rng = random.Random(0)
    filler = ""
    for attempt in range(200):
        if attempt:
            blob = _joined(_zip({"dummy.txt": filler.encode()}), body)
        if is_upload_safe(blob):
            return blob
        filler += "".join(rng.choices(string.ascii_letters + string.digits, k=1 + attempt % 13))
    raise RuntimeError("Could not build a key upload the deck would accept")


def _joined(first: bytes, second: bytes) -> bytes:
    """Two archives made by _zip as one: the same bytes as writing all their files at once."""
    count_a, size_a, start_a = _END.unpack(first[-_END_SIZE:])[4:7]
    count_b, size_b, start_b = _END.unpack(second[-_END_SIZE:])[4:7]
    directory = bytearray(second[start_b : start_b + size_b])
    at = 0
    for _ in range(count_b):
        # Every entry says where its file begins, which is now further on.
        offset = _OFFSET.unpack_from(directory, at + 42)[0]
        _OFFSET.pack_into(directory, at + 42, offset + start_a)
        at += 46 + sum(struct.unpack_from("<3H", directory, at + 28))
    end = _END.pack(
        b"PK\x05\x06", 0, 0, count_a + count_b, count_a + count_b,
        size_a + size_b, start_a + start_b, 0,
    )  # fmt: skip
    return b"".join(
        (first[:start_a], second[:start_b], first[start_a : start_a + size_a], directory, end)
    )


def _zip(files: Mapping[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for name, content in files.items():
            archive.writestr(zipfile.ZipInfo(name), content, zipfile.ZIP_DEFLATED, 1)
    return buffer.getvalue()


def clock_payload(time: str) -> bytes:
    """Digital clock (mode 203) for the wide window."""
    return f"203|0|0|{time}|0|24H|".encode()


def background_payload(time: str) -> bytes:
    """Mode 2: the wide window shows only the uploaded picture. All fields are required."""
    return f"2|0|0|{time}|0".encode()


def parse_report(raw: bytes) -> tuple[str, dict] | None:
    """Translate an incoming report into (event name, data); None for noise."""
    if len(raw) < HEADER_SIZE or raw[:2] != MAGIC:
        return None
    command = int.from_bytes(raw[2:4], "big")
    length = int.from_bytes(raw[4:8], "little")
    body = raw[HEADER_SIZE : HEADER_SIZE + length]

    if command == Command.IN_INFO:
        return "device_info", {"info": body.split(b"\x00", 1)[0].decode("utf-8", "replace")}
    if command == Command.IN_INPUT and len(body) >= 4:
        event = _parse_input(index=body[1], kind=body[2], value=body[3])
        if event:
            return event
    return "unknown", {"report": raw[: HEADER_SIZE + min(length, 32)].hex()}


# index | kind 1 = keys and buttons | value: 1 press, 0 release
# index | kind 2 = knobs            | value: 0 release, 1 press, 2/3 turn, 4/5 turn while pressed
_BUTTON_INDEXES = {15: 0, 16: 1}
_FIRST_DIAL_INDEX = 17
_TURNS = {2: (-1, False), 3: (1, False), 4: (-1, True), 5: (1, True)}


def _parse_input(index: int, kind: int, value: int) -> tuple[str, dict] | None:
    if kind == 1 and value in (0, 1):
        suffix = "down" if value else "up"
        if index <= 13:
            return f"key_{suffix}", {"key": index}
        if index in _BUTTON_INDEXES:
            return f"button_{suffix}", {"button": _BUTTON_INDEXES[index]}
    if kind == 2 and 0 <= (dial := index - _FIRST_DIAL_INDEX) < 3:
        if value in (0, 1):
            return f"dial_{'down' if value else 'up'}", {"dial": dial}
        if value in _TURNS:
            direction, held = _TURNS[value]
            return "dial_rotate", {"dial": dial, "direction": direction, "held": held}
    return None
