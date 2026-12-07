"""Open the component catalog in Chrome and run axe on it: both themes, a phone and a desktop.

Run from the root, after `npm ci --prefix tools/gui`:
    PYTHONPATH=.:tests .venv/bin/python site/scripts/check_catalog.py
It fails on any accessibility violation axe finds, and on errors in the page.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import aiohttp
from aiohttp import web
from render_images import CHROME, Browser

from conftest import TOKEN, FakeHA, wait_until
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.web.server import WebEditor

ROOT = Path(__file__).resolve().parents[2]
AXE = ROOT / "tools/gui/node_modules/axe-core/axe.min.js"
LEVELS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


async def check_page(browser, theme: str, width: int) -> list:
    await browser.size(width, 900)
    await browser.run(
        "document.documentElement.removeAttribute('data-theme');"
        f"if ('{theme}' !== 'system') document.documentElement.dataset.theme = '{theme}';"
    )
    await asyncio.sleep(0.3)
    found = await browser.run(
        f"""axe.run(document, {{runOnly: {{type: "tag", values: {LEVELS}}}}})
        .then(r => r.violations.map(v =>
          v.id + ": " + v.nodes.map(n => n.target.join(" ")).join(" | ")))"""
    )
    overflow = await browser.run("document.documentElement.scrollWidth <= innerWidth")
    return [*found, *([] if overflow else ["horizontal overflow"])]


async def main() -> int:
    if not AXE.exists():
        print("axe-core is missing: run `npm ci --prefix tools/gui`")
        return 2
    os.environ["DECKHA_CATALOG"] = "1"
    failed = 0
    ha = FakeHA()
    await ha.start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        path = Path(temporary)
        config = path / "keys.yaml"
        config.write_text(f'home_assistant:\n  url: "{ha.url}"\n  token: "{TOKEN}"\nkeys: {{}}\n')
        bridge = DeckBridge(BridgeConfig.load(config), deck=FakeDeck())
        await bridge.start()
        runner = web.AppRunner(WebEditor(bridge, config).app())
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            port = runner.addresses[0][1]
            chrome = await asyncio.create_subprocess_exec(
                CHROME, "--headless=new", "--remote-debugging-port=0",
                f"--user-data-dir={path / 'chrome'}", "--no-first-run",
                f"http://127.0.0.1:{port}/catalog",
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )  # fmt: skip
            try:
                active = path / "chrome" / "DevToolsActivePort"
                await wait_until(active.exists, seconds=15)
                debug = active.read_text().split()[0]
                async with aiohttp.ClientSession() as session:
                    async with session.get(f"http://127.0.0.1:{debug}/json/list") as reply:
                        tab = next(t for t in await reply.json() if t["type"] == "page")
                    async with session.ws_connect(tab["webSocketDebuggerUrl"]) as ws:
                        browser = Browser(ws)
                        await wait_until_ready(browser)
                        await browser.run(AXE.read_text())
                        # The checker must be able to fail: a text nobody can read must be found.
                        caught = await browser.run(
                            """(async () => {
                            const bad = document.createElement("p");
                            bad.id = "axe-self-test";
                            bad.style.cssText = "color:#ccc;background:#fff";
                            bad.textContent = "Faint text";
                            document.body.append(bad);
                            const r = await axe.run(bad, {runOnly: ["color-contrast"]});
                            bad.remove();
                            return r.violations.length > 0;
                            })()"""
                        )
                        if not caught:
                            print("  FAIL axe did not catch a faint text: the check proves nothing")
                            return 1
                        failed += await interact(browser)
                        for theme in ("system", "light", "dark"):
                            for width in (375, 1280):
                                problems = await check_page(browser, theme, width)
                                state = "FAIL" if problems else "PASS"
                                print(
                                    f"  {state} {theme} at {width}px",
                                    *problems,
                                    sep="\n    " if problems else "",
                                )
                                failed += bool(problems)
            finally:
                if chrome.returncode is None:
                    chrome.terminate()
                await asyncio.wait_for(chrome.wait(), timeout=10)
        finally:
            await runner.cleanup()
            await bridge.stop()
            await ha.stop()
    return 1 if failed else 0


def click_text(selector: str, text: str) -> str:
    return (
        f'[...document.querySelectorAll("{selector}")]'
        f'.find(b => b.textContent === "{text}").click()'
    )


KEYS = {
    "ArrowDown": 40, "ArrowUp": 38, "ArrowRight": 39, "ArrowLeft": 37,
    "Home": 36, "End": 35, "Escape": 27, "Enter": 13,
}  # fmt: skip


async def press(browser, key: str) -> None:
    code = KEYS[key]
    for kind in ("keyDown", "keyUp"):
        await browser.send(
            "Input.dispatchKeyEvent",
            type=kind, key=key, code=key, windowsVirtualKeyCode=code, nativeVirtualKeyCode=code,
        )  # fmt: skip
    await asyncio.sleep(0.15)


async def axe_now(browser) -> list:
    return await browser.run(
        f"""axe.run(document, {{runOnly: {{type: "tag", values: {LEVELS}}}}})
        .then(r => r.violations.map(v =>
          v.id + ": " + v.nodes.map(n => n.target.join(" ")).join(" | ")))"""
    )


async def interact(browser) -> int:
    """Keyboard and pointer behaviour of the components, with axe on each open state."""
    await browser.size(1280, 900)
    failures = 0

    async def expect(description: str, expression: str, axe: bool = False) -> None:
        nonlocal failures
        await asyncio.sleep(0.15)
        problems = [] if await browser.run(expression) else ["behaviour is not as expected"]
        problems += await axe_now(browser) if axe else []
        print(f"  {'FAIL' if problems else 'PASS'} {description}", *problems, sep="\n    ")
        failures += bool(problems)

    # Tabs: arrows, Home and End move the selection and the focus.
    await browser.run('document.getElementById("demo-tab-screen").focus()')
    await press(browser, "ArrowRight")
    await expect(
        "tabs: ArrowRight selects and focuses the next",
        'document.getElementById("demo-tab-pages").getAttribute("aria-selected") === "true" && '
        'document.activeElement.id === "demo-tab-pages" && '
        'document.getElementById("demo-panel-pages").hidden === false',
    )
    await press(browser, "End")
    await expect("tabs: End goes to the last", 'document.activeElement.id === "demo-tab-system"')
    await press(browser, "ArrowRight")
    await expect(
        "tabs: the last wraps to the first", 'document.activeElement.id === "demo-tab-screen"'
    )
    # Menu
    await browser.run('document.querySelector(".ds-menu-wrap button").click()')
    await expect(
        "menu: opens with the first item focused",
        'document.querySelector("[role=menu]") && '
        'document.activeElement.textContent === "Move" && '
        'document.querySelector(".ds-menu-wrap button").getAttribute("aria-expanded") === "true"',
        axe=True,
    )
    await press(browser, "ArrowDown")
    await expect(
        "menu: ArrowDown moves to the next item", 'document.activeElement.textContent === "Copy"'
    )
    await press(browser, "Escape")
    await expect(
        "menu: Escape closes it and gives the focus back",
        '!document.querySelector("[role=menu]") && '
        'document.activeElement === document.querySelector(".ds-menu-wrap button")',
    )
    # Dialog
    await browser.run(click_text("button", "Open a dialog"))
    await expect(
        "dialog: opens modal with the focus inside",
        'document.querySelector("dialog").open && '
        'document.querySelector("dialog").contains(document.activeElement)',
        axe=True,
    )
    await press(browser, "Escape")
    await expect("dialog: Escape closes it", "!document.querySelector('dialog').open")
    # Entity picker
    await browser.run('document.querySelector("[role=combobox]").focus()')
    await browser.send("Input.insertText", text="sofa")
    await expect(
        "picker: typing narrows the list",
        'document.querySelectorAll("[role=option]").length === 1 && '
        'document.querySelector("[role=combobox]").getAttribute("aria-expanded") === "true"',
        axe=True,
    )
    await press(browser, "Enter")
    await expect(
        "picker: Enter chooses the match",
        'document.getElementById("combo-value").textContent === "light.sofa" && '
        '!document.querySelector("[role=listbox]")',
    )
    await browser.run('document.querySelector("[role=combobox]").value = ""')
    await browser.run('document.querySelector("[role=combobox]").focus()')
    await browser.send("Input.insertText", text="zzz")
    await expect(
        "picker: no match says so",
        'document.querySelector(".ds-combobox-empty")?.textContent === "No match"',
        axe=True,
    )
    # Toast with an action
    await browser.run(click_text("button", "Show a toast"))
    await expect(
        "toast: shows, and its action works",
        'document.querySelectorAll(".ds-toast").length === 1',
        axe=True,
    )
    await browser.run(click_text(".ds-toast button", "Undo"))
    await expect(
        "toast: Undo is handled and the toast goes",
        '[...document.querySelectorAll(".ds-toast")].every(t => t.textContent.includes("Undone"))',
    )
    return failures


async def wait_until_ready(browser) -> None:
    async with asyncio.timeout(15):
        while not await browser.run("document.querySelectorAll('.swatch').length > 5"):  # noqa: ASYNC110
            await asyncio.sleep(0.1)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
