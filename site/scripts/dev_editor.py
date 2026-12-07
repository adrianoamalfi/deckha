"""Run the editor on this machine against a simulated deck and Home Assistant, to look at it.

PYTHONPATH=.:tests .venv/bin/python site/scripts/dev_editor.py [port]
The sign-in code is written to /tmp/deckha-dev-code when it is asked for. Nothing here touches a
real deck or a real Home Assistant, and the "latest release" is made up.
"""

import asyncio
import sys
import tempfile
from pathlib import Path

from render_images import home

from conftest import TOKEN, FakeHA
from deckha import report, update
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import CodePanel, DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.web.server import WebEditor


async def main(port: int) -> None:
    ha = FakeHA()
    ha.states = home()
    await ha.start()
    with tempfile.TemporaryDirectory() as temporary:
        config = Path(temporary) / "keys.yaml"
        config.write_text(
            f'home_assistant:\n  url: "{ha.url}"\n  token: "{TOKEN}"\n'
            "keys:\n  0_0:\n    label: Desk\n    tap: {entity: light.desk}\n"
        )
        bridge = DeckBridge(BridgeConfig.load(config), deck=FakeDeck())
        memory = report.LogMemory()
        import logging

        logging.getLogger().addHandler(memory)
        logging.getLogger().setLevel(logging.INFO)
        await bridge.start()
        editor = WebEditor(bridge, config, host="127.0.0.1", port=port, memory=memory)
        editor.updates = update.Updates("0.3.0", "http://127.0.0.1:9/none")
        editor.updates._answer = editor.updates._state(
            update.Release(
                "9.9.9", "v9.9.9", True, "https://github.com/adrianoamalfi/deckha/releases", ""
            )
        )
        editor.updates._at = 1e12
        await editor.start()
        print(f"Editor on http://127.0.0.1:{port}/", flush=True)
        last = None
        while True:
            if isinstance(bridge.panel, CodePanel) and bridge.panel.code != last:
                last = bridge.panel.code
                await asyncio.to_thread(Path("/tmp/deckha-dev-code").write_text, last)
            await asyncio.sleep(0.3)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8765))
