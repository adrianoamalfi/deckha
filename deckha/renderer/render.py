"""Renders the 196x196 key faces.

A key that is on is filled with colour; every other state keeps the dark
background and differs in icon and word, so nothing relies on colour alone.
"""

from __future__ import annotations

import colorsys
import io
import logging
from functools import cache, lru_cache
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from deckha.hid.layout import WIDE_SIZE
from deckha.renderer import icons, tokens

logger = logging.getLogger(__name__)

_TEXT_FONT = icons.ASSETS / "Inter.ttf"
_CENTRE = tokens.KEY_SIZE // 2
_TEXT_WIDTH = tokens.KEY_SIZE - 2 * tokens.MARGIN
_BOLD = 700
_SEMIBOLD = 600
_COVER_SIDES = 4096  # larger pictures are not decoded
_PARTS = ("state", "icon", "label")  # of a key, from the top as usually drawn
_PLAIN = ("on", "off", "neutral")  # views whose word can be hidden: the others warn

_MEASURED = 512  # names whose fitting is remembered: a playing track is redrawn each second


class KeyRenderer:
    def __init__(self, icons_dir: str | Path | None = None) -> None:
        self.icons_dir = Path(icons_dir) if icons_dir else None

    def render_key(
        self,
        label: str = "",
        view: str = "neutral",
        domain: str = "",
        icon: str | None = None,
        value: int | str | None = None,
        opens: bool = False,
        hide: tuple[str, ...] = (),
        order: tuple[str, ...] = (),
        guarded: bool = False,
        marked: bool = False,
        dot: bool = False,
        selected: bool = False,
    ) -> bytes:
        colour, label_colour, frame = tokens.COLOURS[view]
        background = tokens.ON if view == "on" else tokens.BG
        image = Image.new("RGB", (tokens.KEY_SIZE, tokens.KEY_SIZE), background)
        draw = ImageDraw.Draw(image)
        if frame:
            edge = tokens.KEY_SIZE - 4
            draw.rounded_rectangle((3, 3, edge, edge), 16, outline=frame, width=6)

        lines, size = label_lines(label, _TEXT_WIDTH, tokens.LABEL_SIZE, tokens.LABEL_MIN_SIZE)
        if view not in _PLAIN:
            hide = tuple(part for part in hide if part != "state")
        if hide or order:
            word = tokens.word(domain, view, value)
            places = _places(order, hide, len(lines), tokens.PARTS_BOTTOM, tokens.PARTS_ICON_MAX)
            for part, (y, room) in places.items():
                if part == "state":
                    points = tokens.WORD_SIZE if "icon" in places else tokens.PARTS_BIG_SIZE
                    _line(draw, word, (_CENTRE, y), colour, points, tokens.WORD_MIN_SIZE, _BOLD)
                elif part == "icon":
                    self._icon(image, draw, domain, view, icon, colour, y, room)
                else:
                    for text, row in zip(lines, _rows(y, len(lines)), strict=False):
                        _line(draw, text, (_CENTRE, row), label_colour, size, size, _SEMIBOLD)
            below = next(iter(places), "") == "label"  # the marks leave the top to it
            if opens:
                self._chevron(draw, 168 if below else 28)
            if dot:
                self._dot(image, below)
            if selected:
                self._selection(draw, view == "on")
            if guarded:
                self._hold_mark(draw, view == "on")
            if marked:
                self._mark(draw, guarded)
            return _png(image)
        word_y, icon_y, icon_size, rows = (
            tokens.KEY_TWO_LINES
            if len(lines) > 1
            else (tokens.WORD_Y, tokens.ICON_Y, tokens.ICON_SIZE, (tokens.LABEL_Y,))
        )
        _line(draw, tokens.word(domain, view, value), (_CENTRE, word_y), colour,
              tokens.WORD_SIZE, tokens.WORD_MIN_SIZE, _BOLD)  # fmt: skip
        self._icon(image, draw, domain, view, icon, colour, icon_y, icon_size)
        for text, y in zip(lines, rows, strict=False):
            _line(draw, text, (_CENTRE, y), label_colour, size, size, _SEMIBOLD)
        if opens:
            self._chevron(draw, 28)
        if dot:
            self._dot(image, below=False)
        if selected:
            self._selection(draw, view == "on")
        if guarded:
            self._hold_mark(draw, view == "on")
        if marked:
            self._mark(draw, guarded)

        return _png(image)

    def _selection(self, draw, filled: bool) -> None:
        """The frame of the key that has the knobs; lined inside where the key is bright."""
        edge, width = tokens.KEY_SIZE - 3, tokens.SELECTED_WIDTH
        draw.rounded_rectangle((2, 2, edge, edge), 18, outline=tokens.SELECTED, width=width)
        if filled:
            inner = 2 + width
            box = (inner, inner, edge - width, edge - width)
            draw.rounded_rectangle(box, 12, outline=tokens.INK, width=2)

    def _mark(self, draw, guarded: bool) -> None:
        """Corner brackets on a key Home Assistant calls attention to: told by shape too."""
        far, long, thick = tokens.KEY_SIZE - 1, tokens.MARK_ARM, tokens.MARK_WIDTH
        for x, y in ((0, 0), (0, far), (far, far), (far, 0)):
            if guarded and (x, y) == (far, 0):
                continue  # that corner already says: hold
            across = x + long if x == 0 else x - long
            down = y + long if y == 0 else y - long
            for corner in ((across, y + (thick if y == 0 else -thick)),
                           (x + (thick if x == 0 else -thick), down)):  # fmt: skip
                xs, ys = sorted((x, corner[0])), sorted((y, corner[1]))
                draw.rectangle((xs[0], ys[0], xs[1], ys[1]), fill=tokens.MARK)

    def _hold_mark(self, draw, filled: bool) -> None:
        """The corner of a key that acts only when held down."""
        size, side = tokens.KEY_SIZE, tokens.HOLD_MARK_SIZE
        draw.polygon(
            ((size - side, 0), (size, 0), (size, side)),
            fill=tokens.INK if filled else tokens.PENDING,
        )

    def _dot(self, image: Image.Image, below: bool) -> None:
        """Something is on behind this key: told by its being there, not by its colour."""
        scale = 4  # drawn larger and reduced, to be round
        side = 2 * tokens.DOT_RADIUS
        mask = Image.new("L", (side * scale, side * scale))
        ImageDraw.Draw(mask).ellipse((0, 0, side * scale - 1, side * scale - 1), fill=255)
        mask = mask.resize((side, side), Image.LANCZOS)
        left = tokens.DOT_INSET - tokens.DOT_RADIUS
        centre_y = tokens.KEY_SIZE - tokens.DOT_INSET if below else tokens.DOT_INSET
        image.paste(tokens.ON, (left, centre_y - tokens.DOT_RADIUS), mask)

    def _chevron(self, draw, y: int) -> None:
        """The mark of a key that opens a sub-page."""
        draw.text(
            (170, y), icons.glyph("chevron-right"), fill=tokens.DIM,
            font=_icon_font(tokens.OPENS_SIZE), anchor="mm",
        )  # fmt: skip

    def render_hold(self, label: str, fraction: float) -> bytes:
        """A key being held: the frame closes clockwise until the action runs."""
        size = tokens.KEY_SIZE
        box = (5, 5, size - 6, size - 6)
        ring = Image.new("L", (size, size), 0)
        ImageDraw.Draw(ring).rounded_rectangle(
            box, tokens.HOLD_FRAME_RADIUS, outline=255, width=tokens.HOLD_FRAME_WIDTH
        )
        image = Image.new("RGB", (size, size), tokens.BG)
        image.paste(tokens.TRACK, mask=ring)
        if fraction > 0:
            sweep = Image.new("L", (size, size), 0)
            ImageDraw.Draw(sweep).pieslice(
                (-size, -size, 2 * size, 2 * size), -90, -90 + 360 * min(fraction, 1), fill=255
            )
            image.paste(tokens.PENDING, mask=ImageChops.multiply(ring, sweep))
        draw = ImageDraw.Draw(image)
        _line(draw, tokens.word("", "hold"), (_CENTRE, tokens.WORD_Y + 4), tokens.TEXT,
              tokens.WORD_SIZE, tokens.WORD_MIN_SIZE, _BOLD)  # fmt: skip
        room = size - 40  # inside the frame
        lines, text_size = label_lines(label, room, tokens.LABEL_SIZE, tokens.LABEL_MIN_SIZE)
        icon_y, icon_size, rows = (
            tokens.HOLD_TWO_LINES
            if len(lines) > 1
            else (tokens.ICON_Y + 2, tokens.HOLD_ICON_SIZE, (tokens.LABEL_Y,))
        )
        draw.text(
            (_CENTRE, icon_y), icons.glyph(icons.choose("", "hold", None, None)),
            fill=tokens.PENDING, font=_icon_font(icon_size), anchor="mm",
        )  # fmt: skip
        for text, y in zip(lines, rows, strict=False):
            _line(draw, text, (_CENTRE, y), tokens.TEXT, text_size, text_size, _SEMIBOLD, room)
        return _png(image)

    def render_gauge(
        self,
        label: str,
        domain: str,
        value: str,
        fraction: float,
        active: bool,
        status: str = "",
        icon: str | None = None,
        hide: tuple[str, ...] = (),
        order: tuple[str, ...] = (),
        guarded: bool = False,
        marked: bool = False,
        selected: bool = False,
    ) -> bytes:
        """A key that shows a level: brightness, volume, temperature, position."""
        size = tokens.KEY_SIZE
        image = Image.new("RGB", (size, size), tokens.GAUGE_ON_BG if active else tokens.BG)
        draw = ImageDraw.Draw(image)
        colour = tokens.ON if active else tokens.DIM
        if status == "pending":
            colour = tokens.PENDING
            draw.rounded_rectangle((3, 3, size - 4, size - 4), 16, outline=tokens.PENDING, width=6)
        room = size - 32
        lines, text_size = label_lines(label, room, tokens.GAUGE_LABEL_SIZE, tokens.LABEL_MIN_SIZE)
        centre, icon_size, value_y, rows = (
            tokens.GAUGE_TWO_LINES if len(lines) > 1 else (44, tokens.GAUGE_ICON_SIZE, 104, (146,))
        )
        view = "on" if active else "off"
        if domain == "media_player" and not icon:
            icon = "mdi:volume-high" if active else "mdi:volume-off"
        name = icons.choose(domain, view, icon, None)
        if name and not icons.exists(name):
            name = icons.choose(domain, view, None, None)
        tag = tokens.word(domain, "off")
        tagged = not active and value != tag and "state" not in hide
        if hide or order:
            places = _places(
                order, hide, len(lines), tokens.GAUGE_PARTS_BOTTOM, tokens.GAUGE_PARTS_ICON_MAX
            )
            icon_row, value_y = None, None
            for part, (y, room_high) in places.items():
                if part == "icon" and name:
                    icon_row, centre = y, 16 + room_high // 2
                    draw.text(
                        (centre, y), icons.glyph(name), fill=colour,
                        font=_icon_font(room_high), anchor="mm",
                    )  # fmt: skip
                elif part == "state":
                    value_y = y
                elif part == "label":
                    for text, row in zip(lines, _rows(y, len(lines)), strict=False):
                        _line(draw, text, (16, row), tokens.TEXT, text_size, text_size,
                              _SEMIBOLD, room, "lm")  # fmt: skip
            tag_y = icon_row or value_y or 28
            if value_y is not None:
                points = tokens.GAUGE_VALUE_SIZE if "icon" in places else tokens.PANEL_VALUE_SIZE
                narrow = tagged and tag_y == value_y  # the tag takes the end of the line
                _line(draw, value, (16, value_y), colour, points,
                      tokens.GAUGE_VALUE_MIN_SIZE, _BOLD, room - 62 if narrow else room,
                      "lm")  # fmt: skip
            if tagged:
                _line(draw, tag, (180, tag_y), tokens.DIM, tokens.GAUGE_TAG_SIZE,
                      tokens.LABEL_MIN_SIZE, _BOLD, 56, "rm")  # fmt: skip
        else:
            if name:
                draw.text(
                    (centre - 2 if len(lines) < 2 else centre, centre), icons.glyph(name),
                    fill=colour, font=_icon_font(icon_size), anchor="mm",
                )  # fmt: skip
            if tagged:
                _line(draw, tag, (180, centre), tokens.DIM, tokens.GAUGE_TAG_SIZE,
                      tokens.LABEL_MIN_SIZE, _BOLD, 96, "rm")  # fmt: skip
            _line(draw, value, (16, value_y), colour, tokens.GAUGE_VALUE_SIZE,
                  tokens.GAUGE_VALUE_MIN_SIZE, _BOLD, room, "lm")  # fmt: skip
            for text, y in zip(lines, rows, strict=False):
                _line(draw, text, (16, y), tokens.TEXT, text_size, text_size,
                      _SEMIBOLD, room, "lm")  # fmt: skip
        draw.rounded_rectangle((16, 168, size - 16, 182), 7, fill=tokens.TRACK)
        if fraction:
            end = 16 + max(14, round((size - 32) * fraction))
            draw.rounded_rectangle((16, 168, end, 182), 7, fill=colour)
        if guarded:
            self._hold_mark(draw, False)
        if marked:
            self._mark(draw, guarded)
        if selected:
            self._selection(draw, False)
        return _png(image)

    def render_blank(self) -> bytes:
        """A key with nothing on it."""
        return _png(Image.new("RGB", (tokens.KEY_SIZE, tokens.KEY_SIZE), (0, 0, 0)))

    def render_code(self, code: str) -> bytes:
        """The wide window while somebody signs in to the web editor."""
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        centre = WIDE_SIZE[0] // 2
        _line(draw, "Browser code", (centre, 46), tokens.DIM, tokens.PANEL_NAME_SIZE,
              tokens.PANEL_NAME_SIZE, _SEMIBOLD, WIDE_SIZE[0] - 2 * tokens.MARGIN)  # fmt: skip
        half = len(code) // 2
        _line(draw, f"{code[:half]} {code[half:]}", (centre, 124), tokens.ON, tokens.CODE_SIZE,
              tokens.CODE_SIZE, _BOLD, WIDE_SIZE[0] - 2 * tokens.MARGIN)  # fmt: skip
        return _png(image)

    def render_notice(self, title: str, detail: str, failed: bool = False) -> bytes:
        """The wide window while Home Assistant has to be set up from a browser."""
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        centre = WIDE_SIZE[0] // 2
        room = WIDE_SIZE[0] - 2 * tokens.MARGIN
        _line(draw, title, (centre, 60), tokens.ERROR if failed else tokens.DIM,
              tokens.PANEL_NAME_SIZE, tokens.NOTICE_MIN_SIZE, _SEMIBOLD, room)  # fmt: skip
        _line(draw, detail, (centre, 120), tokens.TEXT, tokens.NOTICE_SIZE,
              tokens.NOTICE_MIN_SIZE, _BOLD, room)  # fmt: skip
        return _png(image)

    def render_message(self, title: str, message: str = "", alert: bool = False) -> bytes:
        """The wide window while an automation of Home Assistant has something to say."""
        width, height = WIDE_SIZE
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        accent = tokens.ERROR if alert else tokens.MARK
        draw.rounded_rectangle((2, 2, width - 3, height - 3), 16, outline=accent, width=6)
        room = width - 4 * tokens.MARGIN
        centre = width // 2
        if message:
            _line(draw, title, (centre, 46), accent, tokens.MESSAGE_TITLE_SIZE,
                  tokens.NOTICE_MIN_SIZE, _BOLD, room)  # fmt: skip
            lines, size = label_lines(message, room, tokens.MESSAGE_SIZE, tokens.NOTICE_MIN_SIZE)
            rows, colour, weight = (94, 128) if len(lines) > 1 else (108,), tokens.TEXT, _SEMIBOLD
        else:  # a title alone has the room of both
            lines, size = label_lines(
                title, room, tokens.MESSAGE_TITLE_SIZE, tokens.NOTICE_MIN_SIZE
            )
            rows, colour, weight = (62, 108) if len(lines) > 1 else (86,), accent, _BOLD
        for text, y in zip(lines, rows, strict=False):
            _line(draw, text, (centre, y), colour, size, size, weight, room)
        _line(draw, "Press to close", (centre, 168), tokens.DIM, tokens.HINT_SIZE,
              tokens.HINT_SIZE, _SEMIBOLD, room)  # fmt: skip
        return _png(image)

    def render_panel(
        self,
        label: str,
        domain: str,
        value: str = "",
        fraction: float | None = None,
        active: bool = False,
        status: str = "",
        icon: str | None = None,
    ) -> bytes:
        """The wide window while a knob is used."""
        width, height = WIDE_SIZE
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        colour = tokens.ON if active else tokens.DIM
        if status in ("error", "missing"):
            colour = tokens.ERROR
        elif status in ("offline", "unavailable", "starting"):
            colour = tokens.DIM
        frame = {"pending": tokens.PENDING, "error": tokens.ERROR, "missing": tokens.ERROR}
        if status in frame:
            draw.rounded_rectangle(
                (3, 3, width - 4, height - 4), 16, outline=frame[status], width=6
            )
        if status and status != "pending":
            value, fraction = tokens.word(domain, status), None
        view = status if status and status != "pending" else ("on" if active else "off")
        if domain == "media_player" and view in ("on", "off") and not icon:
            icon = "mdi:volume-high"
        name = icons.choose(domain, view, icon, None)
        if name and icons.exists(name):
            draw.text(
                (62, 66), icons.glyph(name), fill=colour,
                font=_icon_font(tokens.PANEL_ICON_SIZE), anchor="mm",
            )  # fmt: skip
        room = width - 126 - tokens.MARGIN
        _line(draw, label, (126, 42), tokens.TEXT, tokens.PANEL_NAME_SIZE,
              tokens.LABEL_MIN_SIZE, _SEMIBOLD, room, "lm")  # fmt: skip
        _line(draw, value, (126, 98), colour, tokens.PANEL_VALUE_SIZE,
              tokens.PANEL_VALUE_MIN_SIZE, _BOLD, room, "lm")  # fmt: skip
        draw.rounded_rectangle((20, 146, width - 20, 174), 14, fill=tokens.TRACK)
        if fraction:
            end = 20 + max(28, round((width - 40) * fraction))
            draw.rounded_rectangle((20, 146, end, 174), 14, fill=colour)
        return _png(image)

    def render_knobs(
        self,
        title: str,
        domain: str,
        columns: tuple,
        icon: str | None = None,
        status: str = "",
        active: bool = False,
        note: str = "",
    ) -> bytes:
        """The wide window while a key has the knobs: one column for each of them."""
        width, height = WIDE_SIZE
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        name = icons.choose(domain, "on" if active else "off", icon, None)
        left = tokens.MARGIN + 8
        if name and icons.exists(name):
            draw.text(
                (left, 26), icons.glyph(name), fill=tokens.ON if active else tokens.DIM,
                font=_icon_font(tokens.KNOBS_ICON_SIZE), anchor="lm",
            )  # fmt: skip
            left += tokens.KNOBS_ICON_SIZE + 10
        room = width - left - tokens.MARGIN
        suffix = f" · {note}" if note else ""
        if suffix:  # its room is kept: it is the name that gets shortened
            room -= round(_text_font(tokens.KNOBS_TITLE_SIZE, _SEMIBOLD).getlength(suffix))
        text, size = _fitted(
            " ".join(title.split()), tokens.KNOBS_TITLE_SIZE, tokens.LABEL_MIN_SIZE, _SEMIBOLD, room
        )
        font = _text_font(size, _SEMIBOLD)
        draw.text((left, 26), text + suffix, fill=tokens.TEXT, font=font, anchor="lm")
        if status:
            colour = tokens.ERROR if status == "missing" else tokens.DIM
            _line(draw, tokens.word(domain, status), (width // 2, 120), colour,
                  tokens.PANEL_VALUE_SIZE, tokens.PANEL_VALUE_MIN_SIZE, _BOLD)  # fmt: skip
            return _png(image)
        step = (width - 12) // max(1, len(columns))
        for index, column in enumerate(columns):
            self._knob_column(draw, 8 + index * step, step - 6, column, active)
        return _png(image)

    def _knob_column(self, draw, x: int, width: int, column, active: bool) -> None:
        centre, room = x + width // 2, width - 12
        box = (x, 52, x + width, 189)
        frame = {"pending": tokens.PENDING, "error": tokens.ERROR}.get(column.status)
        if column.turning or frame:
            fill = tokens.KNOBS_TURNING if column.turning else None
            outline = frame or tokens.TEXT
            draw.rounded_rectangle(box, 14, fill=fill, outline=outline, width=4)
        if not column.mine:  # the page's: only what it is
            _line(draw, column.name, (centre, 120), tokens.DIM, tokens.KNOBS_NAME_SIZE,
                  18, _SEMIBOLD, room)  # fmt: skip
            return
        bright = column.turning
        _line(draw, column.name, (centre, 76), tokens.TEXT if bright else tokens.DIM,
              tokens.KNOBS_NAME_SIZE, 18, _SEMIBOLD, room)  # fmt: skip
        low, high = x + 14, x + width - 14
        if column.hue is not None and column.status != "error":  # an error is a word
            draw.rounded_rectangle((centre - 32, 98, centre + 32, 138), 10, fill=_hue(column.hue))
            for at in range(low, high):
                draw.line((at, 157, at, 171), fill=_hue(360 * (at - low) / (high - low)))
            mark = low + round((high - low) * column.hue / 360)
            draw.rectangle((mark - 5, 151, mark + 5, 177), outline=tokens.TEXT, width=3)
            return
        word = {"error": "ERROR"}.get(column.status, column.value)
        colour = tokens.TEXT if bright else tokens.DIM
        if column.status == "error":
            colour = tokens.ERROR
        _line(draw, word, (centre, 118), colour, tokens.KNOBS_VALUE_SIZE,
              tokens.KNOBS_VALUE_MIN_SIZE, _BOLD, room)  # fmt: skip
        if column.ask and column.status != "error":  # in place of the bar
            _line(draw, column.ask, (centre, 164), tokens.PENDING, tokens.KNOBS_NAME_SIZE,
                  18, _BOLD, room)  # fmt: skip
        elif column.fraction is not None:
            draw.rounded_rectangle((low, 156, high, 172), 8, fill=tokens.TRACK)
            end = low + max(16, round((high - low) * column.fraction))
            lit = tokens.ON if bright and active else tokens.DIM
            draw.rounded_rectangle((low, 156, end, 172), 8, fill=lit)

    def render_playing(
        self,
        title: str,
        artist: str = "",
        elapsed: int | None = None,
        duration: int | None = None,
        paused: bool = False,
        cover: Image.Image | None = None,
    ) -> bytes:
        """The wide window while the chosen player has a track."""
        width = WIDE_SIZE[0]
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        side = tokens.COVER_SIZE
        if cover:
            # Paused: the cover dims under the pause sign, so it is not colour alone.
            image.paste(Image.eval(cover, lambda level: level // 3) if paused else cover, (12, 12))
        if paused or not cover:
            draw.text(
                (12 + side // 2, 12 + side // 2), icons.glyph("pause" if paused else "music"),
                fill=tokens.TEXT if paused else tokens.ON,
                font=_icon_font(tokens.PANEL_ICON_SIZE), anchor="mm",
            )  # fmt: skip
        left, right = side + 28, width - 16
        room = right - left
        # A long title takes two lines, and the artist moves down.
        lines, points = label_lines(title, room, tokens.TRACK_TITLE_SIZE, tokens.TRACK_TWO_SIZE)
        rows, artist_y = ((32, 64), 100) if len(lines) > 1 else ((46,), 90)
        for text, y in zip(lines, rows, strict=False):
            _line(draw, text, (left, y), tokens.TEXT, points, points, _SEMIBOLD, room, "lm")
        _line(draw, artist, (left, artist_y), tokens.DIM, tokens.TRACK_ARTIST_SIZE,
              tokens.SMALL_MIN_SIZE, _SEMIBOLD, room, "lm")  # fmt: skip
        size = tokens.TRACK_TIME_SIZE
        # Paused: the word takes the left, and the time reached moves to the right.
        if paused:
            _line(draw, "PAUSED", (left, 134), tokens.TEXT, size, size, _BOLD, 120, "lm")
        elif duration:
            _line(draw, _clock(elapsed or 0), (left, 134), tokens.DIM, size, size,
                  _SEMIBOLD, 110, "lm")  # fmt: skip
        if duration:
            shown = _clock(elapsed or 0) if paused else _clock(duration)
            _line(draw, shown, (right, 134), tokens.DIM, size, size, _SEMIBOLD, 110, "rm")
            draw.rounded_rectangle((left, 156, right, 168), 6, fill=tokens.TRACK)
            if elapsed:
                end = left + max(12, round(room * min(elapsed / duration, 1)))
                draw.rounded_rectangle(
                    (left, 156, end, 168), 6, fill=tokens.DIM if paused else tokens.ON
                )
        return _png(image)

    def render_weather(
        self, temperature: str, condition: str, icon: str, details: str = ""
    ) -> bytes:
        """The wide window with the weather: a large reading, its icon, the condition below."""
        width = WIDE_SIZE[0]
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        _symbol(
            draw, icon.removeprefix(icons.PREFIX), (86, 90), tokens.WEATHER_ICON_SIZE, tokens.ON
        )
        left, right = 170, width - 16
        room = right - left
        if temperature:
            _line(draw, temperature, (left, 70), tokens.TEXT, tokens.WEATHER_VALUE_SIZE,
                  tokens.SMALL_MIN_SIZE, _BOLD, room, "lm")  # fmt: skip
        y = 124 if temperature else 90
        _line(draw, condition, (left, y), tokens.TEXT, tokens.WEATHER_CONDITION_SIZE,
              tokens.SMALL_MIN_SIZE, _SEMIBOLD, room, "lm")  # fmt: skip
        if details:
            _line(draw, details, (left, 160), tokens.DIM, tokens.READING_LABEL_SIZE,
                  tokens.SMALL_MIN_SIZE, _SEMIBOLD, room, "lm")  # fmt: skip
        return _png(image)

    def render_values(self, rows: tuple, style: str = "numbers") -> bytes:
        """The wide window with up to three chosen values."""
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        faces = [_value_face(*row) for row in rows]
        if style == "bars":
            self._bars(draw, faces)
        elif style == "big" and faces:
            self._big(draw, faces[0])
        elif style == "arcs":
            self._arcs(draw, faces)
        else:
            self._numbers(draw, faces)
        return _png(image)

    def _numbers(self, draw, faces: list) -> None:
        column = WIDE_SIZE[0] // max(len(faces), 1)
        for number, face in enumerate(faces):
            centre = column // 2 + number * column
            _symbol(draw, face.icon, (centre, 38), tokens.READING_ICON_SIZE, face.colour)
            _line(draw, face.value, (centre, 106), face.text, tokens.READING_VALUE_SIZE,
                  tokens.READING_VALUE_MIN_SIZE, _BOLD, column - 10)  # fmt: skip
            _line(draw, face.label, (centre, 158), tokens.DIM, tokens.READING_LABEL_SIZE,
                  tokens.SMALL_MIN_SIZE, _SEMIBOLD, column - 10)  # fmt: skip

    def _arcs(self, draw, faces: list) -> None:
        column = WIDE_SIZE[0] // 3
        left = (WIDE_SIZE[0] - column * len(faces)) // 2
        for number, face in enumerate(faces):
            centre = left + column // 2 + number * column
            _arc(draw, (centre - 66, 14, centre + 66, 146), face.fraction, tokens.ARC_WIDTH)
            _symbol(draw, face.icon, (centre, 54), tokens.ARC_ICON_SIZE, face.colour)
            _line(draw, face.value, (centre, 94), face.text, tokens.ARC_VALUE_SIZE,
                  tokens.SMALL_MIN_SIZE, _BOLD, 104 if face.fraction is not None
                  else column - 8)  # fmt: skip
            _line(draw, face.label, (centre, 170), tokens.DIM, tokens.READING_LABEL_SIZE,
                  tokens.SMALL_MIN_SIZE, _SEMIBOLD, column - 10)  # fmt: skip

    def _bars(self, draw, faces: list) -> None:
        right = WIDE_SIZE[0] - 16
        top = 12 + (3 - len(faces)) * 30  # fewer rows sit in the middle
        for number, face in enumerate(faces):
            y = top + number * 61
            _symbol(draw, face.icon, (34, y + 24), tokens.BAR_ICON_SIZE, face.colour)
            _line(draw, face.label, (68, y + 16), tokens.DIM, tokens.READING_LABEL_SIZE,
                  tokens.SMALL_MIN_SIZE, _SEMIBOLD, 200, "lm")  # fmt: skip
            _line(draw, face.value, (right, y + 16), face.text, tokens.BAR_VALUE_SIZE,
                  tokens.SMALL_MIN_SIZE, _BOLD, 160, "rm")  # fmt: skip
            if face.fraction is not None:
                draw.rounded_rectangle((68, y + 36, right, y + 48), 6, fill=tokens.TRACK)
                if face.fraction > 0:
                    end = 68 + max(12, round((right - 68) * face.fraction))
                    draw.rounded_rectangle((68, y + 36, end, y + 48), 6, fill=tokens.ON)

    def _big(self, draw, face) -> None:
        _arc(draw, (24, 18, 184, 178), face.fraction, tokens.BIG_ARC_WIDTH)
        _symbol(draw, face.icon, (104, 98), tokens.BIG_ICON_SIZE, face.colour)
        _line(draw, face.value, (322, 80), face.text, tokens.BIG_VALUE_SIZE,
              tokens.BIG_VALUE_MIN_SIZE, _BOLD, 244)  # fmt: skip
        _line(draw, face.label, (322, 150), tokens.DIM, tokens.BIG_LABEL_SIZE,
              tokens.SMALL_MIN_SIZE, _SEMIBOLD, 244)  # fmt: skip

    def render_page_name(self, title: str, position: int | None, count: int) -> bytes:
        """The wide window just after a page change: where you are."""
        width = WIDE_SIZE[0]
        image = Image.new("RGB", WIDE_SIZE, tokens.BG)
        draw = ImageDraw.Draw(image)
        dots = position is not None and 1 < count <= 12
        _line(draw, title, (width // 2, 82 if dots else 98), tokens.TEXT, tokens.PAGE_SIZE,
              tokens.PAGE_MIN_SIZE, _BOLD, width - 40)  # fmt: skip
        if dots:
            for number in range(count):
                x = width // 2 + round((number - (count - 1) / 2) * 34)
                here = number == position
                radius = 9 if here else 6  # the size tells it too
                draw.ellipse(
                    (x - radius, 148 - radius, x + radius, 148 + radius),
                    fill=tokens.ON if here else tokens.TRACK,
                )
        return _png(image)

    def _icon(self, image, draw, domain, view, configured, colour, y, size) -> None:
        name = icons.choose(domain, view, configured, None)
        if name and not icons.exists(name):
            if self._picture(image, name, y, size):
                return
            name = icons.choose(domain, view, None, None)
        if name:
            draw.text(
                (_CENTRE, y), icons.glyph(name), fill=colour,
                font=_icon_font(size), anchor="mm",
            )  # fmt: skip

    def _picture(self, image: Image.Image, reference: str, y: int, side: int) -> bool:
        path = Path(reference)
        if not path.is_absolute() and self.icons_dir:
            path = self.icons_dir / path
        size = (side, side)
        try:
            picture = Image.open(path).convert("RGBA").resize(size, Image.LANCZOS)
        except OSError as error:
            logger.warning("Cannot use icon %s: %s", path, error)
            return False
        corner = (_CENTRE - side // 2, y - side // 2)
        image.paste(picture, corner, picture)
        return True


def _places(
    order: tuple[str, ...], hide: tuple[str, ...], lines: int, bottom: int, largest: int
) -> dict[str, tuple[int, int]]:
    """For each part shown, from the top: the height of its middle, and the room it has.

    Text takes the height of its lines and the icon what is left; without an icon the
    parts share the key evenly.
    """
    shown = [part for part in order or _PARTS if part not in hide and (part != "label" or lines)]
    text = {
        "state": tokens.PARTS_LINE,
        "label": tokens.PARTS_TWO_LINES if lines > 1 else tokens.PARTS_LINE,
    }
    height = bottom - tokens.PARTS_TOP
    top = tokens.PARTS_TOP
    places = {}
    for part in shown:
        if "icon" not in shown:
            room = height // len(shown)
        elif part == "icon":
            room = height - sum(text[other] for other in shown if other != "icon")
        else:
            room = text[part]
        size = min(room - 6, largest) if part == "icon" else room
        places[part] = (top + room // 2, size)
        top += room
    return places


def _rows(middle: int, lines: int) -> tuple[int, ...]:
    """The heights of the lines of a label centred on a height."""
    return (middle - 13, middle + 13) if lines > 1 else (middle,)


class _ValueFace(NamedTuple):
    label: str
    value: str
    icon: str  # the glyph's name, already chosen for the status
    colour: tuple  # of the icon
    text: tuple  # of the value
    fraction: float | None


def _value_face(
    label: str, value: str, icon: str, status: str = "", fraction: float | None = None
) -> _ValueFace:
    failed = status == "missing"
    colour = tokens.ERROR if failed else tokens.DIM if status else tokens.ON
    name = icon.removeprefix(icons.PREFIX)
    if failed:
        name = "help-box-outline"
    elif status == "offline":
        name = "lan-disconnect"
    text = colour if status else tokens.TEXT
    return _ValueFace(label, value, name, colour, text, None if status else fraction)


def _symbol(draw, name: str, position: tuple, size: int, colour: tuple) -> None:
    if icons.exists(name):
        draw.text(position, icons.glyph(name), fill=colour, font=_icon_font(size), anchor="mm")


def _arc(draw, box: tuple, fraction: float | None, width: int) -> None:
    """Three quarters of a ring, filled up to the value. Nothing without a range."""
    if fraction is None:
        return
    draw.arc(box, 135, 405, fill=tokens.TRACK, width=width)
    if fraction > 0:
        draw.arc(box, 135, 135 + max(4, 270 * fraction), fill=tokens.ON, width=width)


def load_cover(data: bytes) -> Image.Image | None:
    """A cover picture cut to the size it is shown at, or None if it cannot be used."""
    try:
        picture = Image.open(io.BytesIO(data))
        if max(picture.size) > _COVER_SIDES:
            raise ValueError("too large")
        picture.draft("RGB", (tokens.COVER_SIZE * 2, tokens.COVER_SIZE * 2))  # quicker for JPEG
        side = (tokens.COVER_SIZE, tokens.COVER_SIZE)
        return ImageOps.fit(picture.convert("RGB"), side, Image.LANCZOS)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        logger.warning("Cannot use the cover picture (%s)", type(error).__name__)
        return None


def _clock(seconds: int) -> str:
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}:{seconds:02}"
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}"


def label_is_cut(text: str, gauge: bool = False) -> bool:
    """Whether a key drops part of this name."""
    room = tokens.KEY_SIZE - 32 if gauge else _TEXT_WIDTH
    size = tokens.GAUGE_LABEL_SIZE if gauge else tokens.LABEL_SIZE
    lines, _ = label_lines(text, room, size, tokens.LABEL_MIN_SIZE)
    return " ".join(lines).count("…") > text.count("…")


def label_lines(text: str, width: int, size: int, smallest: int) -> tuple[list[str], int]:
    """A name as one line if it fits, else as two; and the font size to draw it with."""
    lines, points = _label_lines(text, width, size, smallest)
    return list(lines), points


@lru_cache(maxsize=_MEASURED)
def _label_lines(text: str, width: int, size: int, smallest: int) -> tuple[tuple[str, ...], int]:
    text = " ".join(text.split())  # names come from Home Assistant: may hold line breaks
    if not text:
        return (), size

    def fits(part: str, points: int) -> bool:
        return _text_font(points, _SEMIBOLD).getlength(part) <= width

    for points in range(size, smallest - 1, -1):
        if fits(text, points):
            return (text,), points
    words = text.split()
    if len(words) == 1:
        return (_shortened(text, _text_font(smallest, _SEMIBOLD), width),), smallest
    for points in range(min(size, tokens.TWO_LINE_SIZE), smallest - 1, -1):
        first, rest = words[0], words[1:]
        while len(rest) > 1 and fits(f"{first} {rest[0]}", points):
            first, rest = f"{first} {rest[0]}", rest[1:]
        second = " ".join(rest)
        if fits(first, points) and fits(second, points):
            break
    font = _text_font(points, _SEMIBOLD)
    return (_shortened(first, font, width), _shortened(second, font, width)), points


def _shortened(text: str, font: ImageFont.FreeTypeFont, width: int) -> str:
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _line(
    draw, text, position, colour, size, smallest, weight, width=_TEXT_WIDTH, anchor="mm"
) -> None:
    """One line of text: shrunk down to the smallest size, then shortened."""
    text = " ".join(text.split())  # names come from Home Assistant: may hold line breaks
    if not text:
        return
    text, size = _fitted(text, size, smallest, weight, width)
    draw.text(position, text, fill=colour, font=_text_font(size, weight), anchor=anchor)


@lru_cache(maxsize=_MEASURED)
def _fitted(text: str, size: int, smallest: int, weight: int, width: int) -> tuple[str, int]:
    """The words and the font size with which a line fits its room."""
    font = _text_font(size, weight)
    while font.getlength(text) > width and size > smallest:
        size -= 1
        font = _text_font(size, weight)
    return _shortened(text, font, width), size


def _hue(degrees: float) -> tuple[int, int, int]:
    return tuple(round(part * 255) for part in colorsys.hsv_to_rgb(degrees / 360 % 1, 1, 1))


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    # Level 3 instead of 6: on a Raspberry Pi 3 encoding is 40% quicker for 9% more bytes.
    image.save(buffer, format="PNG", compress_level=3)
    return buffer.getvalue()


@cache
def _text_font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    # The basic layout engine gives the same pixels with or without libraqm.
    font = ImageFont.truetype(str(_TEXT_FONT), size, layout_engine=ImageFont.Layout.BASIC)
    font.set_variation_by_axes([min(32, max(14, size)), weight])
    return font


@cache
def _icon_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(icons.FONT_FILE), size, layout_engine=ImageFont.Layout.BASIC)
