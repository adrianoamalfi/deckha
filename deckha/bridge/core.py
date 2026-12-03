"""Connects D200X controls to Home Assistant entities.

Everything here runs on the asyncio loop. Deck events arrive on the deck's I/O
thread and are handed over to the loop; drawing and uploading run in a worker
thread, one at a time.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

from deckha.bridge import actions, commands, knobs, window
from deckha.bridge.config import HOME, MOVES, BridgeConfig, KeyBinding, WindowValue
from deckha.bridge.rest import QUIET_GRACE, PageFollower, Rest, in_hours
from deckha.ha.client import HAAuthError, HAClient, HAError
from deckha.hid.device import DeckDevice
from deckha.hid.layout import LCD_KEYS, WIDE_KEY
from deckha.hid.transport import DeckTransport
from deckha.renderer import icons, tokens
from deckha.renderer.render import KeyRenderer, load_cover

logger = logging.getLogger(__name__)


class Look(NamedTuple):
    """Everything that decides the picture of a key."""

    view: str
    label: str = ""
    domain: str = ""
    icon: str | None = None
    value: int | None = None
    gauge: tuple[str, float, bool] | None = None  # instrument keys: value, fraction, active
    held: float = 0.0  # share of a long press already done, for the "hold" view
    opens: bool = False  # the key opens a sub-page
    hide: tuple[str, ...] = ()  # parts of the key not shown
    order: tuple[str, ...] = ()
    guarded: bool = False  # acts only when held down
    marked: bool = False  # Home Assistant calls attention to it


class Panel(NamedTuple):
    """Everything that decides the picture in the wide window."""

    label: str
    domain: str
    value: str = ""
    fraction: float | None = None
    active: bool = False
    status: str = ""
    icon: str | None = None


class CodePanel(NamedTuple):
    """The wide window while somebody is signing in to the web editor."""

    code: str


class Notice(NamedTuple):
    """The wide window while Home Assistant still has to be set up in the web editor."""

    title: str
    detail: str
    failed: bool = False


class HANotice(NamedTuple):
    """The wide window while an automation of Home Assistant has something to say."""

    title: str
    message: str = ""
    alert: bool = False


@dataclass(eq=False)
class _Posted:
    order: commands.Notify
    timer: asyncio.TimerHandle | None = None


class _Visit(NamedTuple):
    """A page Home Assistant shows for a while, and where the deck then goes back."""

    page: str
    back: str
    trail: list[str]
    timer: asyncio.TimerHandle


# Everything the wide window can show; None is the deck's own clock.
Shown = (
    Panel | CodePanel | Notice | HANotice | window.NowPlaying | window.Readings
    | window.PageName | None
)  # fmt: skip


@dataclass
class _Knob:
    target: float | None = None  # the level asked for and not yet confirmed
    sending: bool = False
    fixed: bool = False  # turned, but the entity has nothing to adjust
    held: float | None = None  # accepted by a slow-reporting entity, not reported back yet
    expiry: asyncio.TimerHandle | None = None

    def release(self) -> None:
        if self.expiry:
            self.expiry.cancel()
        self.held = self.expiry = None


Control = tuple[str, int, str]  # kind, index and the page whose setting it follows

_HOLD_FRAMES = 4
_REDRAW_SECONDS = 1.0  # after a page that could not be drawn
_STALLED_SECONDS = 20.0  # a deck thread silent this long is stuck, not busy
_PICTURES = 256  # key pictures kept, so that going back to a page is quick
_NOTICES = 5  # kept from Home Assistant; the oldest goes first
# What a key that moves between pages shows unless it has its own.
_MOVE_LOOKS = {
    "next": ("Next", "mdi:chevron-right"),
    "previous": ("Previous", "mdi:chevron-left"),
    "back": ("Back", "mdi:arrow-left"),
}
_SUB_ICON = "mdi:folder-outline"
_PAGE_ICON = "mdi:view-dashboard-outline"


class DeckBridge:
    def __init__(
        self,
        config: BridgeConfig,
        deck: DeckTransport | None = None,
        confirm_timeout: float = 5.0,
        error_seconds: float = 3.0,
        retry_initial: float = 1.0,
        knob_interval: float = 0.15,
        panel_seconds: float = 3.0,
        assume_seconds: float = 40.0,
        hold_seconds: float = 1.0,
        hint_seconds: float = 1.0,
        startup_poll: float = 3.0,
        notice_seconds: float = 5.0,
        sub_seconds: float = 30.0,
        name_seconds: float = 1.5,
        rest_grace: float = QUIET_GRACE,
        use_seconds: float = 10.0,
        wake_seconds: float = 0.5,
        hours_poll: float = 15.0,
        minute_of_day: Callable[[], int] | None = None,
    ) -> None:
        self.config = config
        self.deck = deck if deck is not None else DeckDevice()
        self._ha_timing = {"retry_initial": retry_initial, "startup_poll": startup_poll}
        # Whatever the file holds: unusable settings are found by start(), not here.
        self.ha = HAClient(str(config.ha_url), str(config.ha_token), **self._ha_timing)
        # Where the web editor is found. Without one, a bad connection setting stops DeckHA.
        self.editor_address: Callable[[], str | None] | None = None
        self.problem: str | None = None  # "setup" or "token": the editor has to fix it
        self._notice_seconds = notice_seconds
        self._connecting = asyncio.Lock()
        self.renderer = KeyRenderer(icons_dir=config.directory)
        self._pictures: dict[Look, bytes] = {}
        self.page = HOME
        self.ready = True  # the keys on the deck are those of the page
        self._sub_seconds = sub_seconds
        self._trail: list[str] = []  # where the open sub-pages were opened from
        self._idle: asyncio.TimerHandle | None = None
        self._turns = 0  # page changes so far
        self.views: dict[int, str] = {}
        self.on_fatal: Callable[[Exception], None] | None = None
        self._confirm_timeout = confirm_timeout
        self._error_seconds = error_seconds
        self._knob_interval = knob_interval
        self._panel_seconds = panel_seconds
        self._assume_seconds = assume_seconds
        self._hold_seconds = hold_seconds
        self._hint_seconds = hint_seconds
        self._holds: dict[Control, tuple[asyncio.Task, float, str]] = {}  # task, since, name
        self._progress: dict[Control, float] = {}
        self.panel: Shown = None  # what the wide window shows
        self._rotation = window.Rotation()
        self._rotation.enter(config.window_on(HOME))
        self._name_seconds = name_seconds
        self._announce: window.PageName | None = None  # the page just arrived on
        self._announce_timer: asyncio.TimerHandle | None = None
        self._tick: asyncio.TimerHandle | None = None  # moves a track's progress
        self._cover = None  # the picture of the track, once fetched
        self._cover_path: str | None = None
        self._covers = 0  # pictures fetched so far
        self._code: CodePanel | None = None
        self._code_timer: asyncio.TimerHandle | None = None
        self._render_lock = threading.Lock()  # fonts are shared between threads
        self._knobs: dict[tuple[int, str], _Knob] = {}
        self._used_knob: int | None = None
        self._gesture: float | None = None  # when the last gesture arrived, until it is drawn
        self._panel_timer: asyncio.TimerHandle | None = None
        self._drawn: dict[int, Look] = {}
        self._overrides: dict[Control, tuple[str, object]] = {}
        self._busy: set[Control] = set()
        self._tasks: set[asyncio.Task] = set()
        self._changes: dict[str, int] = {}
        self._state_moved = asyncio.Event()
        self._dirty = asyncio.Event()
        self._painter: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stopping = False
        self.ha_losses = 0  # times Home Assistant was lost since the start
        self._rest_grace = rest_grace
        self._use_seconds = use_seconds  # without a touch this long, a rule may change page
        self._wake_seconds = wake_seconds
        self._hours_poll = hours_poll
        self._minute_of_day = minute_of_day or _minute_of_day
        self._rest: Rest | None = None
        self._rest_timer: asyncio.TimerHandle | None = None
        self._level: int | None = None  # the brightness last sent to the deck
        self._deaf_until = 0.0  # just woken from the dark: what arrives is not acted on
        self._used_at = float("-inf")  # the last gesture
        self._follower = PageFollower()
        self._follow_timer: asyncio.TimerHandle | None = None
        self._home_timer: asyncio.TimerHandle | None = None
        # What automations of Home Assistant have asked for
        self.notices: list[_Posted] = []  # the last is the one on the window
        self.marks: dict[tuple[str, int], asyncio.TimerHandle | None] = {}  # (page, key)
        self._asked_level: int | None = None  # the screen was put to rest by an order
        self._page_order: commands.ShowPage | None = None  # waiting for the deck to be free
        self._visit: _Visit | None = None

    def healthy(self) -> bool:
        """Whether the deck is still being served; what the service watchdog goes by."""
        if self._painter and self._painter.done() and not self._stopping:
            return False  # nothing would draw the deck any more
        return self.deck.silence() < _STALLED_SECONDS

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        info = self.deck.open()
        logger.info("D200X connected: %s", info)
        self._new_rest()
        if self.config.brightness is not None or self._rest:
            self._set_level(self._usual_level())
        await self._draw_all()

        self._painter = asyncio.create_task(self._paint())

        self.deck.on("key_down", self._from_deck(self._unless_asleep(self._key_pressed)))
        self.deck.on("button_down", self._from_deck(self._unless_asleep(self._button_pressed)))
        self.deck.on("dial_down", self._from_deck(self._unless_asleep(self._dial_pressed)))
        self.deck.on("dial_rotate", self._from_deck(self._unless_asleep(self._dial_rotated)))
        for kind, field in (("key", "key"), ("button", "button"), ("dial", "dial")):
            released = self._releaser(kind, field)
            self.deck.on(f"{kind}_up", self._from_deck(released))

        try:
            self.config.require_connection()
        except ValueError as error:
            if self.editor_address is None:
                raise
            self.problem = "setup"
            logger.warning("Waiting for the web editor: %s", error)
        else:
            await self._start_ha()
        if self.editor_address:
            self._spawn(self._refresh_notice())
        self._dirty.set()
        self._rest_check()
        self._rules_check()
        self._touch()
        logger.info("DeckHA bridge running, %d keys configured", len(self.config.keys))

    async def connect(self, url: str, token: str) -> None:
        """Use another Home Assistant connection, without restarting."""
        async with self._connecting:
            await self.ha.stop()
            for control in list(self._holds):
                self._cancel_hold(control, "the connection changed")
            for knob in self._knobs.values():
                knob.release()
            self.config.ha_url, self.config.ha_token = url, token
            self.ha = HAClient(url, token, **self._ha_timing)
            self.problem = None
            self._wake()
            await self._start_ha()
            self._wake()

    async def _start_ha(self) -> None:
        self.ha.on_state_changed(self._state_changed)
        self.ha.on_event(commands.EVENT, self._ordered)
        self.ha.on_connection(self._connection_changed)
        self.ha.on_auth_failure(self._auth_failed)
        try:
            await self.ha.start()
        except HAAuthError as error:
            if self.editor_address is None:
                raise
            self._token_rejected(error)

    def _token_rejected(self, error: HAAuthError) -> None:
        """Keep running and say so. A rejected token is never tried again by itself."""
        self.problem = "token"
        logger.error("%s It can be replaced in the web editor.", error)
        self._rest_check()

    async def _refresh_notice(self) -> None:
        # At boot the network may come after DeckHA: the address is looked up again.
        while True:
            await asyncio.sleep(self._notice_seconds)
            if self.problem:
                self._dirty.set()

    async def stop(self) -> None:
        self._stopping = True
        if self._idle:
            self._idle.cancel()
        self._end_announce()
        if self._tick:
            self._tick.cancel()
        timers = [self._rest_timer, self._follow_timer, self._home_timer, *self.marks.values()]
        for timer in (*timers, *(posted.timer for posted in self.notices)):
            if timer:
                timer.cancel()
        self._end_visit()
        if (self._rest or self._asked_level is not None) and self.deck.connected:
            # The deck keeps its brightness: what stays on it must be readable.
            self._set_level(self._usual_level())
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._holds.clear()
        await self.ha.stop()
        if self._painter:
            self._dirty.set()
            await self._painter
            self._painter = None
            # The deck keeps its pictures: never leave a state that is no longer true.
            self._overrides.clear()
            self.hide_code()
            self.problem = None
            for knob in self._knobs.values():
                knob.release()
            self._knobs.clear()
            self._used_knob = None
            await self._draw_changes()
        if self._panel_timer:
            self._panel_timer.cancel()
        self.deck.close()

    # --- web editor ---

    def apply_config(self, config: BridgeConfig) -> None:
        """Replace the configuration while running; the deck is redrawn to match."""
        old, self.config = self.config, config
        stale: list[str] = ["key", "button"]
        if _dial_settings(config) != _dial_settings(old):
            stale.append("dial")
            for knob in self._knobs.values():
                knob.release()
            self._knobs.clear()
            self._used_knob = None
        for control in [control for control in self._holds if control[0] in stale]:
            self._cancel_hold(control, "the configuration changed")
        for control in [control for control in self._overrides if control[0] in stale]:
            if control not in self._busy:
                self._override(control, None)
        with self._render_lock:
            self.renderer = KeyRenderer(icons_dir=config.directory)
            self._pictures.clear()
        if config.standby != old.standby:
            self._new_rest()
        elif self._rest:
            self._rest.touch(self._loop.time())  # saving is using the deck
        if self._rest or old.standby or config.brightness != old.brightness:
            if config.brightness is not None or self._rest or old.standby:
                self._set_level(self._usual_level())
        self._trail = [name for name in self._trail if name == HOME or name in config.pages]
        if self.page != HOME and self.page not in config.pages:
            self._trail.clear()
            self._show(HOME)
        self._cover = self._cover_path = None
        if self.page in old.pages or self.page == HOME:
            if config.window_on(self.page) != old.window_on(self.page):
                self._rotation.enter(config.window_on(self.page))
        for page, key in list(self.marks):
            if not self._known(page) or key not in config.keys_on(page):
                self._unmark((page, key))
        if self._visit and not self._known(self._visit.page):
            self._end_visit()
        self._asked_level = None  # saving is using the deck
        self._end_announce()
        self._touch()
        self._wake()
        self._rest_check()
        self._rules_check()

    # --- rest and automatic pages ---

    def _new_rest(self) -> None:
        settings = self.config.standby
        self._rest = settings and Rest(settings, self._loop.time(), self._rest_grace)

    def _usual_level(self) -> int:
        return 100 if self.config.brightness is None else int(self.config.brightness)

    def _set_level(self, level: int) -> None:
        if not self.deck.connected:
            return
        try:
            self.deck.set_brightness(level)
        except OSError as error:
            logger.error("Cannot set the brightness: %s", error)
            return
        self._level = level

    def _holds_true(self, entity_id: str, state: str) -> bool:
        """Whether Home Assistant says so now; nothing is true while it cannot say."""
        if not self.ha.online:
            return False
        found = self.ha.get_state(entity_id)
        return bool(found) and found["state"] == state

    def _rest_check(self) -> None:
        """Set the screen to what the time, the hours and Home Assistant ask for."""
        if self._rest_timer:
            self._rest_timer.cancel()
        self._rest_timer = None
        if self._stopping:
            return
        reading = bool(self._code or self.problem)  # something on the deck has to be read
        if reading:
            self._asked_level = None
        rest = self._rest
        level, stage = self._usual_level(), "awake"
        if rest:
            settings, now = rest.settings, self._loop.time()
            quiet = bool(settings.hours) and in_hours(settings.hours, self._minute_of_day())
            if settings.entity:
                quiet = quiet or self._holds_true(settings.entity, settings.state)
            rest.set_quiet(quiet, now)
            if reading:
                rest.touch(now)
            stage = rest.stage(now)
            level = {"awake": level, "dim": settings.dim, "off": 0}[stage]
            waits = [rest.seconds_to_change(now)]
            if settings.hours or reading:
                waits.append(self._hours_poll)
            if waits := [wait for wait in waits if wait is not None]:
                self._rest_timer = self._loop.call_later(min(waits) + 0.01, self._rest_check)
        if self._asked_level is not None:
            level, stage = self._asked_level, "at rest, as asked"
        # A deck whose brightness was never set is left alone until something asks for it.
        told = rest or self._asked_level is not None or self._level is not None
        if told and level != self._level:
            logger.info("Screen: %s", stage)
            self._set_level(level)

    def _wake_screen(self) -> None:
        self._asked_level = None
        if self._rest:
            self._rest.touch(self._loop.time())
        self._rest_check()

    def _unless_asleep(self, handler: Callable[[dict], None]) -> Callable[[dict], None]:
        """Pass a gesture on, unless all it can mean is: wake up."""

        def gesture(data: dict) -> None:
            if self._stopping:
                return
            now = self._loop.time()
            self._used_at = now
            if self._rest or self._asked_level is not None:
                if self._level == 0 and self._usual_level():  # dark because it rests
                    self._deaf_until = now + self._wake_seconds
                self._wake_screen()
            if now < self._deaf_until:
                self._touch()
                return
            handler(data)

        return gesture

    def _rules_check(self) -> None:
        """See which page the rules ask for now."""
        if self._stopping or not self.ha.online or self.ha.starting:
            return  # nothing can be told: pages stay as they are
        wanted = next(
            (r.page for r in self.config.auto_pages if self._holds_true(r.entity, r.state)), None
        )
        self._follower.ask(wanted)
        self._follow()

    def _follow(self) -> None:
        """Change page for an order or a rule, once the deck is not being used."""
        if self._follow_timer:
            self._follow_timer.cancel()
        self._follow_timer = None
        ruled = self._follower.pending and not self._visit  # rules wait for a visit to end
        if self._stopping or not (self._page_order or ruled):
            return
        wait = self._used_at + self._use_seconds - self._loop.time()
        if wait <= 0 and self._in_hand():
            wait = self._use_seconds
        if wait > 0:
            self._follow_timer = self._loop.call_later(wait, self._follow)
            return
        if order := self._page_order:
            self._page_order = None
            self._carry_out(order)
        elif move := self._follower.due(self.page, self._trail):
            page, trail = move
            if self._known(page) and page != self.page:
                self._trail = [name for name in trail if self._known(name)]
                self._show(page)
        self._touch()  # a rule may have taken the page on screen, or let it go

    def _in_hand(self) -> bool:
        """Whether something on the page is in the middle of being used."""
        return bool(self._holds) or any(knob.sending for knob in self._knobs.values())

    def _go_home(self) -> None:
        if self._code or self._in_hand():
            self._touch()
            return
        self._trail.clear()
        self._chosen()
        self._show(HOME)

    def _chosen(self) -> None:
        """The deck goes somewhere else than rules and visits had put it."""
        self._follower.navigated()
        if self._visit:
            self._end_visit()
            self._loop.call_soon(self._follow)

    # --- orders from Home Assistant ---

    def _ordered(self, data: object) -> None:
        if self._stopping:
            return
        try:
            order = commands.parse(data)
            self._obey(order)
        except ValueError as error:
            logger.warning("Order from Home Assistant ignored: %s", error)
            return
        logger.info("Order from Home Assistant: %s", type(order).__name__)

    def _obey(self, order: commands.Order) -> None:
        match order:
            case commands.Notify():
                self._post(order)
            case commands.Dismiss():
                for posted in list(self.notices):
                    if order.id is None or posted.order.id == order.id:
                        self._unpost(posted)
            case commands.ShowPage():
                self._check_page(order.page)
                if order.wake:
                    self._wake_screen()
                self._page_order = order
                self._follow()
            case commands.Highlight():
                self._check_page(order.page)
                if order.key not in self.config.keys_on(order.page):
                    raise ValueError("highlight: there is no key there")
                place = order.page, order.key
                self._unmark(place)
                self.marks[place] = (
                    self._loop.call_later(order.seconds, self._unmark, place)
                    if order.seconds
                    else None
                )
                self._dirty.set()
            case commands.Clear():
                for page, key in list(self.marks):
                    if order.page in (None, page) and order.key in (None, key):
                        self._unmark((page, key))
            case commands.Wake():
                self._wake_screen()
            case commands.Sleep():
                self._asked_level = order.level
                self._rest_check()

    def _check_page(self, name: str) -> None:
        if not self._known(name):
            raise ValueError(f"page: there is no page named {name!r}")

    def _post(self, order: commands.Notify) -> None:
        for posted in list(self.notices):
            if order.id and posted.order.id == order.id:
                self._unpost(posted)  # the new one takes its place
        posted = _Posted(order)
        if order.seconds:
            posted.timer = self._loop.call_later(order.seconds, self._unpost, posted)
        self.notices.append(posted)
        while len(self.notices) > _NOTICES:
            self._unpost(self.notices[0])
        if order.wake:
            self._wake_screen()
        self._dirty.set()

    def _unpost(self, posted: _Posted) -> None:
        if posted.timer:
            posted.timer.cancel()
        if posted in self.notices:
            self.notices.remove(posted)
            self._dirty.set()

    def _posted(self) -> HANotice | None:
        if not self.notices:
            return None
        order = self.notices[-1].order
        return HANotice(order.title, order.message, order.alert)

    def _press_notice(self) -> None:
        if self.panel != self._posted():
            return  # not on the window yet: it has not been read
        posted = self.notices[-1]
        self._unpost(posted)
        self._spawn(self._answer(posted.order, self.ha))

    async def _answer(self, order: commands.Notify, ha: HAClient) -> None:
        data = {"type": "notice_pressed", "id": order.id, "title": order.title}
        try:
            await ha.fire_event(commands.REPLY, data)
        except Exception as error:
            problem = str(error) if isinstance(error, HAError) else type(error).__name__
            logger.warning("Cannot answer Home Assistant (%s)", problem)

    def _unmark(self, place: tuple[str, int]) -> None:
        if place not in self.marks:
            return
        if timer := self.marks.pop(place):
            timer.cancel()
        self._dirty.set()

    def _carry_out(self, order: commands.ShowPage) -> None:
        if not self._known(order.page):
            return  # removed while the order waited
        if order.seconds is None:
            self._end_visit()
            self._follower.navigated()
            self._follower.pending = False
            self._go(order.page, [HOME])
            return
        visit = self._visit
        if visit and visit.page == self.page:
            back, trail = visit.back, visit.trail  # one visit after another
        else:
            back, trail = self.page, list(self._trail)
        self._end_visit()
        timer = self._loop.call_later(order.seconds, self._visit_over)
        self._visit = _Visit(order.page, back, trail, timer)
        self._go(order.page, [back])

    def _go(self, page: str, trail: list[str]) -> None:
        if page != self.page:
            self._trail = trail if self.config.is_sub(page) else []
            self._show(page)

    def _visit_over(self) -> None:
        visit = self._visit
        if visit is None:
            return
        if self._in_hand():
            timer = self._loop.call_later(1.0, self._visit_over)
            self._visit = visit._replace(timer=timer)
            return
        self._visit = None
        if self.page == visit.page and visit.back != visit.page and self._known(visit.back):
            self._trail = [name for name in visit.trail if self._known(name)]
            self._show(visit.back)
        else:
            self._touch()
        self._follow()

    def _end_visit(self) -> None:
        if self._visit:
            self._visit.timer.cancel()
        self._visit = None

    # --- the wide window, as the editor sees it ---

    def window_look(self, page: str = HOME) -> Shown:
        """What the wide window has, or would have on arriving on another page."""
        settings = self.config.window_settings()
        if settings is None or not self._known(page):
            return None
        rotation = self._rotation
        if page != self.page:
            rotation = copy.copy(rotation)
            rotation.enter(self.config.window_on(page))
        view = rotation.current(settings.views, self._available(page))
        return self._view_panel(view, page)

    def window_picture(self, page: str = HOME) -> bytes | None:
        """The picture of window_look; None: the deck's clock."""
        look = self.window_look(page)
        return None if look is None else self._window_png(look)

    def preview(self, binding: KeyBinding, page: str = HOME, held: bool = False) -> bytes:
        """The picture a key with this binding would have now, or while being held."""
        look = self._look(-1, binding, page)
        if held:
            look = Look("hold", look.label, look.domain, held=0.6)
        return self._render(look)

    def level_support(self, binding: KeyBinding, page: str = HOME) -> str:
        """Whether a gauge on this key has a level "now", only "later", or "never"."""
        action = binding.tap
        if binding.page or not action:
            return "never"
        if self._look(-1, replace(binding, style="gauge"), page).gauge:
            return "now"
        domain = actions.domain_of(action["entity"])
        command = action.get("service") in actions.COMMANDS
        if command and not binding.show_state:
            return "never"
        possible = knobs.may_have(domain, self.ha.get_state(action["entity"]))
        return "later" if possible else "never"

    def window_preview(
        self,
        view: str,
        style: str,
        values: tuple[WindowValue, ...],
        player: str,
    ) -> bytes:
        """The wide window with settings that are not saved. ValueError: why there is none."""
        if view == window.VALUES:
            if not values:
                raise ValueError("Choose a value to see it")
            return self._window_png(self._readings(values, style))
        if not player:
            raise ValueError("Choose a media player to see it")
        state = self.ha.get_state(player)
        if not (self.ha.online and window.is_active(state)):
            raise ValueError("Nothing is playing now")
        shown = window.now_playing(state)
        picture = state["attributes"].get("entity_picture")
        known = bool(picture) and picture == self._cover_path and self._cover is not None
        return self._window_png(shown._replace(cover=1 if known else 0))

    def _readings(self, values, style: str) -> window.Readings:
        return window.Readings(
            style=style,
            rows=tuple(
                window.reading(
                    value.entity,
                    self.ha.get_state(value.entity),
                    self.ha.online,
                    self.ha.starting,
                    value.label,
                    value.icon,
                    value.low,
                    value.high,
                )
                for value in values
            ),
        )

    def picture(self, key: int, page: str = HOME) -> bytes | None:
        """The picture of a configured key as it is now."""
        binding = self._binding(page, key)
        return None if binding is None else self._render(self._look(key, binding, page))

    def stamp(self, key: int, page: str = HOME) -> str:
        """Changes whenever the picture of the key does."""
        binding = self._binding(page, key)
        look = None if binding is None else self._look(key, binding, page)
        return format(hash(look) & 0xFFFFFFFF, "08x")

    def _binding(self, page: str, key: int) -> KeyBinding | None:
        if page != HOME and page not in self.config.pages:
            return None
        return self.config.keys_on(page).get(key)

    # --- pages ---

    def _move(self, target: str) -> None:
        """Follow a page: setting."""
        config = self.config
        if target == "back" or (target in MOVES and config.is_sub(self.page)):
            destination = self._trail.pop() if self._trail else HOME
        elif target in MOVES:
            cycle = config.cycle()
            step = 1 if target == "next" else -1
            destination = cycle[(cycle.index(self.page) + step) % len(cycle)]
        else:
            destination = target
            if destination == self.page:
                return
            if not config.is_sub(destination):
                self._trail.clear()
            elif destination in self._trail:
                del self._trail[self._trail.index(destination) :]
            else:
                self._trail.append(self.page)
        if destination != self.page:
            self._chosen()
            self._show(destination)

    def _show(self, page: str) -> None:
        for control in list(self._holds):
            self._cancel_hold(control, "the page changed")
            self._override(control, None)
        index = self._used_knob
        if index is not None:
            before = self.config.scope("dials", self.page, index) if self._known(self.page) else ""
            if before != self.config.scope("dials", page, index):
                self._used_knob = None
        self.page = page
        self.ready = False
        self._turns += 1
        logger.info("Page: %s", page)
        self._rotation.enter(self.config.window_on(page))
        self._announce_page()
        self._touch()
        self._dirty.set()

    def _known(self, page: str) -> bool:
        return page == HOME or page in self.config.pages

    def _touch(self) -> None:
        """An input: pages that go away by themselves wait for their whole time again."""
        for timer in (self._idle, self._home_timer):
            if timer:
                timer.cancel()
        self._idle = self._home_timer = None
        held = self._follower.shown, self._visit and self._visit.page
        if self._stopping or self.page in held:
            return  # pages put up by a rule or by an order leave in their own time
        if self.config.is_sub(self.page):
            self._idle = self._loop.call_later(self._sub_seconds, self._leave)
        if self.config.home_after and self.page != HOME:
            self._home_timer = self._loop.call_later(self.config.home_after, self._go_home)

    def _leave(self) -> None:
        if self._in_hand():
            self._touch()
            return
        destination = self._trail[0] if self._trail else HOME
        self._trail.clear()
        self._chosen()
        self._show(destination)

    # --- the wide window ---

    def _announce_page(self) -> None:
        self._end_announce()
        if self.config.window_settings() is None or self._stopping:
            return
        cycle = self.config.cycle()
        position = cycle.index(self.page) if self.page in cycle else None
        self._announce = window.PageName(self.config.title(self.page), position, len(cycle))
        self._announce_timer = self._loop.call_later(self._name_seconds, self._end_announce)

    def _end_announce(self) -> None:
        if self._announce_timer:
            self._announce_timer.cancel()
        self._announce = self._announce_timer = None
        self._dirty.set()

    def _window_pressed(self) -> None:
        index = self._used_knob
        knob = index is not None and self.config.dials_on(self.page).get(index)
        if self.notices and not (knob or self._code or self._notice()):
            self._press_notice()
            return
        settings = self.config.window_settings()
        if settings is None:
            return
        if index is not None and self.config.dials_on(self.page).get(index):
            self._used_knob = None  # done with the knob: back to the view
        elif self._code or self._notice():
            return
        else:
            self._end_announce()
            self._follow_player()
            available = self._available(self.page)
            self._rotation.press(settings.views, available)
            logger.info("Window: %s", self._rotation.current(settings.views, available))
        self._dirty.set()

    def _player(self) -> dict | None:
        settings = self.config.window_settings()
        if settings is None or not settings.player:
            return None
        return self.ha.get_state(settings.player)

    def _follow_player(self) -> None:
        """Notice music starting and stopping. Being offline says nothing about it."""
        state = self._player()
        if self.ha.online and not (state is None and self.ha.starting):
            self._rotation.follow(window.is_active(state))

    def _available(self, page: str) -> Callable[[str], bool]:
        def available(view: str) -> bool:
            if view == window.PLAYING:
                return self.ha.online and window.is_active(self._player())
            if view == window.VALUES:
                return bool(self.config.values_on(page))
            return True

        return available

    def _view_panel(self, view: str, page: str) -> Shown:
        if view == window.PLAYING:
            state = self._player()
            shown = window.now_playing(state)
            return shown._replace(cover=self._want_cover(state["attributes"].get("entity_picture")))
        if view == window.VALUES:
            return self._readings(self.config.values_on(page), self.config.style_on(page))
        return None

    def _want_cover(self, path: object) -> int:
        """Fetch the picture of the track on the side; 0 until it is there."""
        path = path if isinstance(path, str) and path else None
        if path != self._cover_path:
            self._cover_path, self._cover = path, None
            if path:
                self._spawn(self._fetch_cover(path, self.ha))
        return self._covers if self._cover else 0

    async def _fetch_cover(self, path: str, ha: HAClient) -> None:
        try:
            data = await ha.fetch_picture(path)
            picture = await asyncio.to_thread(load_cover, data)
        except Exception as error:
            # The address may hold secrets of its own: only say what kind of trouble.
            problem = str(error) if isinstance(error, HAError) else type(error).__name__
            logger.warning("Cannot fetch the cover picture (%s)", problem)
            return
        if picture and path == self._cover_path and ha is self.ha:
            self._cover = picture
            self._covers += 1
            self._dirty.set()

    def _schedule_tick(self, shown: Shown) -> None:
        if self._tick:
            self._tick.cancel()
            self._tick = None
        if self._stopping or not isinstance(shown, window.NowPlaying) or shown.paused:
            return
        state = self._player()
        if state and shown.elapsed is not None and shown.elapsed < shown.duration:
            if not state.get("attributes", {}).get("media_position_updated_at"):
                return  # the player's own reports are all that moves it
            wait = window.seconds_to_next(state) + 0.02
            self._tick = self._loop.call_later(wait, self._dirty.set)

    def show_code(self, code: str, seconds: float) -> None:
        if not self.deck.connected or self._stopping:
            raise RuntimeError("The deck is not connected")
        self.hide_code()
        self._code = CodePanel(code)
        self._code_timer = self._loop.call_later(seconds, self.hide_code)
        self._dirty.set()
        self._rest_check()

    def hide_code(self) -> None:
        if self._code_timer:
            self._code_timer.cancel()
        self._code = self._code_timer = None
        self._dirty.set()
        self._rest_check()

    # --- deck events ---

    def _from_deck(self, handler: Callable[[dict], None]) -> Callable[[dict], None]:
        def hand_over(data: dict) -> None:
            if not self._loop.is_closed():
                self._loop.call_soon_threadsafe(handler, data)

        return hand_over

    def _control(self, kind: str, index: int) -> Control:
        return kind, index, self.config.scope(f"{kind}s", self.page, index)

    def _key_pressed(self, data: dict) -> None:
        self._touch()
        if data["key"] == WIDE_KEY:
            if not self._stopping:
                self._window_pressed()
            return
        binding = self.config.keys_on(self.page).get(data["key"])
        if binding is None or self._stopping:
            return
        if not self.ready:
            logger.info("Ignored key %d: the page is not on the deck yet", data["key"])
            return
        self._gesture = time.monotonic()
        self._unmark((self.page, data["key"]))  # seen
        if binding.page:
            self._move(binding.page)
        elif binding.tap:
            self._down(self._control("key", data["key"]), binding, binding.tap)

    def _button_pressed(self, data: dict) -> None:
        self._touch()
        binding = self.config.buttons_on(self.page).get(data["button"])
        if binding is None or self._stopping:
            return
        if binding.page:
            self._move(binding.page)
        elif binding.tap:
            self._down(self._control("button", data["button"]), binding, binding.tap)

    def _dial_pressed(self, data: dict) -> None:
        self._touch()
        index = data["dial"]
        binding = self.config.dials_on(self.page).get(index)
        if binding and binding.press and not self._stopping:
            self._gesture = time.monotonic()
            self._knob(index).fixed = False
            self._show_panel(index)
            self._down(self._control("dial", index), binding, binding.press)

    def _dial_rotated(self, data: dict) -> None:
        self._touch()
        index = data["dial"]
        binding = self.config.dials_on(self.page).get(index)
        if binding and binding.rotate and not self._stopping:
            self._gesture = time.monotonic()
            control = self._control("dial", index)
            if self._cancel_hold(control, "the knob was turned"):
                self._override(control, None)
            self._show_panel(index)
            self._turn(index, binding.rotate, data["direction"])

    # --- actions ---

    def _down(self, control: Control, binding: KeyBinding, action: dict[str, Any]) -> None:
        if not binding.hold:
            self._press(control, action)
        elif control not in self._holds and (name := self._runnable(control, action, held=True)):
            self._progress[control] = 0.0
            self._override(control, "hold")
            task = self._spawn(self._await_hold(control, action, name))
            self._holds[control] = (task, time.monotonic(), name)

    async def _await_hold(self, control: Control, action: dict[str, Any], name: str) -> None:
        for frame in range(1, _HOLD_FRAMES + 1):
            await asyncio.sleep(self._hold_seconds / _HOLD_FRAMES)
            if frame < _HOLD_FRAMES:
                self._progress[control] = frame / _HOLD_FRAMES
                self._dirty.set()
        _, since, _ = self._holds.pop(control)
        logger.info("Held %s for %.0f ms", name, _since(since))
        self._override(control, None)
        self._gesture = time.monotonic()
        if control[0] == "dial":
            self._show_panel(control[1])
        self._press(control, action, held=True)

    def _releaser(self, kind: str, field: str) -> Callable[[dict], None]:
        def released(data: dict) -> None:
            self._touch()
            if control := next((c for c in self._holds if c[:2] == (kind, data[field])), None):
                self._released(control)

        return released

    def _released(self, control: Control) -> None:
        hold = self._holds.pop(control, None)
        if not hold:
            return
        task, since, name = hold
        task.cancel()
        logger.info("Released %s after %.0f ms: not held long enough", name, _since(since))
        # Leave the empty frame up for a moment: it tells what the key wants.
        self._progress[control] = 0.0
        marker = self._override(control, "hold")
        self._loop.call_later(self._hint_seconds, self._expire, control, marker)

    def _cancel_hold(self, control: Control, why: str) -> bool:
        hold = self._holds.pop(control, None)
        if not hold:
            return False
        task, _, name = hold
        task.cancel()
        logger.info("Cancelled %s: %s", name, why)
        return True

    def _runnable(self, control: Control, action: dict[str, Any], held: bool) -> str | None:
        """The name of the action if it can be run now; otherwise say why not."""
        if self._stopping or control in self._busy:
            return None
        entity_id: str = action["entity"]
        domain = actions.domain_of(entity_id)
        service = action.get("service") or actions.default_service(domain)
        name = f"{domain}.{service} on {entity_id}"
        if not self.ha.online:
            logger.warning("Ignored %s: Home Assistant is offline", name)
            return None
        state = self.ha.get_state(entity_id)
        if state is None and self.ha.starting:
            logger.warning("Ignored %s: Home Assistant is still starting", name)
            return None
        if state is None or state["state"] == "unavailable":
            problem = "entity not found" if state is None else "entity unavailable"
            logger.warning("Cannot run %s: %s", name, problem)
            self._show_error(control)
            return None
        if not held and (reason := actions.risk(domain, service, state)):
            logger.warning(
                "Refused %s: %s needs a long press, add 'hold: true' to this control", name, reason
            )
            self._show_error(control)
            return None
        return name

    def _press(self, control: Control, action: dict[str, Any], held: bool = False) -> None:
        pressed = time.monotonic()
        if not self._runnable(control, action, held):
            return
        entity_id: str = action["entity"]
        domain = actions.domain_of(entity_id)
        service = action.get("service") or actions.default_service(domain)
        data = {k: v for k, v in action.items() if k not in ("entity", "service")}
        self._busy.add(control)
        self._override(control, "pending")
        self._spawn(self._call(control, domain, service, entity_id, data, pressed))

    async def _call(
        self,
        control: Control,
        domain: str,
        service: str,
        entity_id: str,
        data: dict,
        pressed: float,
    ) -> None:
        name = f"{domain}.{service} on {entity_id}"
        before = self._changes.get(entity_id, 0)
        accepted = False
        try:
            async with asyncio.timeout(self._confirm_timeout):
                await self.ha.call_service(domain, service, entity_id, data)
                accepted = True
                while True:
                    moved = self._state_moved
                    state = self.ha.get_state(entity_id)
                    changed = self._changes.get(entity_id, 0) != before
                    if state and actions.is_confirmed(
                        domain, service, state["state"], changed, state.get("attributes"), data
                    ):
                        break
                    await moved.wait()
        except TimeoutError:
            self._busy.discard(control)
            if accepted and domain in actions.SLOW_REPORTING:
                logger.info("Accepted %s, not reported back yet", name)
                self._override(control, None)
            else:
                logger.error("No confirmation of %s within %gs", name, self._confirm_timeout)
                self._show_error(control)
        except Exception as error:
            logger.error("Failed %s: %s", name, str(error) or type(error).__name__)
            self._busy.discard(control)
            self._show_error(control)
        else:
            logger.info("Confirmed %s in %.0f ms", name, _since(pressed))
            self._busy.discard(control)
            self._override(control, None)

    # --- knobs ---

    def _knob(self, index: int, scope: str | None = None) -> _Knob:
        """The knob's state; a page with its own setting for it has its own state too."""
        if scope is None:
            scope = self.config.scope("dials", self.page, index)
        return self._knobs.setdefault((index, scope), _Knob())

    def _turn(self, index: int, action: dict[str, Any], direction: int) -> None:
        entity_id: str = action["entity"]
        domain = actions.domain_of(entity_id)
        control = self._control("dial", index)
        knob = self._knob(index, control[2])
        if self._overrides.get(control, ("",))[0] == "error":
            self._override(control, None)
        state = self.ha.get_state(entity_id)
        if not self.ha.online or state is None or state["state"] == "unavailable":
            return  # the panel says why
        level = knobs.read(domain, state, action.get("step"))
        knob.fixed = level is None
        if level is None:
            logger.warning("Knob %d: %s has no level to adjust", index, entity_id)
            return
        current = level.value if knob.held is None else knob.held
        value = level.turned(direction, start=current if knob.target is None else knob.target)
        if reason := actions.risk(domain, level.command(value)[0], state):
            logger.warning("Refused knob %d: %s needs a long press", index, reason)
            self._show_error(control)
            return
        if knob.target is None and value == current:
            return  # already at the limit
        knob.target = value
        if not knob.sending:
            knob.sending = True
            self._spawn(self._drive(control, entity_id, action.get("step")))
        self._wake()

    async def _drive(self, control: Control, entity_id: str, step: float | None) -> None:
        """Send the wanted level, one command at a time; turns made meanwhile are merged."""
        _, index, scope = control
        domain = actions.domain_of(entity_id)
        knob = self._knob(index, scope)
        started = time.monotonic()
        try:
            while True:
                await asyncio.sleep(self._knob_interval)
                target = knob.target
                state = self.ha.get_state(entity_id)
                level = knobs.read(domain, state, step) if state else None
                if level is None:
                    raise RuntimeError("the entity can no longer be adjusted")
                service, data = level.command(target)
                before = self._changes.get(entity_id, 0)
                async with asyncio.timeout(self._confirm_timeout):
                    await self.ha.call_service(domain, service, entity_id, data)
                    while domain not in actions.SLOW_REPORTING and knob.target == target:
                        moved = self._state_moved
                        state = self.ha.get_state(entity_id)
                        if state and knobs.reached(domain, state, target):
                            break
                        await moved.wait()
                outcome = "Confirmed"
                if domain in actions.SLOW_REPORTING:
                    state = self.ha.get_state(entity_id)
                    reported = self._changes.get(entity_id, 0) != before
                    knob.release()
                    if not (reported and state and knobs.reached(domain, state, target)):
                        outcome = "Accepted"
                        self._hold(knob, target)
                if knob.target == target:
                    break
            logger.info(
                "%s %s at %s in %.0f ms", outcome, entity_id, level.text(target), _since(started)
            )
        except TimeoutError:
            knob.release()
            logger.error("No confirmation for %s within %gs", entity_id, self._confirm_timeout)
            self._show_error(control)
        except Exception as error:
            knob.release()
            logger.error("Failed to adjust %s: %s", entity_id, str(error) or type(error).__name__)
            self._show_error(control)
        finally:
            knob.target = None
            knob.sending = False
            shown = self._used_knob == index and self._known(self.page)
            if not self._stopping and shown and self._control("dial", index) == control:
                self._show_panel(index)
            self._dirty.set()

    def _hold(self, knob: _Knob, value: float) -> None:
        def expire() -> None:
            knob.release()
            self._dirty.set()

        knob.held = value
        knob.expiry = self._loop.call_later(self._assume_seconds, expire)

    def _show_panel(self, index: int) -> None:
        self._used_knob = index
        if self._panel_timer:
            self._panel_timer.cancel()
        self._panel_timer = self._loop.call_later(self._panel_seconds, self._hide_panel)
        self._dirty.set()

    def _hide_panel(self) -> None:
        index = self._used_knob
        if index is None:
            return
        pending = self._overrides.get(self._control("dial", index), ("",))[0] == "pending"
        if self._knob(index).sending or pending:
            self._show_panel(index)
            return
        self._used_knob = None
        self._dirty.set()

    def _notice(self) -> Notice | None:
        if self.problem is None or self.editor_address is None:
            return None
        address = self.editor_address() or "Waiting for the network"
        if self.problem == "token":
            return Notice("Token rejected, fix it at", address, failed=True)
        return Notice("Set up DeckHA at", address)

    def _panel(self) -> Shown:
        if self._stopping:
            return None  # the deck keeps its pictures: leave it the clock
        self._follow_player()
        index = self._used_knob
        binding = None if index is None else self.config.dials_on(self.page).get(index)
        if binding is None:
            said = self._code or self._notice() or self._posted()
            return said or self._announce or self.window_look(self.page)
        action = binding.rotate or binding.press
        entity_id: str = action["entity"]
        domain = actions.domain_of(entity_id)
        state = self.ha.get_state(entity_id)
        attributes = state.get("attributes", {}) if state else {}
        label = binding.label
        if label is None:
            label = str(attributes.get("friendly_name") or entity_id.split(".", 1)[1])
        panel = Panel(label, domain, icon=binding.icon or icons.known(attributes.get("icon")))
        if not self.ha.online:
            return panel._replace(status="offline")
        if state is None:
            return panel._replace(status="starting" if self.ha.starting else "missing")
        if state["state"] == "unavailable":
            return panel._replace(status="unavailable")
        knob = self._knob(index)
        control = self._control("dial", index)
        override = self._overrides.get(control, ("",))[0]
        if override == "hold":
            return panel._replace(
                value=tokens.word(domain, "hold"),
                fraction=self._progress[control],
                active=True,
                status="pending",
            )
        status = override or ("pending" if knob.target is not None else "")
        level = knobs.read(domain, state, action.get("step"))
        if level is None:
            on = actions.is_on(state["state"])
            return panel._replace(
                value=tokens.word(domain, "on" if on else "off"),
                active=on,
                status=status or ("unavailable" if knob.fixed else ""),
            )
        wanted = knob.held if knob.target is None else knob.target
        value = level.value if wanted is None else wanted
        active = level.active
        if knob.target is not None and domain in ("light", "cover"):
            active = value > 0
        return panel._replace(
            value=level.text(value), fraction=level.fraction(value), active=active, status=status
        )

    def _spawn(self, work) -> asyncio.Task:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # --- Home Assistant events ---

    def _state_changed(self, entity_id: str, state: dict | None) -> None:
        self._changes[entity_id] = self._changes.get(entity_id, 0) + 1
        domain = actions.domain_of(entity_id)
        for (index, scope), knob in self._knobs.items():
            binding = self.config.dials_on(scope).get(index)
            if knob.held is None or not binding or not binding.rotate:
                continue
            if binding.rotate["entity"] == entity_id:
                if state and knobs.reached(domain, state, knob.held):
                    knob.release()
        settings = self.config.standby
        if settings and settings.entity == entity_id:
            self._rest_check()
        if any(rule.entity == entity_id for rule in self.config.auto_pages):
            self._rules_check()
        self._wake()

    def _connection_changed(self, online: bool) -> None:
        if not online:
            logger.warning("Home Assistant offline")
            self.ha_losses += 1
            if self._cover is None:
                self._cover_path = None  # worth another try later
            for knob in self._knobs.values():
                knob.release()  # everything is read again on reconnection
        self._wake()
        self._rest_check()
        self._rules_check()

    def _auth_failed(self, error: HAAuthError) -> None:
        if self.editor_address:
            self._token_rejected(error)
            self._wake()
        elif self.on_fatal:
            self.on_fatal(error)

    def _wake(self) -> None:
        moved, self._state_moved = self._state_moved, asyncio.Event()
        moved.set()
        self._dirty.set()

    # --- keys ---

    def _override(self, control: Control, view: str | None) -> object:
        marker = object()
        if view:
            self._overrides[control] = (view, marker)
        else:
            self._overrides.pop(control, None)
        self._dirty.set()
        return marker

    def _show_error(self, control: Control) -> None:
        self._cancel_hold(control, "an error took its place")
        marker = self._override(control, "error")

        self._loop.call_later(self._error_seconds, self._expire, control, marker)

    def _expire(self, control: Control, marker: object) -> None:
        """Remove an override, unless something newer has replaced it."""
        if self._overrides.get(control, (None, None))[1] is marker:
            self._override(control, None)

    def _look(self, key: int, binding: KeyBinding, page: str | None = None) -> Look:
        look = self._face(key, binding, page)
        guarded = binding.hold and bool(binding.tap) and look.view != "hold"
        marked = (self.page if page is None else page, key) in self.marks and look.view != "hold"
        return look._replace(hide=binding.hide, order=binding.order, guarded=guarded, marked=marked)

    def _face(self, key: int, binding: KeyBinding, page: str | None) -> Look:
        page = self.page if page is None else page
        if binding.page:
            return self.move_look(binding)
        action = binding.tap
        if not action:
            return Look("neutral", binding.label or "", icon=binding.icon)
        entity_id: str = action["entity"]
        domain = actions.domain_of(entity_id)
        state = self.ha.get_state(entity_id)
        attributes = state.get("attributes", {}) if state else {}
        command = actions.COMMANDS.get(action.get("service"))
        label = binding.label
        if label is None:
            name = attributes.get("friendly_name") or entity_id.split(".", 1)[1]
            label = command[0] if command else str(name)
        own = command[1] if command else icons.known(attributes.get("icon"))
        icon = binding.icon or own
        view = self._view(key, binding, domain, state, page)
        if view == "hold":
            return Look(view, label, domain, held=self._progress[("key", key, page)])
        if binding.style == "gauge" and view in ("on", "off", "pending"):
            view, gauge = self._gauge(entity_id, domain, state, view, page)
            if gauge:
                return Look(view, label, domain, icon, gauge=gauge)
        value = None
        brightness = attributes.get("brightness")
        if view == "on" and domain == "light" and isinstance(brightness, (int, float)):
            value = max(1, round(brightness / 255 * 100))
        return Look(view, label, domain, icon, value)

    def move_look(self, binding: KeyBinding) -> Look:
        """What a key or button that shows another page looks like."""
        target = binding.page
        if target in _MOVE_LOOKS:
            label, icon = _MOVE_LOOKS[target]
            opens = False
        else:
            opens = self.config.is_sub(target)
            known = self._known(target)
            label = self.config.title(target) if known else target
            icon = _SUB_ICON if opens else _PAGE_ICON
        label = label if binding.label is None else binding.label
        return Look("neutral", label, icon=binding.icon or icon, opens=opens)

    def _gauge(
        self, entity_id: str, domain: str, state: dict, view: str, page: str
    ) -> tuple[str, tuple[str, float, bool] | None]:
        """View and level of an instrument key, in step with the knobs on the same entity."""
        wanted = None
        step = None
        for index, binding in self.config.dials_on(page).items():
            action = binding.rotate or binding.press
            if not action or action["entity"] != entity_id:
                continue
            step = action.get("step")
            scope = self.config.scope("dials", page, index)
            knob = self._knob(index, scope)
            override = self._overrides.get(("dial", index, scope), ("",))[0]
            if override == "error":
                return "error", None
            if override == "pending" or knob.target is not None:
                view = "pending"
            held = knob.held if knob.target is None else knob.target
            wanted = wanted if held is None else held
        level = knobs.read(domain, state, step)
        if level is None:
            return view, None
        value = level.value if wanted is None else wanted
        active = actions.is_on(state["state"]) if domain == "media_player" else level.active
        if wanted is not None and domain in ("light", "cover"):
            active = value > 0
        if view != "pending":
            view = "on" if active else "off"
        return view, (level.text(value), level.fraction(value), active)

    def _view(
        self, key: int, binding: KeyBinding, domain: str, state: dict | None, page: str
    ) -> str:
        if not self.ha.online:
            return "offline"
        if ("key", key, page) in self._overrides:
            return self._overrides[("key", key, page)][0]
        if state is None:
            return "starting" if self.ha.starting else "missing"
        show = binding.show_state
        if show is None:
            command = binding.tap.get("service") in actions.COMMANDS
            show = domain in actions.STATEFUL_DOMAINS and not command
        value = state["state"]
        if value == "unavailable" or (show and value == "unknown"):
            return "unavailable"
        if not show:
            return "neutral"
        return "on" if actions.is_on(value) else "off"

    def _render(self, look: Look) -> bytes:
        with self._render_lock:
            picture = self._pictures.pop(look, None)
            if picture is None:
                picture = self._rendered(look)
            if look.view != "hold":
                if len(self._pictures) >= _PICTURES:
                    del self._pictures[next(iter(self._pictures))]  # the longest unused
                self._pictures[look] = picture  # now the most recently used
            return picture

    def _rendered(self, look: Look) -> bytes:
        if look.view == "hold":
            return self.renderer.render_hold(look.label, look.held)
        fields = look._asdict()
        del fields["held"]
        gauge = fields.pop("gauge")
        if gauge is None:
            return self.renderer.render_key(**fields)
        status = "pending" if look.view == "pending" else ""
        return self.renderer.render_gauge(
            look.label,
            look.domain,
            *gauge,
            status=status,
            icon=look.icon,
            hide=look.hide,
            order=look.order,
            guarded=look.guarded,
            marked=look.marked,
        )

    def _draw_key(self, key: int, look: Look) -> None:
        self.deck.set_key_image(key, self._render(look))

    async def _paint(self) -> None:
        while not self._stopping:
            await self._dirty.wait()
            self._dirty.clear()
            if not self._stopping:
                await self._draw_changes()
                await self._prepare()

    async def _prepare(self) -> None:
        """Draw ahead the keys of the other pages, for as long as nothing else is waiting."""
        config, seen = self.config, 0
        for page in (HOME, *config.pages):
            if page == self.page:
                continue
            for key, binding in config.keys_on(page).items():
                if self._dirty.is_set() or self._stopping or config is not self.config:
                    return  # what is on the deck comes first
                seen += 1
                if seen > _PICTURES // 2:
                    return  # with this many keys, preparing would push out its own work
                look = self._look(key, binding, page)
                if look.view == "hold" or look in self._pictures:
                    continue
                try:
                    await asyncio.to_thread(self._render, look)
                except Exception as error:
                    logger.debug("Cannot prepare key %d of %s: %s", key, page, error)

    async def _draw_all(self) -> None:
        keys = self.config.keys_on(self.page)
        looks = {key: self._look(key, binding) for key, binding in keys.items()}

        def upload() -> None:
            self.deck.set_key_images({key: self._render(look) for key, look in looks.items()})

        await asyncio.to_thread(upload)
        self._drawn = looks
        self.views = {key: look.view for key, look in looks.items()}

    def _draw_window(self, shown: Shown) -> None:
        self.deck.set_window(None if shown is None else self._window_png(shown))

    def _window_png(self, shown: Shown) -> bytes:
        with self._render_lock:
            if isinstance(shown, CodePanel):
                return self.renderer.render_code(shown.code)
            if isinstance(shown, Notice):
                return self.renderer.render_notice(**shown._asdict())
            if isinstance(shown, HANotice):
                return self.renderer.render_message(**shown._asdict())
            if isinstance(shown, window.NowPlaying):
                cover = self._cover if shown.cover else None
                return self.renderer.render_playing(**shown._replace(cover=cover)._asdict())
            if isinstance(shown, window.Readings):
                return self.renderer.render_values(shown.rows, shown.style)
            if isinstance(shown, window.PageName):
                return self.renderer.render_page_name(**shown._asdict())
            return self.renderer.render_panel(**shown._asdict())

    async def _draw_page(self, drawn: Callable[[], None]) -> None:
        """Put another page on the deck: every key in one upload."""
        if not self.deck.connected:
            return
        turns = self._turns
        keys = self.config.keys_on(self.page)
        looks = {key: self._look(key, binding) for key, binding in keys.items()}
        before = set(self._drawn)

        def upload() -> None:
            self.deck.update_keys(
                {
                    key: self._render(looks[key]) if key in looks else self.renderer.render_blank()
                    for key in range(LCD_KEYS)
                    if key in looks or key in before
                }
            )

        # Until it succeeds, what is on the deck is partly unknown: blank it again next time.
        self._drawn = dict.fromkeys(before | set(looks))
        try:
            await asyncio.to_thread(upload)
        except Exception as error:
            logger.error("Cannot draw the page: %s", error)
            # Keys are ignored until the page is there, so something must try again.
            self._loop.call_later(_REDRAW_SECONDS, self._dirty.set)
            return
        self._drawn = looks
        self.views = {key: look.view for key, look in looks.items()}
        if turns == self._turns:
            self.ready = True
            drawn()
        else:
            self._dirty.set()

    async def _draw_changes(self) -> None:
        gesture, self._gesture = self._gesture, None

        def drawn() -> None:
            nonlocal gesture
            if gesture is not None:
                logger.debug("Feedback on deck %.0f ms after the gesture", _since(gesture))
                gesture = None

        panel = self._panel()
        if panel != self.panel and self.deck.connected:
            # The window first: it is the feedback for a knob that is turning.
            try:
                await asyncio.to_thread(self._draw_window, panel)
                self.panel = panel
                drawn()
            except Exception as error:
                logger.error("Cannot draw the wide window: %s", error)
        self._schedule_tick(panel)
        if not self.ready:
            await self._draw_page(drawn)
            return
        turns, config = self._turns, self.config
        keys = config.keys_on(self.page)
        for key in [key for key in self._drawn if key not in keys]:
            if not self.deck.connected:
                return
            try:
                await asyncio.to_thread(self.deck.set_key_image, key, self.renderer.render_blank())
            except Exception as error:
                logger.error("Cannot clear key %d: %s", key, error)
                continue
            del self._drawn[key]
            self.views.pop(key, None)
        for key, binding in keys.items():
            if not self.deck.connected or turns != self._turns:
                return  # a page change redraws everything
            look = self._look(key, binding)
            if self._drawn.get(key) == look:
                continue
            try:
                await asyncio.to_thread(self._draw_key, key, look)
            except Exception as error:
                logger.error("Cannot draw key %d: %s", key, error)
                self._drawn.pop(key, None)
                continue
            self._drawn[key] = look
            self.views[key] = look.view
            drawn()


def _dial_settings(config: BridgeConfig) -> tuple:
    return config.dials, {name: page.dials for name, page in config.pages.items()}


def _minute_of_day() -> int:
    now = time.localtime()
    return now.tm_hour * 60 + now.tm_min


def _since(start: float) -> float:
    return (time.monotonic() - start) * 1000
