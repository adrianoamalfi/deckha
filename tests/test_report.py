"""The diagnostics file: useful to find a problem, safe to attach to a report."""

import logging

import yaml

from conftest import TOKEN, wait_until
from deckha import report
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck

# Made up.
JWT = ".".join(  # in pieces, so that the publication scan does not take it for a real token
    (
        "ey" + "JhbGciOiJIUzI1NiJ9",
        "ey" + "Jpc3MiOiJvbGQtdG9rZW4tZm9yLXRlc3QifQ",
        "c2lnbmF0dXJlLXRlc3Q",
    )
)

LAN = "192." + "168.1.5"  # in pieces, like the token


def masker(**known):
    return report.Masker(**known)


def test_the_same_entity_keeps_the_same_stand_in():
    mask = masker(entities=["light.marios_desk", "switch.kettle"])
    text = mask.text("light.turn_on on light.marios_desk, then switch.kettle and light.marios_desk")
    assert "marios" not in text and "kettle" not in text
    assert text.startswith("light.turn_on on light.entity_")
    first = text.split(" on ")[1].split(",")[0]
    assert text.endswith(first)


def test_entities_nobody_listed_are_replaced_too_and_services_and_modules_kept():
    mask = masker()
    text = mask.text(
        "deckha.bridge.core: Cannot run media_player.media_play_pause on media_player.annas_room"
    )
    assert "annas" not in text
    assert text.startswith("deckha.bridge.core: Cannot run media_player.media_play_pause on ")


def test_names_and_pages_are_replaced_as_whole_words():
    mask = masker(names=["Mario's desk", "Studio", "TV"], pages=["kitchen"])
    text = mask.text("Mario's desk in Studio; page kitchen; Studios stay, TV too")
    assert "Mario" not in text and "kitchen" not in text and "in Studio;" not in text
    assert "Studios stay, TV too" in text  # too short to be told from ordinary words


def test_secrets_and_addresses_never_pass():
    mask = masker(secrets=[TOKEN, "http://myha.example.org:8123"])
    text = mask.text(
        f"{TOKEN} {JWT} http://myha.example.org:8123/api ws://{LAN}:8123 at 10.0.0.7, "
        "nas.local fe80::1c2a:44ff:fe21:9a0b /home/anna/deckha 21:32:10"
    )
    for hidden in (TOKEN, "eyJ", "myha", "192.168", "10.0.0.7", "nas.local", "fe80", "anna"):
        assert hidden not in text
    assert "21:32:10" in text


def test_the_setup_is_shown_without_anything_personal():
    raw = yaml.safe_load(
        """
        brightness: 60
        keys:
          "0_0": {label: Anna's lamp, icon: photos/anna.png, tap: {entity: light.annas_lamp}}
          "0_1": {page: kitchen, icon: "mdi:pot"}
          "0_2": {tap: {entity: script.say, service: turn_on, data: {message: Anna is out}}}
          "0_3": {style: gauge, adjust: color_temp, tap: {entity: light.annas_lamp}}
        pages:
          kitchen: {title: Anna's kitchen, keys: {"0_1": {page: back}}}
        auto_pages: [{entity: person.anna, state: Anna's office, page: kitchen}]
        """
    )
    shown = report.setup(raw, masker(pages=["kitchen"]))
    assert "nna" not in shown and "kitchen" not in shown and "office" not in shown
    data = yaml.safe_load(shown)
    keys = data["keys"]
    assert data["brightness"] == 60
    assert keys["0_0"]["icon"] == "(image)" and keys["0_0"]["label"] == "(hidden)"
    assert keys["0_1"]["icon"] == "mdi:pot" and keys["0_1"]["page"] in data["pages"]
    assert keys["0_2"]["tap"]["service"] == "turn_on" and keys["0_2"]["tap"]["data"] == "(hidden)"
    assert keys["0_3"]["adjust"] == "color_temp"
    assert keys["0_0"]["tap"]["entity"] == keys["0_3"]["tap"]["entity"]
    assert data["pages"][keys["0_1"]["page"]]["keys"]["0_1"]["page"] == "back"


def test_what_the_deck_says_of_itself_is_chosen_field_by_field():
    said = '{"DeviceType":"D200","Dversion":"5.3.6","SerialNumber":"ABC123456","Name":"Anna"}'
    shown = report.deck_facts(said)
    assert "D200" in shown and "5.3.6" in shown
    assert "ABC123456" not in shown and "Anna" not in shown
    assert report.deck_facts("garbage ABC123456") == "received, not understood"
    assert report.deck_facts(None) == "not received"


def test_the_log_kept_in_memory_is_bounded():
    memory = report.LogMemory(limit=3)
    logger = logging.getLogger("deckha.test.memory")
    logger.addHandler(memory)
    try:
        for number in range(5):
            logger.error("line %d %s", number, "x" * 5000)
    finally:
        logger.removeHandler(memory)
    lines = memory.lines()
    assert len(lines) == 3 and "line 4" in lines[-1]
    assert all(len(line) <= report.LINE for line in lines)


