"""Rest and automatic pages on the deck, and how they are written in keys.yaml."""

import asyncio

import pytest

from conftest import wait_until
from deckha.bridge.config import HOME
from test_pages import BODY, Deck, configured

TICK = 0.002  # minutes: 120 ms


def body(extra: str) -> str:
    return "brightness: 80\n" + BODY + extra


def settings(**timing):
    return {"rest_grace": 0.15, "use_seconds": 0.15, "wake_seconds": 0.1} | timing


def state(entity: str, value: str) -> dict:
    return {"entity_id": entity, "state": value, "attributes": {}}


# --- the file ---


def test_rest_and_rules_are_read_in_minutes(tmp_path, fake_ha):
    config = configured(
        tmp_path,
        fake_ha,
        body(
            "standby: {after: 5, dim: 10, off_after: 1.5, hours: '23:00-07:30',\n"
            "          when: {entity: binary_sensor.home, state: off}}\n"
            "home_after: 2\n"
            "auto_pages:\n"
            "  - {entity: media_player.room, state: playing, page: media}\n"
            "  - {entity: binary_sensor.door, page: other}\n"
        ),
    )
    rest = config.standby
    assert (rest.after, rest.dim, rest.off_after) == (300, 10, 90)
    assert rest.hours == (23 * 60, 7 * 60 + 30)
    assert (rest.entity, rest.state) == ("binary_sensor.home", "off")  # YAML reads off as false
    assert config.home_after == 120
    assert [(rule.entity, rule.state, rule.page) for rule in config.auto_pages] == [
        ("media_player.room", "playing", "media"),
        ("binary_sensor.door", "on", "other"),
    ]


def test_without_the_new_settings_nothing_changes(tmp_path, fake_ha):
    config = configured(tmp_path, fake_ha, BODY)
    assert config.standby is None and config.home_after is None and config.auto_pages == []


@pytest.mark.parametrize(
    "extra, message",
    [
        ("standby: {after: 0}", "standby.after"),
        ("standby: {after: soon}", "standby.after"),
        ("standby: {after: 1, dim: 101}", "standby.dim"),
        ("standby: {dim: 10}", "standby: give after, hours or when"),
        ("standby: {hours: '7-8'}", "standby.hours"),
        ("standby: {hours: '25:00-07:00'}", "standby.hours"),
        ("standby: {hours: '07:00-07:00'}", "standby.hours"),
        ("standby: {when: {state: on}}", "standby.when.entity"),
        ("standby: {aftr: 1}", "did you mean after"),
        ("home_after: -1", "home_after"),
        ("auto_pages: {}", "auto_pages"),
        ("auto_pages: [{entity: light.desk, page: nowhere}]", r"auto_pages, rule 1.page"),
        ("auto_pages: [{page: media}]", r"auto_pages, rule 1.entity"),
    ],
)
def test_mistakes_are_reported_by_name(tmp_path, fake_ha, extra, message):
    with pytest.raises(ValueError, match=message):
        configured(tmp_path, fake_ha, BODY + extra + "\n")


# --- the screen ---


async def test_the_deck_dims_goes_off_and_wakes_without_acting(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 15, off_after: {TICK * 3}}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        assert d.deck.brightness == 80
        await wait_until(lambda: d.deck.brightness == 15)
        await wait_until(lambda: d.deck.brightness == 0)
        d.deck.press_key(0)  # in the dark: only wakes
        await wait_until(lambda: d.deck.brightness == 80)
        await asyncio.sleep(0.05)
        assert fake_ha.calls == []
        await asyncio.sleep(0.07)  # past the moment after waking
        d.deck.press_key(0)
        await wait_until(lambda: fake_ha.calls)


async def test_a_dimmed_deck_acts_on_the_first_press(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 15}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        await wait_until(lambda: d.deck.brightness == 15)
        d.deck.press_key(0)
        await wait_until(lambda: fake_ha.calls and d.deck.brightness == 80)


