import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.main import app


def test_direct_chat_is_shared_and_counts_unread(ana, ben):
    chat = ana.chat(ben)
    assert ben.get("conversations").json() == []  # nothing sent yet
    assert ana.say(chat["id"], "hello").status_code == 201
    assert ben.chat(ana)["id"] == chat["id"]
    inbox = ben.get("conversations").json()
    assert (inbox[0]["preview"], inbox[0]["unread"], inbox[0]["group"]) == ("hello", 1, False)
    assert ben.get("counts").json()["messages"] == 1 and ana.get("counts").json()["messages"] == 0
    ben.post(f"conversations/{chat['id']}/read")
    assert ben.get("counts").json()["messages"] == 0
    last = ana.items(f"conversations/{chat['id']}/messages")[0]["id"]
    read = {m["user"]["username"]: m["last_read_id"] for m in ana.get(f"conversations/{chat['id']}").json()["members"]}
    assert read["ben"] == last


def test_outsiders_cannot_reach_a_chat(ana, ben, cleo):
    chat = ana.chat(ben)
    message = ana.say(chat["id"], "private").json()
    path = f"conversations/{chat['id']}"
    assert {
        cleo.get(path).status_code, cleo.get(f"{path}/messages").status_code, cleo.say(chat["id"], "hi").status_code,
        cleo.post(f"{path}/read").status_code, cleo.put(f"messages/{message['id']}/reaction", json={"emoji": "🔥"}).status_code,
        cleo.delete(f"messages/{message['id']}").status_code,
    } == {404}


def test_groups(ana, ben, cleo):
    chat = ana.chat(ben, cleo, title="Night walks")
    assert chat["group"] and len(chat["members"]) == 3
    assert ben.get("conversations").json()[0]["title"] == "Night walks"
    ben.say(chat["id"], "hi all")
    assert ana.get("conversations").json()[0]["preview"] == "ben: hi all"
    assert cleo.delete(f"conversations/{chat['id']}/members/me").status_code == 204
    assert cleo.get(f"conversations/{chat['id']}").status_code == 404
    assert ben.patch(f"conversations/{chat['id']}", json={"title": "Two owls"}).json()["title"] == "Two owls"
    assert len(ben.post(f"conversations/{chat['id']}/members", json={"usernames": ["cleo"]}).json()["members"]) == 3


def test_blocked_people_cannot_be_added_to_groups(ana, ben, cleo):
    ben.post("users/ana/block")
    assert ana.post("conversations", json={"usernames": ["ben", "cleo"]}).status_code == 404


def test_photo_reply_reaction_and_unsend(ana, ben):
    chat = ana.chat(ben)["id"]
    first = ana.say(chat, media_id=ana.upload()).json()
    file = settings.media_dir / first["media"]["url"].removeprefix("/media/")
    reply = ben.say(chat, "nice", reply_to_id=first["id"]).json()
    assert reply["reply_to"]["text"] == "Sent a photo"
    ben.put(f"messages/{first['id']}/reaction", json={"emoji": "🔥"})
    ben.put(f"messages/{first['id']}/reaction", json={"emoji": "👏"})
    assert ana.items(f"conversations/{chat}/messages")[1]["reactions"] == [{"emoji": "👏", "username": "ben"}]
    assert ben.delete(f"messages/{first['id']}").status_code == 403
    assert ana.delete(f"messages/{first['id']}").status_code == 204
    gone = ben.items(f"conversations/{chat}/messages")
    assert gone[1]["unsent"] and gone[1]["media"] is None and gone[0]["reply_to"]["text"] == "Message unsent"
    assert not file.exists()


def test_message_rules(ana, ben, cleo):
    chat, other = ana.chat(ben)["id"], ana.chat(cleo)["id"]
    elsewhere = ana.say(other, "secret").json()["id"]
    assert ana.say(chat, "  ").status_code == 400
    assert ana.say(chat, "x", reply_to_id=elsewhere).status_code == 400
    assert ana.post("conversations", json={"usernames": ["ana"]}).status_code == 404


def test_shared_private_post_stays_hidden(ana, ben, cleo):
    cleo.patch("me", json={"is_private": True})
    ana.follow(cleo)
    cleo.post("follow-requests/ana")
    post = cleo.share("just for friends")
    chat = ana.chat(ben)["id"]
    sent = ana.say(chat, post_id=post["id"]).json()
    assert sent["post"]["id"] == post["id"]
    got = ben.items(f"conversations/{chat}/messages")[0]
    assert got["post"] is None and got["attachment"] == "post"


def test_story_reply(ana, ben):
    story = ben.story()
    chat = ana.chat(ben)["id"]
    ana.say(chat, "wow", story_id=story["id"])
    assert ben.items(f"conversations/{chat}/messages")[0]["story"]["id"] == story["id"]


def test_live_updates(ana, ben, cleo):
    chat = ana.chat(ben)["id"]
    with TestClient(app) as live:
        with live.websocket_connect("/api/ws") as theirs, live.websocket_connect("/api/ws") as hers:
            for socket, person in ((theirs, ben), (hers, cleo)):
                socket.send_json({"token": person.token})
                assert socket.receive_json() == {"type": "ready"}
            headers = {"Authorization": f"Bearer {ana.token}"}
            live.post(f"/api/conversations/{chat}/messages", json={"content": "hi"}, headers=headers)
            assert theirs.receive_json() == {"type": "message", "conversation_id": chat}
            # Cleo isn't in the chat, so typing there goes nowhere; the follow is the first thing Ben hears.
            hers.send_json({"type": "typing", "conversation_id": chat})
            live.post("/api/users/ben/follow", headers=headers)
            assert theirs.receive_json() == {"type": "activity"}


def test_live_updates_need_a_sign_in():
    with TestClient(app) as live, live.websocket_connect("/api/ws") as socket:
        socket.send_json({"token": "nope"})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
