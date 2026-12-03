"""Moving between pages on the deck."""

import asyncio

import pytest

from conftest import TOKEN, wait_until
from deckha.bridge.config import HOME, BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck


def configured(tmp_path, ha, body: str) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(f'home_assistant: {{url: "{ha.url}", token: "{TOKEN}"}}\n{body}')
    return BridgeConfig.load(path)


BODY = """
keys:
  0: {tap: {entity: light.desk}}
  1: {page: media}
  2: {page: other}
buttons:
  0: {page: previous}
  1: {page: next}
dials:
  0: {entity: light.desk}
pages:
  other:
    keys:
      4: {tap: {entity: scene.movie}}
  media:
    sub: true
    keys:
      1: {tap: {entity: light.kitchen}}
  third:
    keys: {}
"""


class Deck:
    def __init__(self, tmp_path, ha, body=BODY, **timing) -> None:
        self.deck = FakeDeck()
        ha.states["light.desk"]["attributes"] = {"supported_color_modes": ["brightness"]}
        ha.states["light.kitchen"] = {
            "entity_id": "light.kitchen",
            "state": "off",
            "attributes": {},
        }
        ha.states["media_player.room"] = {
            "entity_id": "media_player.room",
            "state": "playing",
            "attributes": {"volume_level": 0.4},
        }
        timing = {"retry_initial": 0.02, "error_seconds": 0.2, "confirm_timeout": 0.5} | timing
        self.bridge = DeckBridge(configured(tmp_path, ha, body), deck=self.deck, **timing)

    async def __aenter__(self):
        await self.bridge.start()
        await wait_until(lambda: self.bridge.views.get(0) == "off")
        return self

    async def __aexit__(self, *exc):
        await self.bridge.stop()

    async def on(self, page: str, *keys: int) -> None:
        """Wait until the page is drawn, with exactly these keys."""
        try:
            await wait_until(
                lambda: (
                    self.bridge.page == page
                    and self.bridge.ready
                    and sorted(self.bridge.views) == list(keys)
                )
            )
        except TimeoutError:
            state = self.bridge.page, self.bridge.ready, sorted(self.bridge.views)
            raise AssertionError(f"page, ready, keys: {state}") from None