@pytest.mark.parametrize("gesture", ["press_button", "press_dial", "rotate_dial", "press_key"])
async def test_no_gesture_acts_in_the_dark(tmp_path, fake_ha, gesture):
    extra = f"standby: {{after: {TICK}, dim: 0}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings(wake_seconds=0.3)) as d:
        await wait_until(lambda: d.deck.brightness == 0)
        arguments = {"rotate_dial": (0, 1), "press_button": (1,), "press_key": (2,)}
        getattr(d.deck, gesture)(*arguments.get(gesture, (0,)))
        getattr(d.deck, gesture)(*arguments.get(gesture, (0,)))  # a knob sends several steps
        await asyncio.sleep(0.1)
        assert d.deck.brightness == 80
        assert fake_ha.calls == [] and d.bridge.page == HOME


async def test_an_entity_keeps_the_deck_at_rest_until_it_changes(tmp_path, fake_ha):
    fake_ha.states["binary_sensor.home"] = state("binary_sensor.home", "on")
    extra = "standby: {dim: 5, when: {entity: binary_sensor.home, state: off}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        assert d.deck.brightness == 80
        await fake_ha.change("binary_sensor.home", "off")
        await wait_until(lambda: d.deck.brightness == 5)
        await fake_ha.change("binary_sensor.home", "unavailable")  # a broken sensor wakes
        await wait_until(lambda: d.deck.brightness == 80)


async def test_losing_home_assistant_wakes_the_deck(tmp_path, fake_ha):
    fake_ha.states["binary_sensor.home"] = state("binary_sensor.home", "off")
    extra = "standby: {dim: 5, when: {entity: binary_sensor.home, state: off}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        await wait_until(lambda: d.deck.brightness == 5)
        await fake_ha.stop()
        await wait_until(lambda: d.deck.brightness == 80)


async def test_hours_are_followed(tmp_path, fake_ha):
    now = [22 * 60]
    extra = "standby: {dim: 5, hours: '23:00-07:00'}\n"
    async with Deck(
        tmp_path, fake_ha, body(extra), **settings(minute_of_day=lambda: now[0], hours_poll=0.05)
    ) as d:
        await asyncio.sleep(0.1)
        assert d.deck.brightness == 80
        now[0] = 23 * 60
        await wait_until(lambda: d.deck.brightness == 5)
        now[0] = 7 * 60
        await wait_until(lambda: d.deck.brightness == 80)


async def test_the_sign_in_code_wakes_the_deck(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 0}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        await wait_until(lambda: d.deck.brightness == 0)
        d.bridge.show_code("123456", 0.5)
        await wait_until(lambda: d.deck.brightness == 80)
        await asyncio.sleep(0.3)
        assert d.deck.brightness == 80  # for as long as the code is there
        await wait_until(lambda: d.deck.brightness == 0)


async def test_removing_the_setting_wakes_the_deck_and_stopping_leaves_it_awake(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 0}}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        await wait_until(lambda: d.deck.brightness == 0)
        d.bridge.apply_config(configured(tmp_path, fake_ha, body("")))
        await wait_until(lambda: d.deck.brightness == 80)
        d.bridge.apply_config(configured(tmp_path, fake_ha, body(extra)))
        await wait_until(lambda: d.deck.brightness == 0)
    assert d.deck.brightness == 80


async def test_without_a_brightness_an_awake_deck_is_at_full(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 5}}\n"
    async with Deck(tmp_path, fake_ha, BODY + extra, **settings()) as d:
        assert d.deck.brightness == 100
        await wait_until(lambda: d.deck.brightness == 5)


# --- pages ---

RULES = "auto_pages:\n  - {entity: media_player.room, state: playing, page: media}\n"


class Playing(Deck):
    """A deck started while music is already playing: it may never show the first page."""

    async def __aenter__(self):
        await self.bridge.start()
        await self.on("media", 0, 1)
        return self


async def test_a_page_appears_with_its_condition_and_leaves_with_it(tmp_path, fake_ha):
    async with Playing(tmp_path, fake_ha, body(RULES), **settings(sub_seconds=0.2)) as d:
        await asyncio.sleep(0.35)
        assert d.bridge.page == "media"  # a sub-page put up by a rule does not time out
        await fake_ha.change("media_player.room", "paused")
        await wait_until(lambda: d.bridge.page == HOME)