def pi(root, alarm="1"):
    files = {
        "proc/device-tree/model": "Raspberry Pi 3 Model B Rev 1.2\0",
        "etc/os-release": 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n',
        "sys/class/hwmon/hwmon1/name": "rpi_volt\n",
        "sys/class/hwmon/hwmon1/in0_lcrit_alarm": f"{alarm}\n",
        "sys/class/thermal/thermal_zone0/temp": "43470\n",
    }
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content)
    return root


async def test_the_whole_file_says_how_things_are_and_nothing_private(tmp_path, fake_ha):
    fake_ha.states["light.desk"]["attributes"]["friendly_name"] = "Anna's desk lamp"
    path = tmp_path / "keys.yaml"
    path.write_text(
        f'home_assistant: {{url: "{fake_ha.url}", token: "{TOKEN}"}}\n'
        f"# {TOKEN}\nkeys:\n  0_0: {{label: Anna, tap: {{entity: light.desk}}}}\n"
    )
    bridge = DeckBridge(BridgeConfig.load(path), deck=FakeDeck())
    memory = report.LogMemory()
    logging.getLogger().addHandler(memory)
    try:
        await bridge.start()
        await wait_until(lambda: bridge.views.get(0) == "off")
        logging.getLogger("deckha.bridge.core").error(
            "Failed light.toggle on light.desk (Anna's desk lamp) at %s", fake_ha.url
        )
        text = report.build(bridge, path, memory, root=pi(tmp_path / "pi"))
    finally:
        logging.getLogger().removeHandler(memory)
        await bridge.stop()
    for hidden in (TOKEN, "Anna", "light.desk", "127.0.0.1"):
        assert hidden not in text
    for told in (
        "DeckHA 0.3.0",
        "Raspberry Pi 3 Model B Rev 1.2",
        "Debian GNU/Linux 13",
        "Under-voltage: reported",
        "43.5",
        "Deck: connected",
        "Home Assistant: online",
        "Failed light.toggle on light.entity_",
    ):
        assert told in text, told


async def test_what_cannot_be_read_is_said_and_a_wrong_file_does_not_stop_it(tmp_path, fake_ha):
    path = tmp_path / "keys.yaml"
    path.write_text(f'home_assistant: {{url: "{fake_ha.url}", token: "{TOKEN}"}}\n')
    bridge = DeckBridge(BridgeConfig.load(path), deck=FakeDeck())
    path.write_text(f"keys: [\n# {TOKEN}")
    text = report.build(bridge, path, None, root=tmp_path / "nothing")
    assert "Model: not readable" in text and "Under-voltage: not readable" in text
    assert "cannot be read" in text and TOKEN not in text
    assert "Home Assistant: offline" in text


async def test_the_bridge_keeps_what_the_deck_says_of_itself(tmp_path, fake_ha):
    path = tmp_path / "keys.yaml"
    path.write_text(f'home_assistant: {{url: "{fake_ha.url}", token: "{TOKEN}"}}\n')
    bridge = DeckBridge(BridgeConfig.load(path), deck=FakeDeck())
    await bridge.start()
    try:
        bridge.deck.emit("device_info", {"info": '{"Dversion":"5.3.6"}'})
        await wait_until(lambda: bridge.deck_info)
        assert "Deck says: Dversion 5.3.6" in report.build(bridge, path, None, root=tmp_path)
    finally:
        await bridge.stop()


async def test_the_host_of_home_assistant_is_hidden_even_without_its_scheme(tmp_path, fake_ha):
    path = tmp_path / "keys.yaml"
    path.write_text(f'home_assistant: {{url: "http://myhassbox:8123", token: "{TOKEN}"}}\n')
    bridge = DeckBridge(BridgeConfig.load(path), deck=FakeDeck())
    memory = report.LogMemory()
    memory.handle(logging.makeLogRecord({"msg": "Cannot connect to host myhassbox:8123"}))
    assert "myhassbox" not in report.build(bridge, path, memory, root=tmp_path)


def test_a_page_called_like_a_domain_leaves_entity_ids_readable():
    mask = masker(entities=["light.desk"], pages=["light"])
    assert mask.text("light.desk on page light") == "light.entity_1 on page page_1"


async def test_a_file_that_refers_to_itself_does_not_stop_the_diagnostics(tmp_path, fake_ha):
    path = tmp_path / "keys.yaml"
    path.write_text(f'home_assistant: {{url: "{fake_ha.url}", token: "{TOKEN}"}}\n')
    bridge = DeckBridge(BridgeConfig.load(path), deck=FakeDeck())
    for wrong in ("a: &a [*a]\n", "when: 2026-13-45\n"):
        path.write_text(wrong)
        assert "cannot be read" in report.build(bridge, path, None, root=tmp_path)
