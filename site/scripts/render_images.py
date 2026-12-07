"""Make the pictures of the website with DeckHA itself, on invented data.

The real bridge and renderer run against the simulated deck and Home Assistant of the tests; the
web editor is photographed in a headless Chrome. From the repository root:

    PYTHONPATH=.:tests .venv/bin/python site/scripts/render_images.py
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import aiohttp
from PIL import Image, ImageDraw

from conftest import TOKEN, FakeHA, wait_until
from deckha.bridge import window
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import CodePanel, DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.hid.layout import WIDE_KEY
from deckha.web.server import WebEditor

SITE = Path(__file__).resolve().parents[1]
DECK = SITE / "public" / "deck"
SHOTS = SITE / "public" / "editor"
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PORT = 8791
SWITCHED = (0, 1, 4, 6)  # keys of the first page that the website lets the visitor toggle
LEVELS = range(20, 101, 10)

CONFIG = """\
home_assistant:
  url: "{url}"
  token: "{token}"
brightness: 100
keys:
  0_0: {{label: "Desk", tap: {{entity: light.desk}},
        knobs: {{0: brightness, 1: color_temp, 2: color}}}}
  0_1: {{label: "Ceiling", tap: {{entity: light.ceiling}}}}
  0_2: {{page: lamps, label: "Lamps"}}
  0_3: {{label: "Movie night", tap: {{entity: scene.movie}}}}
  0_4: {{label: "Coffee", icon: "mdi:coffee", tap: {{entity: switch.coffee}}}}
  1_0: {{label: "Blind", tap: {{entity: cover.blind}}}}
  1_1: {{label: "Fan", tap: {{entity: fan.office}}}}
  1_2: {{style: gauge, hold: true, label: "Heating", tap: {{entity: climate.home}}}}
  1_3: {{style: gauge, label: "Speaker", tap: {{entity: media_player.room}}}}
  1_4: {{label: "Play", tap: {{entity: media_player.room, service: media_play_pause}}}}
  2_0: {{page: climate, label: "Climate", icon: "mdi:thermometer"}}
  2_1: {{label: "Vacuum", tap: {{entity: vacuum.robot}}}}
  2_2: {{label: "Garage", hold: true, tap: {{entity: cover.garage}}}}
dials:
  0: {{entity: light.desk, label: "Desk"}}
  1: {{entity: media_player.room, label: "Speaker"}}
  2: {{entity: climate.home, label: "Heating"}}
buttons:
  0: {{page: previous}}
  1: {{page: next}}
window:
  views: [clock, playing, values, weather]
  player: media_player.room
  weather: weather.home
standby: {{after: 5, dim: 20, off_after: 15}}
home_after: 10
auto_pages:
  - {{entity: vacuum.robot, state: "cleaning", page: climate}}
values:
  - {{entity: sensor.indoor, label: "Indoor"}}
  - {{entity: sensor.humidity, label: "Humidity"}}
  - {{entity: weather.home, label: "Outside"}}
pages:
  climate:
    title: "Climate"
    keys:
      0_0: {{style: gauge, tap: {{entity: climate.home}}, label: "Heating"}}
      0_1: {{show: sensor.indoor, label: "Indoor"}}
  lamps:
    title: "Lamps"
    sub: true
    keys:
      0_1: {{label: "Sofa", tap: {{entity: light.sofa}}}}
      0_2: {{label: "Shelf", tap: {{entity: light.shelf}}}}
      0_3: {{label: "Hallway", tap: {{entity: light.hallway}}}}
"""


# A first page with one key for every state a key can be in.
STATES_CONFIG = """\
home_assistant:
  url: "{url}"
  token: "{token}"
keys:
  0_0: {{label: "Desk", tap: {{entity: light.desk}}}}
  0_1: {{label: "Ceiling", tap: {{entity: light.ceiling}}}}
  0_2: {{label: "Sofa", tap: {{entity: light.sofa}}}}
  0_3: {{label: "Shelf", tap: {{entity: light.shelf}}}}
  0_4: {{label: "Garage", hold: true, tap: {{entity: cover.garage}}}}
  1_0: {{label: "Attic", tap: {{entity: light.attic}}}}
  1_1: {{label: "Hallway", tap: {{entity: light.hallway}}}}
  1_2: {{style: gauge, label: "Desk", tap: {{entity: light.desk}}}}
  1_3: {{label: "Movie night", tap: {{entity: scene.movie}}}}
  1_4: {{label: "Desk", order: [label, icon, state], tap: {{entity: light.desk}}}}
  2_0: {{label: "Desk", hide: [state], tap: {{entity: light.desk}}}}
  2_1: {{label: "Reading lamp by the window", tap: {{entity: light.desk}}}}
