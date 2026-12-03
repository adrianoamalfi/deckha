"""Work that is done once instead of again: uploads, label fitting, pages not yet shown."""

import io
import random
import string
import zipfile

from PIL import Image

from conftest import wait_until
from deckha.bridge.core import Look
from deckha.hid import protocol
from deckha.renderer import render
from deckha.renderer.render import KeyRenderer
from test_pages import Deck


def retried(files: dict) -> tuple[bytes, int]:
    """The upload as it was first built: the whole archive again for every try."""

    def archive(content: dict) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
            for name, data in content.items():
                out.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED, 1)
        return buffer.getvalue()

    rng, filler = random.Random(0), ""
    for attempt in range(200):
        blob = archive(({"dummy.txt": filler.encode()} if attempt else {}) | files)
        if protocol.is_upload_safe(blob):
            return blob, attempt
        filler += "".join(rng.choices(string.ascii_letters + string.digits, k=1 + attempt % 13))
    raise AssertionError("no safe upload")


def uploads():
    rng = random.Random(7)
    for count in (1, 3, 13):
        for _ in range(6):
            # Many zero bytes, as in real pictures: several tries are then needed.
            yield {
                key: bytes(rng.choice((0, 0x7C, rng.randrange(256))) for _ in range(2500))
                for key in range(count)
            }


def test_uploads_are_byte_for_byte_those_of_the_first_method(monkeypatch):
    most_tries = 0
    for images in uploads():
        seen = {}
        real = protocol._with_filler

        def spy(files, real=real, seen=seen):
            seen.update(files)
            return real(files)

        monkeypatch.setattr(protocol, "_with_filler", spy)
        built = protocol.build_keys_zip(images)
        expected, tries = retried(seen)
        most_tries = max(most_tries, tries)
        assert built == expected
        assert zipfile.ZipFile(io.BytesIO(built)).testzip() is None
    assert most_tries > 3  # the cases do exercise the retries


def test_pictures_are_compressed_once_however_many_tries(monkeypatch):
    archived = []
    real = protocol._zip

    def counting(files):
        archived.extend(name for name in files if name.startswith("icons/"))
        return real(files)

    monkeypatch.setattr(protocol, "_zip", counting)
    for images in uploads():
        archived.clear()
        protocol.build_keys_zip(images)
        assert len(archived) == len(images)


def test_pictures_use_the_quick_compression_without_losing_anything():
    picture = KeyRenderer().render_key(label="Desk", domain="light", view="on", value=40)
    at = picture.index(b"IDAT") + 4
    stream = picture[at : at + 2]
    assert stream[0] == 0x78 and stream[1] >> 6 == 1  # zlib's "fast" family, not the default
    assert Image.open(io.BytesIO(picture)).size == (196, 196)


def test_a_name_is_measured_once(monkeypatch):
    renderer = KeyRenderer()
    track = {"title": "A rather long song title that wraps", "artist": "Someone", "duration": 200}
    first = renderer.render_playing(elapsed=1, **track)
    measured = []
    real = render.ImageFont.FreeTypeFont.getlength

    def counting(self, text, *args, **kwargs):
        measured.append(text)
        return real(self, text, *args, **kwargs)

    monkeypatch.setattr(render.ImageFont.FreeTypeFont, "getlength", counting)
    again = renderer.render_playing(elapsed=1, **track)
    assert again == first
    assert not [text for text in measured if "rather" in text or "Someone" in text]


async def test_other_pages_are_drawn_while_the_deck_is_still(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        bridge = d.bridge

        def prepared() -> bool:
            for page in ("other", "media"):
                for key, binding in bridge.config.keys_on(page).items():
                    if bridge._look(key, binding, page) not in bridge._pictures:
                        return False
            return True

        await wait_until(prepared)
        assert bridge.page == "home"  # preparing does not move the deck
        drawn = []
        real = bridge._rendered

        def counting(look):
            drawn.append(look)
            return real(look)

        bridge._rendered = counting
        d.deck.press_key(2)  # to "other"
        await d.on("other", 4)
        assert not [look for look in drawn if look.label]


async def test_pages_are_still_prepared_once_many_pictures_are_kept(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        bridge = d.bridge
        # A long run: every brightness ever shown has left a picture behind.
        for number in range(200):
            bridge._pictures[Look("neutral", f"old {number}")] = b""
        look = bridge._look(4, bridge.config.keys_on("other")[4], "other")
        bridge._pictures.pop(look, None)
        bridge._dirty.set()
        await wait_until(lambda: look in bridge._pictures)


def test_the_pictures_dropped_are_those_unused_the_longest(tmp_path, fake_ha):
    bridge = Deck(tmp_path, fake_ha).bridge  # not started: nothing else draws
    first, second = Look("neutral", "first"), Look("neutral", "second")
    bridge._render(first)
    bridge._render(second)
    bridge._render(first)
    assert list(bridge._pictures) == [second, first]
