"""The wide window on the deck."""

import asyncio
import io
import logging

from PIL import Image

from conftest import wait_until
from deckha.bridge.config import HOME, BridgeConfig
from deckha.bridge.window import NowPlaying, NowWeather, PageName, Readings
from deckha.hid.layout import WIDE_KEY, WIDE_SIZE
from test_pages import Deck, configured

BODY = """
window:
  player: media_player.room
values:
  - {entity: sensor.indoor, label: Indoor}
keys:
  0: {tap: {entity: light.desk}}
  1: {page: media}
buttons:
  1: {page: next}
dials:
  0: {entity: light.desk}
pages:
  media:
    window: values
    values:
      - entity: sensor.outdoor
  empty: {values: []}
"""
COVER = "/api/media_player_proxy/media_player.room?token=cover-secret&cache=1"


def png(colour="red", size=(300, 300)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def quiet(fake_ha):
    """The player stopped, with two sensors to read."""
    for entity, value in (("sensor.indoor", "21.4"), ("sensor.outdoor", "9")):
        fake_ha.states[entity] = {
            "entity_id": entity,
            "state": value,
            "attributes": {"unit_of_measurement": "°C"},
        }


class Window(Deck):
    def __init__(self, tmp_path, ha, body=BODY, playing=False, **timing):
        quiet(ha)
        super().__init__(tmp_path, ha, body, **{"name_seconds": 0.15} | timing)
        ha.states["media_player.room"] = {
            "entity_id": "media_player.room",
            "state": "playing" if playing else "idle",
            "attributes": {"media_title": "Song", "media_artist": "Band"} if playing else {},
        }
        self.ha = ha

    async def shows(self, kind, **fields):
        def there():
            panel = self.bridge.panel
            if kind is None:
                return panel is None
            return isinstance(panel, kind) and all(
                getattr(panel, name) == value for name, value in fields.items()
            )

        try:
            await wait_until(there)
        except TimeoutError:
            raise AssertionError(f"window shows {self.bridge.panel!r}") from None
        assert (self.deck.window is None) == (kind is None)

    async def player(self, state, **attributes):
        entry = self.ha.states["media_player.room"]
        entry["state"] = state
        entry["attributes"] = attributes
        await self.ha.push(entry)

    def tap_window(self):
        self.deck.press_key(WIDE_KEY)


def values(panel) -> list:
    return [(row.label, row.value) for row in panel.rows]


async def test_without_a_word_about_it_the_window_stays_a_clock(tmp_path, fake_ha):
    body = "keys:\n  0: {tap: {entity: light.desk}}\nbuttons:\n  1: {page: next}\npages:\n  x: {}\n"
    async with Window(tmp_path, fake_ha, body, playing=True) as d:
        d.tap_window()
        d.deck.press_button(1)
        await d.on("x")
        await asyncio.sleep(0.1)
        await d.shows(None)


async def test_pressing_the_window_goes_round_and_skips_what_has_nothing(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        await d.shows(None)
        d.tap_window()
        await d.shows(Readings)
        assert values(d.bridge.panel) == [("Indoor", "21.4°")]
        assert Image.open(io.BytesIO(d.deck.window)).size == WIDE_SIZE
        d.tap_window()
        await d.shows(None)


async def test_a_value_follows_home_assistant(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        d.tap_window()
        await d.shows(Readings)
        await fake_ha.change("sensor.indoor", "unavailable")
        await wait_until(lambda: d.bridge.panel.rows[0].value == "N/A")


async def test_a_new_page_says_its_name_then_shows_the_view_it_prefers(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        await d.shows(PageName, title="media", position=1, count=3)
        await d.shows(Readings)
        assert values(d.bridge.panel) == [("outdoor", "9°")]
        d.deck.press_button(1)  # next: a page without values of its own
        await d.shows(PageName, title="empty")
        await d.shows(None)


async def test_music_takes_the_window_and_gives_it_back(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        d.tap_window()
        await d.shows(Readings)
        await d.player("playing", media_title="Song", media_artist="Band")
        await d.shows(NowPlaying, title="Song", artist="Band", paused=False)
        await d.player("paused", media_title="Song")
        await d.shows(NowPlaying, paused=True)
        await d.player("idle")
        await d.shows(Readings)


async def test_music_already_on_at_start_is_shown_and_can_be_pressed_away(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha, playing=True) as d:
        await d.shows(NowPlaying, title="Song")
        d.tap_window()
        await d.shows(Readings)
        await d.player("playing", media_title="Another")
        await asyncio.sleep(0.1)
        await d.shows(Readings)


async def test_the_progress_of_a_track_moves_by_itself(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        from datetime import UTC, datetime

        await d.player(
            "playing",
            media_title="Song",
            media_duration=300,
            media_position=10,
            media_position_updated_at=datetime.now(UTC).isoformat(),
        )
        await d.shows(NowPlaying, elapsed=10)
        before = d.deck.window
        await d.shows(NowPlaying, elapsed=11)
        assert d.deck.window != before


async def test_the_cover_is_fetched_once_from_home_assistant(tmp_path, fake_ha, caplog):
    caplog.set_level(logging.DEBUG, "deckha")
    fake_ha.picture = png()
    async with Window(tmp_path, fake_ha) as d:
        await d.player("playing", media_title="Song", entity_picture=COVER)
        await wait_until(lambda: getattr(d.bridge.panel, "cover", 0) > 0)
        await d.player("playing", media_title="Song", entity_picture=COVER)
        await asyncio.sleep(0.1)
        assert len(fake_ha.picture_requests) == 1
        pixel = Image.open(io.BytesIO(d.deck.window)).getpixel((20, 20))
        assert pixel[0] > 200 and pixel[1] < 60
    assert "cover-secret" not in caplog.text


async def test_a_cover_that_cannot_be_had_leaves_the_icon(tmp_path, fake_ha, caplog):
    async with Window(tmp_path, fake_ha) as d:
        for number, path in enumerate(
            (
                "/api/media_player_proxy/gone?token=cover-secret",
                "https://example.invalid/cover-secret.jpg",
                "//example.invalid/cover-secret.jpg",
            )
        ):
            await d.player("playing", media_title=f"Song {number}", entity_picture=path)
            await d.shows(NowPlaying, title=f"Song {number}")
            await wait_until(lambda n=number: caplog.text.count("cover picture") > n)
            assert d.bridge.panel.cover == 0
        assert len(fake_ha.picture_requests) == 1  # nothing outside Home Assistant is asked
    assert "cover-secret" not in caplog.text


async def test_a_picture_that_is_not_one_is_refused(tmp_path, fake_ha, caplog):
    fake_ha.picture = b"<html>not a picture</html>"
    async with Window(tmp_path, fake_ha) as d:
        await d.player("playing", media_title="Song", entity_picture=COVER)
        await wait_until(lambda: "Cannot use the cover picture" in caplog.text)
        await d.shows(NowPlaying, cover=0)


async def test_a_knob_takes_the_window_and_pressing_gives_the_view_back(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha, panel_seconds=5) as d:
        d.tap_window()
        await d.shows(Readings)
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: getattr(d.bridge.panel, "domain", "") == "light")
        d.tap_window()
        await d.shows(Readings)


async def test_the_sign_in_code_stays_over_the_view(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        d.tap_window()
        await d.shows(Readings)
        d.bridge.show_code("123456", 5)
        await wait_until(lambda: getattr(d.bridge.panel, "code", "") == "123456")
        d.tap_window()
        await asyncio.sleep(0.05)
        d.bridge.hide_code()
        await d.shows(Readings)  # the press did nothing


async def test_stopping_leaves_the_clock(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha, playing=True) as d:
        await d.shows(NowPlaying)
    assert d.deck.window is None


async def test_a_new_configuration_is_followed(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        changed = BODY.replace("pages:\n", "pages:\n  home: {window: values}\n")
        d.bridge.apply_config(configured(tmp_path, fake_ha, changed))
        await d.shows(Readings)
        d.bridge.apply_config(configured(tmp_path, fake_ha, "keys: {}\n"))
        await d.shows(None)


def test_the_look_of_another_page_can_be_asked_without_going_there(tmp_path, fake_ha):
    from deckha.bridge.core import DeckBridge
    from deckha.hid.fake import FakeDeck

    path = tmp_path / "keys.yaml"
    path.write_text(f"home_assistant: {{url: x}}\n{BODY}")
    bridge = DeckBridge(BridgeConfig.load(path), deck=FakeDeck())
    assert bridge.window_look(HOME) is None  # the clock comes first
    assert bridge.window_look("media").rows[0].status == "offline"
    assert bridge.window_look("nowhere") is None


async def test_another_page_is_shown_as_arriving_there_would(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha, playing=True) as d:
        await d.shows(NowPlaying)
        assert isinstance(d.bridge.window_look("empty"), NowPlaying)  # the music goes along
        assert values(d.bridge.window_look("media")) == [("outdoor", "9°")]
        await d.shows(NowPlaying)  # asking changes nothing


async def test_a_position_without_a_time_does_not_keep_waking_deckha(tmp_path, fake_ha):
    async with Window(tmp_path, fake_ha) as d:
        await d.player("playing", media_title="Song", media_duration=200, media_position=10.999)
        await d.shows(NowPlaying, elapsed=10)
        await asyncio.sleep(0.1)
        assert d.bridge._tick is None


WEATHER_BODY = """
window:
  views: [clock, weather]
  weather: weather.home
keys:
  0: {tap: {entity: light.desk}}
"""


def sunny(ha, state="sunny", **attributes):
    ha.states["weather.home"] = {
        "entity_id": "weather.home",
        "state": state,
        "attributes": {"temperature": 19, "humidity": 55} | attributes,
    }


async def test_the_weather_is_one_of_the_views_and_follows_home_assistant(tmp_path, fake_ha):
    sunny(fake_ha)
    async with Window(tmp_path, fake_ha, WEATHER_BODY) as d:
        await d.shows(None)
        d.tap_window()
        await d.shows(NowWeather, temperature="19°", condition="Sunny", details="55%")
        assert Image.open(io.BytesIO(d.deck.window)).size == WIDE_SIZE
        sunny(fake_ha, "rainy", temperature=9)
        await fake_ha.push(fake_ha.states["weather.home"])
        await d.shows(NowWeather, temperature="9°", condition="Rain")


async def test_the_weather_is_skipped_while_the_entity_has_nothing(tmp_path, fake_ha):
    sunny(fake_ha, "unavailable")
    async with Window(tmp_path, fake_ha, WEATHER_BODY) as d:
        d.tap_window()
        await asyncio.sleep(0.1)
        await d.shows(None)