async def test_pages_do_not_change_under_the_fingers(tmp_path, fake_ha):
    fake_ha.states["binary_sensor.door"] = state("binary_sensor.door", "off")
    rules = "auto_pages:\n  - {entity: binary_sensor.door, page: other}\n"
    async with Deck(tmp_path, fake_ha, body(rules), **settings(use_seconds=0.3)) as d:
        d.deck.press_key(4)  # empty, but a touch all the same
        await asyncio.sleep(0.02)
        await fake_ha.change("binary_sensor.door", "on")
        await asyncio.sleep(0.15)
        assert d.bridge.page == HOME
        await wait_until(lambda: d.bridge.page == "other")


async def test_who_changes_page_stays_there(tmp_path, fake_ha):
    async with Playing(tmp_path, fake_ha, body(RULES), **settings()) as d:
        d.deck.press_button(1)  # next page
        await wait_until(lambda: d.bridge.page != "media")
        chosen = d.bridge.page
        await fake_ha.change("media_player.room", "paused")
        await asyncio.sleep(0.3)
        assert d.bridge.page == chosen


async def test_home_comes_back_after_a_while(tmp_path, fake_ha):
    extra = f"home_after: {TICK * 2}\n"
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        d.deck.press_key(2)  # to "other"
        await d.on("other", 4)
        await asyncio.sleep(0.15)
        d.deck.press_key(7)  # a touch starts the wait again
        await asyncio.sleep(0.15)
        assert d.bridge.page == "other"
        await wait_until(lambda: d.bridge.page == HOME)


async def test_home_does_not_pull_away_a_page_put_up_by_a_rule(tmp_path, fake_ha):
    extra = RULES + f"home_after: {TICK}\n"
    async with Playing(tmp_path, fake_ha, body(extra), **settings()) as d:
        await asyncio.sleep(0.3)
        assert d.bridge.page == "media"


async def test_a_page_appears_while_the_deck_runs(tmp_path, fake_ha):
    fake_ha.states["binary_sensor.door"] = state("binary_sensor.door", "off")
    rules = "auto_pages:\n  - {entity: binary_sensor.door, page: other}\n"
    async with Deck(tmp_path, fake_ha, body(rules), **settings()) as d:
        await fake_ha.change("binary_sensor.door", "on")
        await d.on("other", 4)
        await fake_ha.change("binary_sensor.door", "off")
        await d.on(HOME, 0, 1, 2)


async def test_a_deck_set_to_dark_still_acts_while_awake(tmp_path, fake_ha):
    config = "brightness: 0\n" + BODY + "standby: {after: 10}\n"
    async with Deck(tmp_path, fake_ha, config, **settings()) as d:
        d.deck.press_key(0)
        await wait_until(lambda: fake_ha.calls)


async def test_home_does_not_pull_away_a_page_a_rule_comes_to_want(tmp_path, fake_ha):
    fake_ha.states["binary_sensor.door"] = state("binary_sensor.door", "off")
    extra = (
        f"home_after: {TICK * 3}\nauto_pages:\n  - {{entity: binary_sensor.door, page: other}}\n"
    )
    async with Deck(tmp_path, fake_ha, body(extra), **settings()) as d:
        d.deck.press_key(2)  # gone to "other" by hand
        await d.on("other", 4)
        await fake_ha.change("binary_sensor.door", "on")
        await asyncio.sleep(0.6)
        assert d.bridge.page == "other"
        await fake_ha.change("binary_sensor.door", "off")  # now the wait for home starts
        await wait_until(lambda: d.bridge.page == HOME)


async def test_changing_the_rules_keeps_the_way_back(tmp_path, fake_ha):
    async with Playing(tmp_path, fake_ha, body(RULES), **settings()) as d:
        more = RULES + "  - {entity: binary_sensor.door, page: other}\n"
        d.bridge.apply_config(configured(tmp_path, fake_ha, body(more)))
        await asyncio.sleep(0.2)
        assert d.bridge.page == "media"
        d.bridge.apply_config(configured(tmp_path, fake_ha, body("")))  # no rules any more
        await wait_until(lambda: d.bridge.page == HOME)