async def test_buttons_go_round_the_pages_and_skip_sub_pages(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        await d.on(HOME, 0, 1, 2)
        for button, page, keys in (
            (1, "other", (4,)),
            (1, "third", ()),
            (1, HOME, (0, 1, 2)),
            (0, "third", ()),
            (0, "other", (4,)),
        ):
            d.deck.press_button(button)
            await d.on(page, *keys)


async def test_a_key_opens_a_sub_page_and_back_returns(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        await d.on("media", 0, 1)
        await wait_until(lambda: d.bridge.views[1] == "off")
        d.deck.press_key(0)  # Back
        await d.on(HOME, 0, 1, 2)
        d.deck.press_key(1)
        await d.on("media", 0, 1)
        d.deck.press_button(1)  # next page also leaves a sub-page
        await d.on(HOME, 0, 1, 2)


async def test_a_key_can_open_any_page(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        d.deck.press_key(2)
        await d.on("other", 4)


async def test_a_sub_page_left_alone_returns_by_itself(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha, sub_seconds=0.3) as d:
        d.deck.press_key(1)
        await d.on("media", 0, 1)
        for _ in range(4):  # every input starts the wait again
            await asyncio.sleep(0.15)
            d.deck.rotate_dial(0, 1)
        assert d.bridge.page == "media"
        await d.on(HOME, 0, 1, 2)


async def test_other_pages_do_not_return_by_themselves(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha, sub_seconds=0.1) as d:
        d.deck.press_button(1)
        await d.on("other", 4)
        await asyncio.sleep(0.3)
        assert d.bridge.page == "other"


async def test_a_key_not_drawn_yet_does_nothing(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        d.deck.press_key(1)  # arrives before the sub-page is on the deck
        await d.on("media", 0, 1)
        await asyncio.sleep(0.1)
        assert fake_ha.calls == []
        d.deck.press_key(1)
        await wait_until(lambda: len(fake_ha.calls) == 1)
        assert fake_ha.calls[0][2]["entity_id"] == "light.kitchen"


async def test_a_command_shows_its_outcome_only_on_its_own_page(tmp_path, fake_ha):
    fake_ha.hold_services = asyncio.Event()
    fake_ha.fail_services = True
    async with Deck(tmp_path, fake_ha, confirm_timeout=2, error_seconds=5) as d:
        d.deck.press_key(0)
        await wait_until(lambda: d.bridge.views[0] == "pending")
        d.deck.press_key(1)
        await d.on("media", 0, 1)
        fake_ha.hold_services.set()
        await asyncio.sleep(0.1)
        assert d.bridge.views == {0: "neutral", 1: "off"}  # no error on Back
        d.deck.press_key(0)
        await d.on(HOME, 0, 1, 2)
        assert d.bridge.views[0] == "error"


async def test_a_long_press_is_dropped_when_the_page_changes(tmp_path, fake_ha):
    body = BODY.replace(
        "0: {tap: {entity: light.desk}}", "0: {tap: {entity: light.desk}, hold: true}"
    )
    async with Deck(tmp_path, fake_ha, body, hold_seconds=0.2) as d:
        d.deck.press_key(0)
        await wait_until(lambda: d.bridge.views[0] == "hold")
        d.deck.press_button(1)
        await d.on("other", 4)
        await asyncio.sleep(0.3)
        assert fake_ha.calls == []


async def test_a_page_can_replace_a_knob(tmp_path, fake_ha):
    body = BODY.replace(
        "    sub: true\n", "    sub: true\n    dials:\n      0: {entity: media_player.room}\n"
    )
    async with Deck(tmp_path, fake_ha, body) as d:
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: len(fake_ha.calls) == 1)
        d.deck.press_key(1)
        await d.on("media", 0, 1)
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: len(fake_ha.calls) == 2)
        assert [call[2]["entity_id"] for call in fake_ha.calls] == [
            "light.desk",
            "media_player.room",
        ]


async def test_risky_actions_stay_protected_on_every_page(tmp_path, fake_ha):
    body = BODY.replace("4: {tap: {entity: scene.movie}}", "4: {tap: {entity: cover.garage}}")
    async with Deck(tmp_path, fake_ha, body) as d:
        d.deck.press_button(1)
        await d.on("other", 4)
        d.deck.press_key(4)
        await wait_until(lambda: d.bridge.views[4] == "error")
        assert fake_ha.calls == []


@pytest.mark.parametrize("kept", [True, False])
async def test_a_changed_file_keeps_the_page_if_it_still_exists(tmp_path, fake_ha, kept):
    async with Deck(tmp_path, fake_ha) as d:
        d.deck.press_button(1)
        await d.on("other", 4)
        body = (
            BODY
            if kept
            else BODY.replace("  2: {page: other}\n", "").replace(
                "  other:\n    keys:\n      4: {tap: {entity: scene.movie}}\n", ""
            )
        )
        d.bridge.apply_config(configured(tmp_path, fake_ha, body))
        if kept:
            await d.on("other", 4)
        else:
            await d.on(HOME, 0, 1)


async def test_a_page_change_is_one_upload(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        uploads = []
        d.deck.update_keys, real = (
            lambda images: (uploads.append(sorted(images)), real(images)),
            (d.deck.update_keys),
        )
        d.deck.press_button(1)
        await d.on("other", 4)
        assert uploads == [[0, 1, 2, 4]]  # the old keys are blanked in the same upload


async def test_a_failed_page_upload_is_tried_again(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        real, failures = d.deck.update_keys, []

        def flaky(images):
            if not failures:
                failures.append(True)
                raise OSError("USB write failed")
            real(images)

        d.deck.update_keys = flaky
        d.deck.press_button(1)
        await d.on("other", 4)
        assert failures


async def test_a_page_seen_before_is_not_drawn_again(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        d.deck.press_button(1)
        await d.on("other", 4)
        d.deck.press_button(0)
        await d.on(HOME, 0, 1, 2)
        # Pages not visited yet are drawn ahead in the background, the media page last: on a slow
        # machine that work may still be going on.
        await wait_until(lambda: any(look.label == "kitchen" for look in d.bridge._pictures))
        drawn = []
        render = d.bridge.renderer.render_key
        d.bridge.renderer.render_key = lambda **look: (drawn.append(look), render(**look))[1]
        d.deck.press_button(1)
        await d.on("other", 4)
        d.deck.press_button(0)
        await d.on(HOME, 0, 1, 2)
        assert not drawn
        d.bridge.apply_config(d.bridge.config)  # icons may be other files now
        assert not d.bridge._pictures


async def test_media_commands_look_like_commands(tmp_path, fake_ha):
    body = BODY.replace(
        "1: {tap: {entity: light.kitchen}}",
        "1: {tap: {entity: media_player.room, service: media_next_track}}",
    )
    async with Deck(tmp_path, fake_ha, body) as d:
        d.deck.press_key(1)
        await d.on("media", 0, 1)
        assert d.bridge.views[1] == "neutral"  # not ON because something is playing
        look = d.bridge._look(1, d.bridge.config.keys_on("media")[1])
        assert (look.label, look.icon) == ("Next", "mdi:skip-next")
        opener = d.bridge._look(1, d.bridge.config.keys_on(HOME)[1], HOME)
        assert (opener.label, opener.opens) == ("media", True)
        d.deck.press_key(1)
        await wait_until(lambda: len(fake_ha.calls) == 1)
        assert fake_ha.calls[0][1] == "media_next_track"
