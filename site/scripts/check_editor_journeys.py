"""Verify the editor in Chrome against the simulated deck and Home Assistant.

Run from the root: PYTHONPATH=.:tests .venv/bin/python site/scripts/check_editor_journeys.py
Set CHROME if the browser is installed outside the default macOS location.
"""

import asyncio
import json
import subprocess
import tempfile
from pathlib import Path

import aiohttp
from aiohttp import web
from render_images import CHROME, Browser, home

from conftest import TOKEN, FakeHA, wait_until
from deckha.bridge.codes import AlarmCodes
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import CodePanel, DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.web.server import WebEditor


async def expect(browser, expression, description):
    try:
        async with asyncio.timeout(12):
            while not await browser.run(expression):  # noqa: ASYNC110 - browser polling
                await asyncio.sleep(0.08)
    except TimeoutError as error:
        raise AssertionError(description) from error
    print(f"  PASS {description}", flush=True)


async def click(browser, selector, mobile):
    point = await browser.run(
        f"""(() => {{
            const node = document.querySelector({json.dumps(selector)});
            node.scrollIntoView({{block: "center"}});
            const box = node.getBoundingClientRect();
            return [box.x + box.width / 2, box.y + box.height / 2];
        }})()"""
    )
    x, y = point
    if mobile:
        await browser.send(
            "Input.dispatchTouchEvent", type="touchStart", touchPoints=[dict(x=x, y=y)]
        )
        await browser.send("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
    else:
        for event in ("mousePressed", "mouseReleased"):
            await browser.send(
                "Input.dispatchMouseEvent", type=event, x=x, y=y, button="left", clickCount=1
            )


AXE = Path(__file__).resolve().parents[2] / "tools/gui/node_modules/axe-core/axe.min.js"
LEVELS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


async def accessible(browser, description):
    """axe on the page as it is, in the light and in the dark theme."""
    if not AXE.exists():
        print(f"  SKIP accessibility of {description}: run `npm ci --prefix tools/gui`", flush=True)
        return
    if not await browser.run("typeof axe !== 'undefined'"):
        await browser.run(AXE.read_text())
    for theme in ("light", "dark"):
        await browser.run(f"document.documentElement.dataset.theme = '{theme}'")
        await asyncio.sleep(0.2)
        found = await browser.run(
            f"""axe.run(document, {{runOnly: {{type: "tag", values: {LEVELS}}}}})
            .then(r => r.violations.map(v =>
              v.id + ": " + v.nodes.map(n => n.target.join(" ")).join(" | ")))"""
        )
        if found:
            raise AssertionError(f"{description} ({theme}): " + "; ".join(found))
    await browser.run("document.documentElement.removeAttribute('data-theme')")
    print(f"  PASS accessibility of {description}", flush=True)


async def journey(browser, bridge, ha, config, width):
    mobile = width < 780
    await browser.size(width, 860)
    await expect(
        browser, '!$("pair").hidden && Boolean($("ask")) && Boolean($("code"))', "pairing screen"
    )
    await accessible(browser, "the sign-in page")
    await click(browser, "#ask", mobile)
    await wait_until(lambda: isinstance(bridge.panel, CodePanel))
    await browser.run(
        f'$("code").value = {json.dumps(bridge.panel.code)}; '
        '$("code").dispatchEvent(new Event("input", { bubbles: true }))'
    )
    await click(browser, "#code-form button", mobile)
    await expect(browser, '$("editor").classList.contains("setup")', "initial connection settings")
    await browser.run(
        f'for (const [id, text] of [["url", {json.dumps(ha.url)}], '
        f'["token", {json.dumps(TOKEN)}]]) '
        '{ $(id).value = text; $(id).dispatchEvent(new Event("input", { bubbles: true })); }'
    )
    await click(browser, "#connection-form .save", mobile)
    await expect(browser, '!$("first-key").hidden', "first key prompt after connecting")
    await click(browser, "#start-key", mobile)
    await expect(
        browser,
        'document.activeElement === $("entity") && !$("first-key-hint").hidden',
        "first key inspector and entity focus",
    )
    await accessible(browser, "the editor with a key open")
    await browser.run(
        'document.querySelector("#parts").closest("details").open = true; '
        'const down = document.querySelector("#parts [data-part=state] .down"); '
        "down.focus(); down.click()"
    )
    await expect(
        browser,
        'document.activeElement.classList.contains("down") && '
        'document.querySelector("#parts .part").dataset.part === "icon"',
        "moving a part of the key keeps the focus on its button",
    )
    await browser.run('document.querySelector("#parts [data-part=state] .up").click()')
    await browser.run(
        '$("entity").value = "light.desk"; '
        '$("entity").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await expect(
        browser,
        '$("entity").getAttribute("role") === "combobox" && '
        'document.querySelectorAll("[role=option]").length > 0 && '
        '$("entity").getAttribute("aria-expanded") === "true"',
        "the entity picker lists matches while typing",
    )
    await expect(
        browser,
        'Boolean($("preview").getAttribute("src")) && '
        "document.documentElement.scrollWidth <= innerWidth",
        "rendered preview and no horizontal overflow",
    )
    await browser.run(
        '$("entity").value = "alarm_control_panel.house"; '
        '$("entity").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await expect(browser, 'Boolean($("alarm-code-input"))', "an alarm panel asks for its code")
    await browser.run(
        "window.auditFetch = window.fetch; "
        'window.fetch = (...args) => String(args[0]).startsWith("/api/entities") '
        '? Promise.reject(new Error("Entity catalogue unavailable")) : auditFetch(...args)'
    )
    await browser.run(
        '$("alarm-code-input").value = "2468"; '
        '$("alarm-code-input").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await click(browser, "#alarm-code-save", mobile)
    await expect(browser, 'Boolean($("alarm-code-clear"))', "the alarm code is saved")
    await expect(
        browser,
        '$("alarm-code").querySelector("[role=status]").textContent === "Code saved."',
        "saving a code updates the current panel without reloading the entity catalogue",
    )
    await browser.run("window.fetch = auditFetch; delete window.auditFetch")
    assert AlarmCodes(config.parent).get("alarm_control_panel.house") == "2468"
    assert "2468" not in config.read_text()
    await expect(
        browser,
        '$("alarm-code-input").value === "" && !document.body.innerHTML.includes("2468")',
        "the alarm code is never shown back",
    )
    await click(browser, "#alarm-code-clear", mobile)
    await expect(browser, '!$("alarm-code-clear")', "the alarm code is removed")
    assert AlarmCodes(config.parent).get("alarm_control_panel.house") is None
    written = config.read_text()
    await browser.run(
        '$("alarm-code-input").value = "1357"; '
        '$("alarm-code-input").dispatchEvent(new Event("input", {bubbles:true})); '
        '$("alarm-code-input").focus()'
    )
    await asyncio.sleep(0.2)
    for kind, text in (("keyDown", "\r"), ("keyUp", "")):
        await browser.send(
            "Input.dispatchKeyEvent",
            type=kind, key="Enter", code="Enter", windowsVirtualKeyCode=13, text=text,
        )  # fmt: skip
    await expect(
        browser, 'Boolean($("alarm-code-clear"))', "Enter in the code field saves the code"
    )
    assert AlarmCodes(config.parent).get("alarm_control_panel.house") == "1357"
    assert config.read_text() == written, "Enter in the code field wrote the key"
    await click(browser, "#alarm-code-clear", mobile)
    await expect(browser, '!$("alarm-code-clear")', "that code is removed again")
    await browser.run(
        '$("entity").value = "light.desk"; '
        '$("entity").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await expect(
        browser,
        'getComputedStyle(document.querySelector("#key-form .ds-cards span")).paddingTop !== "0px"',
        "components keep their spacing over the page reset",
    )
    await browser.run(
        '$("key-show").value = "binary_sensor.hall_door"; '
        '$("key-show").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await expect(
        browser,
        'document.querySelector("#key-form").textContent.includes("Hall door (binary_sensor)")',
        "a key can show another entity than the one it acts on",
    )
    await expect(
        browser,
        'document.querySelector("#key-form input[name=style][value=gauge]").disabled',
        "a key that shows another entity offers no level",
    )
    await browser.run(
        '$("entity").value = ""; $("entity").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await expect(browser, '!$("entity-extras")', "a key that only shows asks nothing of a press")
    await browser.run(
        '$("entity").value = "light.desk"; '
        '$("entity").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await browser.run(
        '$("key-show").value = ""; $("key-show").dispatchEvent(new Event("input", {bubbles:true}))'
    )
    await browser.run(
        """window.network = { puts: 0, rejectRead: false, hold: true, rejectEntities: false };
        const realFetch = window.fetch.bind(window);
        window.fetch = async (url, opts) => {
          if (url === "/api/keys/0" && opts?.method === "PUT") {
            network.puts++;
            while (network.hold) await new Promise(resolve => setTimeout(resolve, 40));
            const response = await realFetch(url, opts);
            if (response.ok && network.puts === 1) network.rejectRead = true;
            return response;
          }
          if (url.startsWith("/api/deck?") && network.rejectRead) throw new Error("offline");
          if (url.startsWith("/api/deck?") && network.states) {
            const response = await realFetch(url, opts);
            const body = await response.json();
            return Response.json({...body, ...network.states});
          }
          if (url.startsWith("/api/entities") && network.rejectEntities) throw new Error("offline");
          if (url.startsWith("/api/update")) return Response.json({current: "0.3.0", newer: true,
            problem: "", latest: {version: "9.9.9", tag: "v9.9.9", prerelease: true,
            url: "https://github.com/adrianoamalfi/deckha/releases/tag/v9.9.9", notes: ""}});
          return realFetch(url, opts);
        };"""
    )
    await click(browser, "#key-form .save", mobile)
    await expect(browser, '!$("saving").hidden && network.puts === 1', "saving in progress")
    await browser.run("network.hold = false")
    await expect(
        browser,
        '!$("retry-save-status").hidden && '
        '$("save-recovery-text").textContent.startsWith("Configuration saved.")',
        "successful write with a failed read",
    )
    assert BridgeConfig.load(config).keys[0].tap["entity"] == "light.desk"
    await browser.run("network.rejectRead = false")
    await click(browser, "#retry-save-status", mobile)
    await expect(
        browser,
        '$("save-recovery").hidden && network.puts === 1 && '
        'shownMessage() === "Configuration saved."',
        "status retry reads without repeating the write",
    )
    await browser.run(
        """$("label").value = "My draft";
        $("label").dispatchEvent(new Event("input", {bubbles:true}));"""
    )
    original = config.read_text()
    assert "light.desk" in original
    config.write_text(original.replace("light.desk", "light.sofa"))
    await click(browser, "#key-form .save", mobile)
    await expect(
        browser,
        '!$("keep-draft").hidden && $("saved-changes").textContent.includes("light.sofa") && '
        '$("label").value === "My draft"',
        "conflict shows the saved value and preserves the draft",
    )
    assert BridgeConfig.load(config).keys[0].tap["entity"] == "light.sofa"
    await click(browser, "#keep-draft", mobile)
    await click(browser, "#key-form .save", mobile)
    await expect(browser, 'shownMessage() === "Configuration saved."', "explicit save after review")
    assert BridgeConfig.load(config).keys[0].label == "My draft"
    await browser.run(
        """$("label").value = "Discard this";
        $("label").dispatchEvent(new Event("input", {bubbles:true}));"""
    )
    config.write_text(config.read_text().replace("My draft", "Saved elsewhere"))
    await click(browser, "#key-form .save", mobile)
    await expect(browser, '!$("load-saved").hidden', "another concurrent change detected")
    await click(browser, "#load-saved", mobile)
    await expect(
        browser,
        '$("save-recovery").hidden && $("label").value === "Saved elsewhere" && !dirty',
        "discard draft loads the saved version",
    )
    if mobile:
        await click(browser, "#close", mobile)
    else:
        await browser.run('$("close").click()')
    await expect(browser, '$("first-key").hidden', "configured deck skips onboarding")
    await expect(
        browser,
        '!$("page-summary").hidden && $("title").textContent === "Home" && '
        '$("sum-keys").textContent.startsWith("1 of")',
        "nothing chosen shows the open page",
    )
    await click(browser, "#window", mobile)
    await expect(
        browser,
        '!$("window-form").hidden && $("title").textContent === "Wide window" && '
        'document.querySelectorAll("#values > details").length === 3 && '
        'document.querySelectorAll("input[name=view]").length === 4',
        "the wide window form has its three values and four views",
    )
    await accessible(browser, "the wide window form")
    await browser.run('$("dials").children[0].click()')
    await expect(
        browser,
        '!$("dial-form").hidden && Boolean($("turn")) && Boolean($("step")) && '
        'document.querySelectorAll("input[name=press]").length === 3',
        "the knob form has its fields",
    )
    await accessible(browser, "the knob form")
    await browser.run('$("buttons").children[0].click()')
    await expect(
        browser,
        '!$("button-form").hidden && Boolean($("button-entity")) && Boolean($("button-label"))',
        "the button form has its fields",
    )
    await accessible(browser, "the button form")
    await browser.run('$("window").click()')
    if mobile:
        await click(browser, "#close", mobile)
    else:
        await browser.run('$("close").click()')
    await browser.run('network.states = {deck:false, ha:"offline"}; refresh()')
    await expect(
        browser,
        '$("deck-status").textContent === "Deck not connected" && '
        '$("ha-status").textContent === "Home Assistant offline" && !$("reconnect").hidden',
        "independent deck and Home Assistant outages",
    )
    await click(browser, "#reconnect", mobile)
    await expect(
        browser,
        '!$("settings-view").hidden && document.activeElement === $("url")',
        "recovery opens and focuses connection settings",
    )
    await click(browser, "#settings-tab-system", mobile)
    await expect(
        browser,
        '!$("backup").hidden && !$("diagnostics").hidden && $("connection-form").hidden '
        '&& $("brightness-form").hidden && document.documentElement.scrollWidth <= innerWidth',
        "System tab shows backup and diagnostics only",
    )
    await expect(
        browser,
        '$("host-facts").children.length > 5 && $("log-lines").textContent.length > 0 '
        '&& $("restart").hidden',
        "System tab shows the host state, the log and no restart outside the service",
    )
    await expect(
        browser,
        "document.documentElement.scrollWidth <= document.documentElement.clientWidth",
        "System tab does not scroll sideways",
    )
    await expect(
        browser,
        '!$("version-new").hidden && '
        '$("version-steps").textContent.endsWith("git checkout v9.9.9 && sudo ./install.sh") && '
        '$("version-state").textContent.includes("Version 9.9.9 is available")',
        "System tab offers the newer release with the steps to install it",
    )
    await accessible(browser, "the System tab")
    await click(browser, "#settings-tab-home", mobile)
    await expect(
        browser,
        'Boolean($("settings-alarm-code-input")) && !$("alarm-settings").hidden',
        "Home Assistant settings manage the alarm code independently of key bindings",
    )
    await accessible(browser, "Home Assistant settings with alarm code management")
    await click(browser, "#settings-tab-pages", mobile)
    await expect(
        browser,
        '!$("behaviour-form").hidden && !$("home-after").closest(".ds-tabpart").hidden '
        '&& $("screen-part").hidden',
        "Pages tab shows page behaviour and the shared save",
    )
    if mobile:
        await click(browser, "#close", mobile)
    else:
        await browser.run('$("close").click()')
    await browser.run("network.states = null; network.rejectEntities = true; refresh()")
    await expect(browser, '!$("retry-entities").hidden', "entity list error has a retry action")
    await browser.run("network.rejectEntities = false")
    await click(browser, "#retry-entities", mobile)
    await expect(
        browser,
        'entityState === "ready" && $("retry-entities").hidden && entities.size > 0',
        "entity retry restores selectable entities",
    )
    valid = config.read_text()
    config.write_text("invalid: [")
    await browser.run("refresh()")
    await expect(
        browser,
        '!$("banner").hidden && !$("retry-deck").hidden && !deck.version',
        "invalid YAML blocks saves and explains recovery",
    )
    config.write_text(valid)
    await click(browser, "#retry-deck", mobile)
    await expect(
        browser, '$("banner").hidden && Boolean(deck.version)', "valid YAML restores editing"
    )


async def check(width):
    print(f"Chrome at {width} CSS pixels", flush=True)
    ha = FakeHA()
    ha.states = home()
    await ha.start()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            path = Path(temporary)
            config = path / "keys.yaml"
            config.write_text("keys: {}\n")
            bridge = DeckBridge(BridgeConfig.load(config), deck=FakeDeck())
            bridge.editor_address = lambda: "http://127.0.0.1"
            await bridge.start()
            try:
                editor = WebEditor(bridge, config)
                runner = web.AppRunner(editor.app())
                await runner.setup()
                try:
                    await web.TCPSite(runner, "127.0.0.1", 0).start()
                    port = runner.addresses[0][1]
                    await with_chrome(path, port, bridge, ha, config, width)
                finally:
                    await runner.cleanup()
            finally:
                await bridge.stop()
    finally:
        await ha.stop()


async def with_chrome(path, port, bridge, ha, config, width):
    chrome = await asyncio.create_subprocess_exec(
        CHROME,
        "--headless=new",
        "--remote-debugging-port=0",
        f"--user-data-dir={path / 'chrome'}",
        "--no-first-run",
        f"http://127.0.0.1:{port}/",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        active = path / "chrome" / "DevToolsActivePort"
        await wait_until(active.exists, seconds=15)
        debug_port = active.read_text().split()[0]
        async with aiohttp.ClientSession() as session:
            async with session.get(f"http://127.0.0.1:{debug_port}/json/list") as response:
                tab = next(tab for tab in await response.json() if tab["type"] == "page")
            async with session.ws_connect(tab["webSocketDebuggerUrl"]) as websocket:
                await journey(Browser(websocket), bridge, ha, config, width)
    finally:
        if chrome.returncode is None:
            chrome.terminate()
        await asyncio.wait_for(chrome.wait(), timeout=10)


async def main():
    for width in (1280, 375):
        await check(width)


if __name__ == "__main__":
    asyncio.run(main())
