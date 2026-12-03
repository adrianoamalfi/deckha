"""Getting into the web editor takes a code that only somebody near the deck can read."""

import re

import pytest

from deckha.web.auth import Pairing, TooSoon, WrongCode


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pairing(clock):
    return Pairing(clock=clock)


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_the_code_opens_a_session_once(pairing):
    code, seconds = pairing.request()
    assert re.fullmatch(r"\d{6}", code)
    assert seconds == 120
    session = pairing.redeem(code)
    assert pairing.valid(session)
    assert not pairing.valid("made-up")
    assert not pairing.valid(None)
    with pytest.raises(WrongCode):
        pairing.redeem(code)


def test_asking_again_does_not_replace_a_live_code(pairing, clock):
    code, _ = pairing.request()
    clock.now += 50
    assert pairing.request() == (code, 70)


def test_a_code_expires(pairing, clock):
    code, _ = pairing.request()
    clock.now += 121
    with pytest.raises(WrongCode):
        pairing.redeem(code)


def test_five_wrong_tries_burn_the_code_and_make_one_wait(pairing, clock):
    code, _ = pairing.request()
    for _ in range(5):
        with pytest.raises(WrongCode):
            pairing.redeem(wrong(code))
    with pytest.raises(WrongCode):
        pairing.redeem(code)
    with pytest.raises(TooSoon) as wait:
        pairing.request()
    assert wait.value.seconds == 60


def test_the_wait_grows_up_to_a_quarter_of_an_hour(pairing, clock):
    waits = []
    for _ in range(7):
        code, _ = pairing.request()
        for _ in range(5):
            with pytest.raises(WrongCode):
                pairing.redeem(wrong(code))
        with pytest.raises(TooSoon) as wait:
            pairing.request()
        waits.append(wait.value.seconds)
        clock.now += wait.value.seconds
    assert waits == [60, 120, 240, 480, 900, 900, 900]


def test_wrong_tries_add_up_across_codes(pairing, clock):
    for _ in range(2):
        code, _ = pairing.request()
        for _ in range(2):
            with pytest.raises(WrongCode):
                pairing.redeem(wrong(code))
        clock.now += 121
    code, _ = pairing.request()
    with pytest.raises(WrongCode):
        pairing.redeem(wrong(code))
    with pytest.raises(TooSoon):
        pairing.request()


@pytest.mark.parametrize("value", [None, 123456, "", "１２３４５６", "abc"])
def test_odd_input_is_just_a_wrong_code(pairing, value):
    pairing.request()
    with pytest.raises(WrongCode):
        pairing.redeem(value)


def test_sessions_end(pairing, clock):
    first = pairing.redeem(pairing.request()[0])
    second = pairing.redeem(pairing.request()[0])
    pairing.forget(first)
    assert not pairing.valid(first)
    assert pairing.valid(second)
    clock.now += 30 * 24 * 3600 + 1
    assert not pairing.valid(second)