"""

READINGS = """\
home_assistant:
  url: "{url}"
  token: "{token}"
window: {{views: [values]}}
values_style: {style}
values:
  - {{entity: sensor.indoor, label: "Indoor"}}
  - {{entity: sensor.humidity, label: "Humidity"}}
  - {{entity: weather.home, label: "Outside"}}
"""


def entity(entity_id: str, state: str, name: str, **attributes) -> dict:
    attributes = {"friendly_name": name, **attributes}
    return {"entity_id": entity_id, "state": state, "attributes": attributes}


def home() -> dict:
    lights = [("desk", "Desk"), ("ceiling", "Ceiling"), ("sofa", "Sofa"),
              ("shelf", "Shelf"), ("hallway", "Hallway")]  # fmt: skip
    found = [
        entity(f"light.{name}", "off", title, supported_color_modes=["brightness"])
        for name, title in lights
    ]
    found[0]["attributes"].update(
        supported_color_modes=["color_temp", "hs"], color_mode="color_temp",
        color_temp_kelvin=3000, min_color_temp_kelvin=2200, max_color_temp_kelvin=6500,
        hs_color=[28.0, 66.0],
    )  # fmt: skip
    found += [
        entity("scene.movie", "2026-01-01T00:00:00+00:00", "Movie night"),
        entity("switch.coffee", "off", "Coffee"),
        entity("cover.blind", "open", "Blind", current_position=100, device_class="blind"),
        entity("fan.office", "off", "Fan"),
        entity("climate.home", "heat", "Heating", temperature=20.5, current_temperature=19.8,
               min_temp=7, max_temp=30, target_temp_step=0.5),
        entity("media_player.room", "paused", "Speaker", volume_level=0.34,
               media_title="Northern Lights", media_artist="The Example Band",
               media_duration=238, media_position=71,
               media_position_updated_at=datetime.now(UTC).isoformat(),
               entity_picture="/api/media_player_proxy/media_player.room?token=x"),
        entity("vacuum.robot", "docked", "Vacuum"),
        entity("binary_sensor.hall_door", "off", "Hall door", device_class="door"),
        entity("alarm_control_panel.house", "disarmed", "House alarm", code_format="number"),
        entity("cover.garage", "closed", "Garage", device_class="garage"),
        entity("sensor.indoor", "21.4", "Indoor", unit_of_measurement="°C",
               device_class="temperature"),
        entity("sensor.humidity", "48", "Humidity", unit_of_measurement="%",
               device_class="humidity"),
        entity("weather.home", "partlycloudy", "Outside", temperature=9, temperature_unit="°C",
               humidity=64, wind_speed=12, wind_speed_unit="km/h"),
    ]  # fmt: skip
    return {state["entity_id"]: state for state in found}


def cover_art() -> bytes:
    """An invented record sleeve."""
    art = Image.new("RGB", (640, 640), (24, 44, 84))
    draw = ImageDraw.Draw(art)
    for band, colour in enumerate(((52, 122, 128), (92, 190, 150), (255, 186, 52))):
        top = 120 + band * 110
        draw.polygon([(0, top + 180), (640, top), (640, top + 60), (0, top + 240)], fill=colour)
    buffer = io.BytesIO()
    art.save(buffer, format="PNG")
    return buffer.getvalue()


def board(deck: FakeDeck, name: str) -> None:
    """The thirteen keys and the wide window, laid out as on the deck."""
    side, gap, edge = 196, 18, 24
    sheet = Image.new("RGB", (5 * side + 4 * gap + 2 * edge, 3 * side + 2 * gap + 2 * edge))
    places = [(index % 5, index // 5, deck.images[index]) for index in range(13)]
    places.append((3, 2, deck.window))
    for column, row, data in places:
        if not data:
            continue
        picture = Image.open(io.BytesIO(data)).convert("RGB")
        picture.thumbnail((2 * side + gap, side))  # the window takes the room of two keys
        top = (side - picture.height) // 2
        mask = Image.new("L", picture.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, *picture.size), 18, fill=255)
        sheet.paste(picture, (edge + column * (side + gap), edge + row * (side + gap) + top), mask)
    sheet.save(DECK / f"board-{name}.png", optimize=True)


class Stage:
    def __init__(self, ha: FakeHA, deck: FakeDeck, bridge: DeckBridge) -> None:
        self.ha, self.deck, self.bridge = ha, deck, bridge

    async def settle(self) -> None:
        await asyncio.sleep(0.7)

    async def set(self, entity_id: str, state: str, **attributes) -> None:
        self.ha.states[entity_id]["attributes"].update(attributes)
        await self.ha.change(entity_id, state)

    async def press(self, key: int) -> None:
        self.deck.press_key(key)
        self.deck.release_key(key)
        await self.settle()

    async def show(self, view: type) -> None:
        """Press the wide window until it shows this kind of view."""
        for _ in range(4):
            if isinstance(self.bridge.panel, view):
                return
            await self.press(WIDE_KEY)
        raise RuntimeError(f"the wide window never showed {view.__name__}")

    def keys(self, prefix: str, wanted=range(13)) -> None:
        for key in wanted:
            (DECK / f"{prefix}-{key}.png").write_bytes(self.deck.images[key])

    def key(self, index: int, name: str) -> None:
        (DECK / f"{name}.png").write_bytes(self.deck.images[index])

    def window(self, name: str) -> None:
        assert self.deck.window, f"nothing in the window for {name}"
        (DECK / f"window-{name}.png").write_bytes(self.deck.window)


async def deck_pictures(stage: Stage) -> None:
    await stage.settle()
    stage.keys("off")
    for name in ("desk", "ceiling"):
        await stage.set(f"light.{name}", "on", brightness=178)
    await stage.set("switch.coffee", "on")
    await stage.set("fan.office", "on")
    await stage.settle()
    stage.keys("on", SWITCHED)

    for level in LEVELS:
        await stage.set("light.desk", "on", brightness=round((level - 5) * 255 / 100))
        await stage.settle()
        stage.deck.rotate_dial(0, 1)
        await stage.settle()
        stage.window(f"dim-{level}")
        stage.keys(f"dim-{level}", (0,))
    await stage.press(WIDE_KEY)  # done with the knob
    await stage.set("light.desk", "on", brightness=178)

    await stage.press(0)  # a touch of a lit lamp with knobs of its own takes them
    stage.window("tuning")
    stage.key(0, "key-tuning")
    await stage.press(WIDE_KEY)  # the knobs are the page's again

    await stage.show(window.Readings)
    stage.window("values")
    board(stage.deck, "home")
    stage.deck.rotate_dial(1, 1)  # the speaker knob
    await stage.settle()
    stage.window("volume")
    await stage.press(WIDE_KEY)
    stage.deck.rotate_dial(2, 1)  # the heating knob
    await stage.settle()
    await stage.set("climate.home", "heat", temperature=21)  # Home Assistant confirms
    await stage.settle()
    stage.window("heating")
    await stage.press(WIDE_KEY)
    await stage.set("climate.home", "heat", temperature=20.5)
    await stage.set("media_player.room", "paused", volume_level=0.34)
    await stage.settle()
    await stage.set("media_player.room", "playing")
    await stage.settle()
    await stage.show(window.NowPlaying)
    stage.window("playing")
    stage.keys("music", (8, 9))
    await stage.set("media_player.room", "paused")
    await stage.settle()

    await stage.ha.command(
        {"command": "notify", "title": "Washer", "message": "Finished", "seconds": 0}
    )
    await stage.ha.command({"command": "highlight", "key": "2_1", "seconds": 0})
    await stage.settle()
    stage.window("notice")
    stage.keys("marked", (11,))
    board(stage.deck, "notice")
    await stage.ha.command({"command": "dismiss"})
    await stage.ha.command({"command": "clear"})
    await stage.ha.command(
        {"command": "notify", "title": "Back door", "message": "Left open", "alert": True}
    )
    await stage.settle()
    stage.window("alert")
    await stage.ha.command({"command": "dismiss"})
    await stage.settle()

    stage.deck.press_key(2)  # into the sub-page
    stage.deck.release_key(2)
    await asyncio.sleep(0.5)
    stage.window("page")  # the name of the page, for a moment
    await asyncio.sleep(2)
    stage.keys("lamps-off")
    for name in ("sofa", "shelf", "hallway"):
        await stage.set(f"light.{name}", "on", brightness=150)
    await stage.settle()
    stage.keys("lamps-on", (1, 2, 3))
    board(stage.deck, "lamps")
    await stage.press(0)
    stage.key(2, "page-dot")  # back on the first page, with something on behind this key
    await stage.show(window.NowWeather)
    stage.window("weather")


@contextlib.asynccontextmanager
async def stage_for(config: str, directory: str, **values):
    """A bridge of its own, with a fresh Home Assistant."""
    ha = FakeHA()
    ha.states = home()
    ha.picture = cover_art()
    await ha.start()
    path = Path(directory) / "keys.yaml"
    path.write_text(config.format(url=ha.url, token=TOKEN, **values))
    deck = FakeDeck()
    bridge = DeckBridge(BridgeConfig.load(path), deck=deck, confirm_timeout=30, error_seconds=30)
    bridge.editor_address = lambda: "http://deckha.local:8080"
    await bridge.start()
    try:
        yield Stage(ha, deck, bridge)
    finally:
        await bridge.stop()
        await ha.stop()


async def state_pictures(directory: str) -> None:
    async with stage_for(STATES_CONFIG, directory) as stage:
        ha, deck = stage.ha, stage.deck
        await stage.set("light.desk", "on", brightness=178)
        await stage.set("light.hallway", "unavailable")
        await stage.settle()
        for index, name in (
            (0, "state-on"), (1, "state-off"), (6, "state-unavailable"), (7, "part-gauge"),
            (8, "state-action"), (9, "part-order"), (10, "part-hidden"), (11, "part-long-name"),
            (4, "state-guarded"), (5, "state-missing"),
        ):  # fmt: skip
            stage.key(index, name)

        ha.hold_services = asyncio.Event()  # a command that is not answered yet
        await stage.press(2)
        stage.key(2, "state-wait")
        ha.hold_services.set()
        ha.hold_services = None

        ha.fail_services = True
        await stage.press(3)
        stage.key(3, "state-error")
        ha.fail_services = False

        deck.press_key(4)  # held, not yet long enough
        await asyncio.sleep(0.6)
        stage.key(4, "state-hold")
        deck.release_key(4)

        await ha.stop()
        await stage.settle()
        stage.key(0, "state-offline")


async def style_pictures(directory: str) -> None:
    for style in ("arcs", "bars", "big"):
        async with stage_for(READINGS, directory, style=style) as stage:
            await stage.settle()
            stage.window(f"values-{style}")


class Browser:
    """Just enough of the Chrome DevTools protocol to take pictures."""

    def __init__(self, ws) -> None:
        self.ws, self.number = ws, 0

    async def send(self, method: str, **params) -> dict:
        self.number += 1
        await self.ws.send_json({"id": self.number, "method": method, "params": params})
        while True:
            reply = await self.ws.receive_json()
            if reply.get("id") == self.number:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']}")
                return reply["result"]

    async def run(self, script: str):
        result = await self.send(
            "Runtime.evaluate", expression=script, returnByValue=True, awaitPromise=True
        )
        return result["result"].get("value")

    async def wait(self, condition: str) -> None:
        try:
            async with asyncio.timeout(12):
                while not await self.run(condition):  # noqa: ASYNC110 - browser polling
                    await asyncio.sleep(0.1)
        except TimeoutError as error:
            raise RuntimeError(f"Screenshot target did not appear: {condition}") from error

    async def size(self, width: int, height: int) -> None:
        await self.send(
            "Emulation.setDeviceMetricsOverride",
            width=width, height=height, deviceScaleFactor=2, mobile=width < 700,
        )  # fmt: skip
        await asyncio.sleep(1)

    async def shot(self, name: str) -> None:
        await asyncio.sleep(1)
        data = (await self.send("Page.captureScreenshot", format="png"))["data"]
        picture = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
        picture.save(SHOTS / f"{name}.webp", quality=88, method=6)


async def editor_pictures(stage: Stage) -> None:
    profile = Path(tempfile.mkdtemp(prefix="deckha-chrome-"))
    chrome = subprocess.Popen(  # noqa: ASYNC220 - a one-off script that waits for Chrome
        [CHROME, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
         "--no-first-run", "--hide-scrollbars", f"http://127.0.0.1:{PORT}/"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        active = profile / "DevToolsActivePort"
        await wait_until(lambda: active.exists() and active.read_text().strip(), seconds=20)
        port = active.read_text().split()[0]
        async with aiohttp.ClientSession() as session:
            await asyncio.sleep(2)
            async with session.get(f"http://127.0.0.1:{port}/json/list") as reply:
                page = next(tab for tab in await reply.json() if tab["type"] == "page")
            async with session.ws_connect(page["webSocketDebuggerUrl"], max_msg_size=0) as ws:
                browser = Browser(ws)
                await browser.size(1280, 860)
                await browser.wait('Boolean(document.getElementById("ask"))')
                await browser.run("document.getElementById('ask').click()")
                await wait_until(lambda: isinstance(stage.bridge.panel, CodePanel))
                await stage.settle()
                stage.window("code")
                await browser.shot("sign-in")
                code = json.dumps(stage.bridge.panel.code)
                await browser.run(
                    f"document.getElementById('code').value = {code};"
                    "document.getElementById('code')"
                    ".dispatchEvent(new Event('input',{bubbles:true}))"
                )
                await browser.run("document.getElementById('code').form.requestSubmit()")
                await browser.wait(
                    '!document.getElementById("editor").hidden && deck?.ha === "online"'
                )
                await browser.run("document.querySelector('#grid').children[0].click()")
                await browser.wait('document.getElementById("preview").naturalWidth === 196')
                await browser.shot("key")
                for name, target, visible in (
                    ("knob", "#dials button", "#dial-form"),
                    ("window", "#window", "#window-form"),
                    ("settings", "#settings", "#settings-view"),
                ):  # fmt: skip
                    await browser.run(f"document.querySelector({json.dumps(target)}).click()")
                    await browser.wait(f"!document.querySelector({json.dumps(visible)}).hidden")
                    await browser.shot(name)
                await browser.run(
                    "document.getElementById('close').click();"
                    "[...document.querySelectorAll('#pages button')]"
                    ".find(button => button.textContent.trim() === 'Climate').click()"
                )
                await browser.wait(
                    'deck?.page === "climate" && Boolean(document.getElementById("sum-edit"))'
                )
                await browser.run("document.getElementById('sum-edit').click()")
                await browser.wait('!document.getElementById("page-form").hidden')
                await browser.shot("pages")
                await browser.run("document.querySelector('#grid').children[1].click()")
                await browser.wait(
                    'document.getElementById("key-show")?.value === "sensor.indoor" && '
                    'document.getElementById("preview").naturalWidth === 196'
                )
                await browser.shot("reading")
                await browser.run("document.getElementById('settings').click()")
                await browser.run("document.getElementById('settings-tab-home').click()")
                await browser.wait('Boolean(document.getElementById("settings-alarm-code-input"))')
                await browser.run(
                    "document.getElementById('settings-alarm-code-save')"
                    ".scrollIntoView({block: 'center'})"
                )
                await browser.shot("alarm")
                await browser.size(390, 844)
                await browser.run("location.reload()")
                await browser.wait(
                    '!document.getElementById("editor").hidden && deck?.ha === "online"'
                )
                await browser.shot("phone")
    finally:
        chrome.terminate()
        chrome.wait(timeout=10)
        shutil.rmtree(profile, ignore_errors=True)


async def main() -> None:
    if not shutil.which(CHROME):
        raise SystemExit("Chrome not found: set CHROME to its program. Nothing was changed.")
    for folder in (DECK, SHOTS):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    ha = FakeHA()
    ha.states = home()
    ha.picture = cover_art()
    await ha.start()
    with tempfile.TemporaryDirectory() as directory:
        config = Path(directory) / "keys.yaml"
        config.write_text(CONFIG.format(url=ha.url, token=TOKEN))
        deck = FakeDeck()
        bridge = DeckBridge(BridgeConfig.load(config), deck=deck)
        bridge.editor_address = lambda: "http://deckha.local:8080"
        await bridge.start()
        web = WebEditor(bridge, config, host="127.0.0.1", port=PORT)
        await web.start()
        try:
            stage = Stage(ha, deck, bridge)
            await deck_pictures(stage)
            await editor_pictures(stage)
        finally:
            await web.stop()
            await bridge.stop()
            await ha.stop()
    with tempfile.TemporaryDirectory() as directory:
        await state_pictures(directory)
        await style_pictures(directory)
    print(f"{len(list(DECK.iterdir()))} deck pictures, {len(list(SHOTS.iterdir()))} screenshots")


if __name__ == "__main__":
    asyncio.run(main())
