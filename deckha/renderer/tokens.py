"""Colours, sizes and words of the key faces, defined in one place."""

from __future__ import annotations

KEY_SIZE = 196
MARGIN = 12

BG = (14, 16, 19)
TEXT = (245, 247, 250)
DIM = (140, 148, 158)
ON = (255, 186, 52)
INK = (24, 18, 4)  # text and icons on a filled key
PENDING = (92, 172, 255)
ERROR = (255, 99, 90)
MARK = (222, 120, 255)  # what Home Assistant calls attention to
MARK_ARM = 46  # length and width of the brackets on the corners of a marked key
MARK_WIDTH = 9

WORD_SIZE = 28
WORD_MIN_SIZE = 26
LABEL_SIZE = 28
LABEL_MIN_SIZE = 22
ICON_SIZE = 88

WORD_Y = 30
ICON_Y = 94
LABEL_Y = 164

# A key with parts hidden or reordered: they share the height between them
PARTS_TOP = 12
PARTS_BOTTOM = 184
PARTS_LINE = 36  # height of a line of text
PARTS_TWO_LINES = 56
PARTS_ICON_MAX = 112
PARTS_BIG_SIZE = 44  # the state word when there is no icon
GAUGE_PARTS_BOTTOM = 160  # above the bar
GAUGE_PARTS_ICON_MAX = 80

SELECTED = (255, 255, 255)  # the frame of the key that has the knobs
SELECTED_WIDTH = 7  # with the line inside it, clear of the longest label

# Wide window while a key has the knobs: its name, then a column for each knob
KNOBS_TITLE_SIZE = 28
KNOBS_NAME_SIZE = 22
KNOBS_VALUE_SIZE = 40
KNOBS_VALUE_MIN_SIZE = 22
KNOBS_ICON_SIZE = 34
KNOBS_TURNING = (34, 40, 50)  # behind the column of the knob being turned

# Wide window panel, shown while a knob is used
PANEL_NAME_SIZE = 30
PANEL_VALUE_SIZE = 60
PANEL_VALUE_MIN_SIZE = 40
PANEL_ICON_SIZE = 84
CODE_SIZE = 72
OPENS_SIZE = 40  # the chevron on a key that opens a sub-page
HOLD_MARK_SIZE = 30  # the corner of a key that acts only when held
DOT_RADIUS = 11  # something is on behind a key that opens a page
DOT_INSET = 28  # of its centre from the corner, inside the brackets of a marked key
NOTICE_SIZE = 38  # the address of the web editor
NOTICE_MIN_SIZE = 24
TRACK = (48, 54, 62)

# A notice from Home Assistant on the wide window
MESSAGE_TITLE_SIZE = 38
MESSAGE_SIZE = 30
HINT_SIZE = 20

# Wide window views: a track, chosen values, the name of a page
COVER_SIZE = 172
TRACK_TITLE_SIZE = 32
TRACK_TWO_SIZE = 24  # a title too long for one line at this size takes two
TRACK_ARTIST_SIZE = 26
TRACK_TIME_SIZE = 22
SMALL_MIN_SIZE = 22
READING_ICON_SIZE = 46
WEATHER_ICON_SIZE = 92
WEATHER_VALUE_SIZE = 66
WEATHER_CONDITION_SIZE = 32
READING_VALUE_SIZE = 50
READING_VALUE_MIN_SIZE = 22
READING_LABEL_SIZE = 26
ARC_WIDTH = 13
ARC_VALUE_SIZE = 34
ARC_ICON_SIZE = 30
BAR_VALUE_SIZE = 34
BAR_ICON_SIZE = 38
BIG_ARC_WIDTH = 16
BIG_ICON_SIZE = 56
BIG_VALUE_SIZE = 84
BIG_VALUE_MIN_SIZE = 34
BIG_LABEL_SIZE = 32
PAGE_SIZE = 62
PAGE_MIN_SIZE = 30

# Instrument keys (style: gauge): small icon, large value, level bar
GAUGE_ON_BG = (30, 34, 41)
GAUGE_ICON_SIZE = 52
GAUGE_VALUE_SIZE = 46
GAUGE_VALUE_MIN_SIZE = 32
GAUGE_LABEL_SIZE = 26
GAUGE_TAG_SIZE = 24

# Long press: a frame that closes clockwise while the key is held
HOLD_FRAME_WIDTH = 10
HOLD_FRAME_RADIUS = 18
HOLD_ICON_SIZE = 72

# Labels that do not fit one line take two, and the rest of the key makes room
TWO_LINE_SIZE = 24
KEY_TWO_LINES = (26, 82, 68, (141, 170))  # word y, icon y, icon size, label ys
HOLD_TWO_LINES = (80, 60, (130, 158))  # icon y, icon size, label ys
GAUGE_TWO_LINES = (34, 36, 80, (120, 146))  # icon centre, icon size, value y, label ys

# view -> (word and icon colour, label colour, frame colour)
COLOURS = {
    "on": (INK, INK, None),
    "off": (DIM, DIM, None),
    "neutral": (TEXT, TEXT, None),
    "pending": (PENDING, TEXT, PENDING),
    "error": (ERROR, TEXT, ERROR),
    "unavailable": (DIM, DIM, None),
    "missing": (ERROR, TEXT, ERROR),
    "offline": (DIM, DIM, None),
    "starting": (DIM, TEXT, None),
}

_WORDS = {
    "on": "ON",
    "off": "OFF",
    "neutral": "",
    "pending": "WAIT",
    "error": "ERROR",
    "unavailable": "N/A",
    "missing": "NOT FOUND",
    "offline": "OFFLINE",
    "hold": "HOLD",
    "starting": "STARTING",
}
_DOMAIN_WORDS = {
    "cover": ("OPEN", "CLOSED"),
    "lock": ("UNLOCKED", "LOCKED"),
    "alarm_control_panel": ("ARMED", "DISARMED"),
}


def word(domain: str, view: str, value: int | str | None = None) -> str:
    if isinstance(value, str):
        return value
    if view == "on" and value is not None:
        return f"{value}%"
    if view in ("on", "off") and domain in _DOMAIN_WORDS:
        return _DOMAIN_WORDS[domain][view == "off"]
    return _WORDS[view]
