"""Moving, copying and the new settings through the web editor's interface."""

import pytest

from test_web import Site
from test_web_controls import send
from test_web_pages import add, view


@pytest.fixture
def site(fake_ha, tmp_path):
    return Site(fake_ha, tmp_path / "keys.yaml")


async def version(s):
    return (await view(s))["version"]


async def do(s, url, body, method="POST"):
    return await send(s, method, url, {"version": await version(s)} | body)


def place(page, index):
    return {"page": page, "index": index}


@pytest.mark.parametrize(
    "url",
    ["/api/move", "/api/copy", "/api/paste", "/api/pages/a/duplicate", "/api/pages/a/move"],
)
async def test_arranging_needs_a_session(site, url):
    async with site as s:
        before = s.path.read_text()
        status, _ = await send(s, "POST", url, {})
        assert status == 401
        assert s.path.read_text() == before


async def test_a_key_is_moved_on_the_deck(site):
    async with site as s:
        await s.sign_in()
        shown = await view(s)
        used = next(k["index"] for k in shown["keys"] if k["binding"])
        free = next(k["index"] for k in shown["keys"] if not k["binding"])
        status, body = await do(
            s, "/api/move", {"kind": "keys", "from": place("home", used), "to": place("home", free)}
        )
        assert status == 200, body
        after = await view(s)
        assert after["keys"][free]["binding"] == shown["keys"][used]["binding"]
        assert after["keys"][used]["binding"] is None
        assert free in s.bridge.config.keys


async def test_copy_then_paste_on_a_new_page(site):
    async with site as s:
        await s.sign_in()
        shown = await view(s)
        used = next(k["index"] for k in shown["keys"] if k["binding"])
        assert shown["clipboard"] is None
        status, body = await send(s, "POST", "/api/copy", {"kind": "keys"} | place("home", used))
        assert status == 200, body
        assert (await view(s))["clipboard"]["kind"] == "keys"
        added = await add(s, "Extra")
        status, body = await do(s, "/api/paste", {"kind": "keys"} | place(added, 4))
        assert status == 200, body
        page = await view(s, added)
        assert page["keys"][4]["binding"] == shown["keys"][used]["binding"]


async def test_pasting_the_wrong_kind_or_nothing_is_refused(site):
    async with site as s:
        await s.sign_in()
        status, body = await do(s, "/api/paste", {"kind": "keys"} | place("home", 4))
        assert (status, body["error"]) == (400, "Copy something first")
        used = next(k["index"] for k in (await view(s))["keys"] if k["binding"])
        await send(s, "POST", "/api/copy", {"kind": "keys"} | place("home", used))
        status, body = await do(s, "/api/paste", {"kind": "dials"} | place("home", 0))
        assert status == 400 and "key" in body["error"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"kind": "screens", "from": place("home", 0), "to": place("home", 1)},
        {"kind": "keys", "from": place("home", True), "to": place("home", 1)},
        {"kind": "keys", "from": place(3, 0), "to": place("home", 1)},
        {"kind": "keys", "from": "home", "to": place("home", 1)},
    ],
)
async def test_a_badly_asked_move_is_refused(site, body):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        status, _ = await do(s, "/api/move", body)
        assert status == 400
        assert s.path.read_text() == before


async def test_pages_are_duplicated_and_reordered(site):
    async with site as s:
        await s.sign_in()
        first = await add(s, "One")
        await add(s, "Two")
        status, copy = await do(s, f"/api/pages/{first}/duplicate", {})
        assert status == 200, copy
        names = [page["name"] for page in (await view(s))["pages"]]
        assert names == ["home", "one", copy["name"], "two"]
        status, body = await do(s, "/api/pages/two/move", {"before": "one"})
        assert status == 200, body
        names = [page["name"] for page in (await view(s))["pages"]]
        assert names == ["home", "two", "one", copy["name"]]
        status, _ = await do(s, "/api/pages/two/move", {"before": 3})
        assert status == 400


async def test_a_key_hides_and_orders_its_parts(site):
    async with site as s:
        await s.sign_in()
        shown = await view(s)
        key = next(k for k in shown["keys"] if k["binding"] and k["binding"]["entity"])
        assert (key["binding"]["hide"], key["binding"]["order"]) == ([], [])
        wanted = {"hide": ["state"], "order": ["label", "icon", "state"]}
        body = {"entity": key["binding"]["entity"]} | wanted
        status, answer = await do(s, f"/api/keys/{key['index']}", body, "PUT")
        assert status == 200, answer
        after = (await view(s))["keys"][key["index"]]
        assert {name: after["binding"][name] for name in wanted} == wanted
        assert after["stamp"] != key["stamp"]
        status, _ = await do(s, f"/api/keys/{key['index']}", body | {"hide": "state"}, "PUT")
        assert status == 400


async def test_the_values_get_a_style_and_limits(site):
    async with site as s:
        await s.sign_in()
        values = [{"entity": "sensor.power", "label": "", "icon": "", "min": 0, "max": 3000}]
        body = {"views": ["clock", "values"], "values": values, "style": "arcs", "page": "home"}
        status, answer = await do(s, "/api/window", body, "PUT")
        assert status == 200, answer
        window = (await view(s))["window"]
        assert window["style"] == "arcs"
        assert (window["values"][0]["min"], window["values"][0]["max"]) == (0, 3000)
        status, _ = await do(s, "/api/window", body | {"style": 3}, "PUT")
        assert status == 400
