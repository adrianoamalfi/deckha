"""Pages and page actions over HTTP."""

import pytest

from conftest import TOKEN, wait_until
from test_web import Site
from test_web_controls import send


@pytest.fixture
def site(fake_ha, tmp_path):
    fake_ha.states["media_player.room"] = {
        "entity_id": "media_player.room",
        "state": "playing",
        "attributes": {"volume_level": 0.4},
    }
    return Site(fake_ha, tmp_path / "keys.yaml")


async def view(s: Site, page: str = "home") -> dict:
    status, body = await send(s, "GET", f"/api/deck?page={page}")
    assert status == 200, body
    assert TOKEN not in str(body)
    return body


async def add(s: Site, title: str, sub: bool = False) -> str:
    form = {"version": (await view(s))["version"], "title": title, "sub": sub}
    status, body = await send(s, "POST", "/api/pages", form)
    assert status == 200, body
    return body["name"]


async def put(s: Site, url: str, page: str, **form) -> tuple[int, dict]:
    version = (await view(s, page))["version"]
    return await send(s, "PUT", url, form | {"version": version, "page": page})


@pytest.mark.parametrize(
    ("method", "url"),
    [("POST", "/api/pages"), ("PUT", "/api/pages/home"), ("DELETE", "/api/pages/x?version=x")],
)
async def test_page_changes_need_a_session(site, method, url):
    async with site as s:
        before = s.path.read_text()
        status, _ = await send(s, method, url, {})
        assert status == 401
        assert s.path.read_text() == before


async def test_a_media_sub_page_is_made_and_filled(site):
    async with site as s:
        await s.sign_in()
        name = await add(s, "Media", sub=True)
        status, body = await put(
            s, "/api/keys/1", name, entity="media_player.room", service="media_next_track"
        )
        assert status == 200, body
        status, body = await put(s, "/api/keys/1", "home", page_to=name)
        assert status == 200, body

        shown = await view(s, name)
        assert shown["page"] == name
        assert [page["name"] for page in shown["pages"]] == ["home", name]
        assert shown["pages"][1] == {
            "name": name,
            "title": "Media",
            "named": "Media",
            "sub": True,
            "openedFrom": ["Home"],
            "icon": "",
            "dot": True,
            "watched": ["media_player.room"],
        }
        back, second = shown["keys"][0], shown["keys"][1]
        assert (back["fixed"], back["binding"]["page"]) == (True, "back")
        assert second["binding"]["service"] == "media_next_track" and second["stamp"]
        assert (await view(s))["keys"][1]["binding"]["page"] == name
        async with s.http.get(f"/api/keys/1.png?page={name}") as reply:
            picture = await reply.read()

        s.deck.press_key(1)
        await wait_until(lambda: s.bridge.page == name and s.bridge.ready)
        assert s.deck.images[1] == picture


async def test_a_page_can_redefine_a_button_and_give_it_back(site):
    async with site as s:
        await s.sign_in()
        name = await add(s, "More")
        status, body = await put(s, "/api/buttons/1", "home", page_to="next")
        assert status == 200, body
        inherited = (await view(s, name))["buttons"][1]
        assert (inherited["own"], inherited["binding"]["page"]) == (False, "next")
        status, body = await put(s, "/api/buttons/1", name, entity="scene.movie")
        assert status == 200, body
        assert (await view(s, name))["buttons"][1]["own"]
        assert (await view(s))["buttons"][1]["binding"]["page"] == "next"
        version = (await view(s))["version"]
        status, body = await send(s, "DELETE", f"/api/buttons/1?version={version}&page={name}")
        assert status == 200, body
        assert not (await view(s, name))["buttons"][1]["own"]


async def test_pages_are_renamed_and_removed(site):
    async with site as s:
        await s.sign_in()
        name = await add(s, "More")
        version = (await view(s))["version"]
        form = {"version": version, "title": "  Scenes ", "sub": False}
        status, body = await send(s, "PUT", f"/api/pages/{name}", form)
        assert status == 200, body
        assert (await view(s))["pages"][1]["title"] == "Scenes"
        await put(s, "/api/keys/2", "home", page_to=name)
        version = (await view(s))["version"]
        status, body = await send(s, "DELETE", f"/api/pages/{name}?version={version}")
        assert status == 400 and "opens this page" in body["error"]
        await send(s, "DELETE", f"/api/keys/2?version={version}")
        version = (await view(s))["version"]
        status, body = await send(s, "DELETE", f"/api/pages/{name}?version={version}")
        assert status == 200, body
        gone = await view(s, name)
        assert gone["page"] == "home" and len(gone["pages"]) == 1


async def test_only_offered_actions_can_be_chosen(site):
    async with site as s:
        await s.sign_in()
        async with s.http.get("/api/entities") as reply:
            found = {entity["id"]: entity for entity in await reply.json()}
        offered = [action["service"] for action in found["media_player.room"]["actions"]]
        assert offered[:2] == ["", "media_next_track"]
        garage = {a["service"]: a["risk"] for a in found["cover.garage"]["actions"]}
        assert garage["open_cover"] and not garage["close_cover"]
        before = s.path.read_text()
        status, body = await put(s, "/api/keys/1", "home", entity="lock.door", service="unlock")
        assert status == 400 and "not offered" in body["error"]
        assert s.path.read_text() == before


async def test_an_action_written_by_hand_survives_a_save(site):
    async with site as s:
        await s.sign_in()
        s.path.write_text(
            s.path.read_text().replace(
                "{entity: light.desk}", "{entity: light.desk, service: turn_on, transition: 3}"
            )
        )
        status, body = await put(
            s, "/api/keys/0", "home", entity="light.desk", service="turn_on", label="Desk"
        )
        assert status == 200, body
        assert "transition: 3" in s.path.read_text()


@pytest.mark.parametrize(
    ("url", "form"),
    [
        ("/api/keys/1", {"page_to": "nowhere"}),
        ("/api/keys/1", {"page_to": 3}),
        ("/api/keys/1", {"page_to": "next", "entity": "light.desk"}),
        ("/api/buttons/0", {}),
    ],
)
async def test_a_wrong_page_value_is_refused(site, url, form):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        status, body = await put(s, url, "home", **form)
        assert status == 400 and body["error"]
        assert s.path.read_text() == before
