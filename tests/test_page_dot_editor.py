"""Page icons and dots set from the editor, with the file left as the user wrote it."""

import pytest
import yaml

from conftest import TOKEN, wait_until
from deckha import report
from deckha.bridge.config import HOME
from deckha.web.store import ConfigStore, PageForm
from test_store_pages import SOURCE
from test_web_controls import send
from test_web_pages import add, site, view  # noqa: F401 (fixture)


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "keys.yaml"
    file.write_text(SOURCE)
    return file


def save(path, name: str, **fields):
    store = ConfigStore(path)
    form = PageForm(**({"title": "Media", "sub": True} | fields))
    return store.save_page(name, form, store.read().version)


def test_an_icon_and_chosen_entities_are_written_beside_the_page_name(path):
    config = save(path, "media", icon="mdi:music", dot=["light.desk", "cover.living"])
    added = '    icon: "mdi:music"\n    dot: [light.desk, cover.living]\n'
    written = path.read_text()
    assert "    sub: true\n" + added in written
    assert written.replace(added, "") == SOURCE
    assert config.dot_on("media") == ("light.desk", "cover.living")


def test_never_and_automatic(path):
    assert save(path, "media", dot=False).dot_on("media") == ()
    assert "    dot: false\n" in path.read_text()
    assert save(path, "media", dot=True).dot_on("media") is None
    assert path.read_text() == SOURCE


def test_a_form_that_says_nothing_of_them_leaves_them(path):
    save(path, "media", icon="mdi:music", dot=["light.desk"])
    before = path.read_text()
    save(path, "media")
    assert path.read_text() == before
    config = save(path, "media", icon="", dot=True)
    assert config.icon_on("media") is None and path.read_text() == SOURCE


@pytest.mark.parametrize(
    "written", ["dot: true", "dot: off", "dot: [light.desk]", "dot:\n      - light.desk"]
)
def test_what_was_written_by_hand_can_be_changed(path, written):
    path.write_text(SOURCE.replace("    sub: true\n", f"    sub: true\n    {written}\n"))
    assert save(path, "media", dot=["switch.pump"]).dot_on("media") == ("switch.pump",)
    assert "# volume" in path.read_text()


def test_the_first_page_gets_and_loses_a_section_for_them(path):
    config = save(path, HOME, title="", sub=False, icon="mdi:home", dot=False)
    assert (config.icon_on(HOME), config.dot_on(HOME)) == ("mdi:home", ())
    config = save(path, HOME, title="", sub=False, icon="mdi:home", dot=True)
    assert (config.icon_on(HOME), config.dot_on(HOME)) == ("mdi:home", None)
    save(path, HOME, title="", sub=False, icon="", dot=True)
    assert path.read_text() == SOURCE


def test_saving_the_untouched_first_page_changes_nothing(path):
    save(path, HOME, title="", sub=False, icon="", dot=True)
    assert path.read_text() == SOURCE


@pytest.mark.parametrize(
    ("fields", "complaint"),
    [
        ({"icon": "sofa.png"}, "mdi:"),
        ({"icon": "mdi:no-such-icon"}, "icon"),
        ({"dot": []}, "at least one"),
        ({"dot": ["desk"]}, "entity"),
        ({"dot": "yes"}, "dot"),
    ],
)
def test_a_wrong_form_changes_nothing(path, fields, complaint):
    with pytest.raises(ValueError, match=complaint):
        save(path, "media", **fields)
    assert path.read_text() == SOURCE


def test_a_copy_of_a_page_has_its_icon_and_dot(path):
    save(path, "media", icon="mdi:music", dot=False)
    save(path, HOME, title="", sub=False, icon="mdi:home", dot=["light.desk"])
    store = ConfigStore(path)
    for original in ("media", HOME):
        config, name = store.duplicate_page(original, store.read().version)
        assert config.icon_on(name) == config.icon_on(original)
        assert config.dot_on(name) == config.dot_on(original)


def test_diagnostics_do_not_name_the_chosen_entities():
    raw = {"pages": {"media": {"icon": "mdi:music", "dot": ["cover.secret_door"]}}}
    mask = report.Masker([], ["cover.secret_door"], [], ["media"])
    shown = yaml.safe_load(report.setup(raw, mask))
    assert "secret_door" not in str(shown)
    assert "mdi:music" in str(shown)


async def test_the_editor_reads_and_saves_them(site, fake_ha):  # noqa: F811
    async with site as s:
        await s.sign_in()
        name = await add(s, "Media", sub=True)
        first = next(p for p in (await view(s))["pages"] if p["name"] == name)
        assert (first["icon"], first["dot"], first["watched"]) == ("", True, [])
        form = {"version": (await view(s))["version"], "title": "Media", "sub": True}
        form |= {"icon": "mdi:music", "dot": ["light.desk"]}
        status, body = await send(s, "PUT", f"/api/pages/{name}", form)
        assert status == 200, body
        shown = next(p for p in (await view(s))["pages"] if p["name"] == name)
        assert (shown["icon"], shown["dot"]) == ("mdi:music", ["light.desk"])
        assert shown["watched"] == ["light.desk"]
        key = {"version": (await view(s))["version"], "page": "home", "entity": ""}
        status, body = await send(s, "PUT", "/api/keys/3", key | {"page_to": name})
        assert status == 200, body
        before = s.bridge.stamp(3)
        await fake_ha.change("light.desk", "on")
        await wait_until(lambda: s.bridge.stamp(3) != before)
        assert TOKEN not in str(await view(s))


@pytest.mark.parametrize(
    "wrong", [{"dot": "yes"}, {"dot": [1]}, {"dot": 1}, {"icon": 3}, {"dot": []}]
)
async def test_the_editor_refuses_wrong_settings(site, wrong):  # noqa: F811
    async with site as s:
        await s.sign_in()
        name = await add(s, "Media", sub=True)
        before = s.path.read_text()
        form = {"version": (await view(s))["version"], "title": "Media", "sub": True}
        status, body = await send(s, "PUT", f"/api/pages/{name}", form | wrong)
        assert status == 400, body
        assert s.path.read_text() == before
