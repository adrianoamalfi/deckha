"""When the screen rests, and which page the automatic rules ask for."""

import pytest

from deckha.bridge.rest import PageFollower, Rest, RestSettings, in_hours

HOUR = 3600


def rest(**settings) -> Rest:
    return Rest(RestSettings(**settings), now=1000)


def test_without_a_touch_the_screen_dims_and_then_goes_off():
    screen = rest(after=300, off_after=600)
    assert screen.stage(1299) == "awake"
    assert screen.stage(1300) == "dim"
    assert screen.stage(1899) == "dim"
    assert screen.stage(1900) == "off"
    screen.touch(1900)
    assert screen.stage(1901) == "awake"


def test_without_a_second_delay_it_stays_dim():
    assert rest(after=300).stage(1000 + 24 * HOUR) == "dim"


def test_with_nothing_to_go_by_it_stays_awake():
    screen = rest(entity="binary_sensor.home")
    assert screen.stage(1000 + 24 * HOUR) == "awake"
    assert screen.seconds_to_change(1000) is None


def test_the_next_change_is_known_in_advance():
    screen = rest(after=300, off_after=600)
    assert screen.seconds_to_change(1000) == 300
    assert screen.seconds_to_change(1400) == 500
    assert screen.seconds_to_change(2000) is None


def test_a_quiet_time_dims_at_once_and_goes_off_later():
    screen = rest(off_after=600, hours=(0, 1))
    screen.set_quiet(True, 1000 + 8 * HOUR)  # idle all day
    assert screen.stage(1000 + 8 * HOUR) == "dim"  # not straight to off
    assert screen.stage(1000 + 8 * HOUR + 600) == "off"


def test_during_a_quiet_time_a_touch_buys_a_minute():
    screen = rest(after=900, hours=(0, 1))
    screen.set_quiet(True, 5000)
    screen.touch(6000)
    assert screen.stage(6059) == "awake"
    assert screen.stage(6060) == "dim"


def test_a_quiet_time_never_lights_up_a_screen_that_is_already_off():
    screen = rest(after=300, off_after=300, hours=(0, 1))
    assert screen.stage(5000) == "off"
    screen.set_quiet(True, 5000)
    assert screen.stage(5000) == "off"


def test_the_end_of_a_quiet_time_wakes_the_screen():
    screen = rest(off_after=60, entity="binary_sensor.home", state="off")
    screen.set_quiet(True, 2000)
    assert screen.stage(9000) == "off"
    screen.set_quiet(False, 9000)
    assert screen.stage(9001) == "awake"


@pytest.mark.parametrize(
    "hours, inside, outside",
    [
        ((23 * 60, 7 * 60), (23 * 60, 0, 6 * 60 + 59), (7 * 60, 12 * 60, 22 * 60 + 59)),
        ((13 * 60, 14 * 60), (13 * 60, 13 * 60 + 30), (14 * 60, 0, 12 * 60 + 59)),
    ],
)
def test_hours_may_run_over_midnight(hours, inside, outside):
    assert all(in_hours(hours, minute) for minute in inside)
    assert not any(in_hours(hours, minute) for minute in outside)


# --- automatic pages ---


def test_a_page_is_shown_and_then_left_again():
    pages = PageFollower()
    pages.ask("music")
    assert pages.due("home", []) == ("music", [])
    assert pages.shown == "music"
    assert pages.due("music", []) is None  # asked once
    pages.ask("music")
    assert pages.due("music", []) is None
    pages.ask(None)
    assert pages.due("music", []) == ("home", [])
    assert pages.shown is None


def test_it_goes_back_to_where_one_was():
    pages = PageFollower()
    pages.ask("music")
    pages.due("lamps", ["home"])
    pages.ask("door")  # another rule takes over
    assert pages.due("music", []) == ("door", [])
    pages.ask(None)
    assert pages.due("door", []) == ("lamps", ["home"])


def test_someone_who_moved_on_is_not_dragged_back():
    pages = PageFollower()
    pages.ask("music")
    pages.due("home", [])
    pages.navigated()
    pages.ask(None)
    assert pages.due("other", []) is None


def test_a_page_one_is_already_on_is_not_left_when_the_rule_ends():
    pages = PageFollower()
    pages.ask("music")
    assert pages.due("music", []) is None
    pages.ask(None)
    assert pages.due("music", []) is None
