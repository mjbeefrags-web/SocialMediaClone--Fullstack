import pytest

from app.config import settings
from app.models import User
from app.oauth2 import hash_password
from tests.conftest import PASSWORD


def login(client, username, password=PASSWORD):
    return client.post("auth/login", data={"username": username, "password": password})


@pytest.mark.parametrize("who", ["ana", "ANA", "ana@example.com", "Ana@Example.com"])
def test_sign_in_with_username_or_email(client, ana, who):
    res = login(client, who)
    assert res.status_code == 200
    me = client.get("me", headers={"Authorization": f"Bearer {res.json()['access_token']}"}).json()
    assert me["username"] == "ana" and "password" not in me


@pytest.mark.parametrize("who,password", [("ana", "wrong-password"), ("nobody", PASSWORD)])
def test_wrong_details_are_refused(client, ana, who, password):
    assert login(client, who, password).status_code == 403


def test_repeated_failures_are_slowed_down(client, ana):
    for _ in range(10):
        login(client, "ana", "wrong-password")
    assert login(client, "ana").status_code == 429


@pytest.mark.parametrize("change", [
    {"username": "ana"}, {"username": "ANA"}, {"email": "ANA@example.com"},
])
def test_duplicates_are_refused(client, ana, change):
    body = {"email": "new@example.com", "username": "new.person", "password": PASSWORD} | change
    assert client.post("auth/register", json=body).status_code == 409


@pytest.mark.parametrize("change", [
    {"username": "a"}, {"username": "has space"}, {"username": ".dot"}, {"username": "a..b"},
    {"email": "nope"}, {"password": "short"}, {"password": "é" * 40},
])
def test_bad_details_are_refused(client, change):
    body = {"email": "new@example.com", "username": "new.person", "password": PASSWORD} | change
    assert client.post("auth/register", json=body).status_code == 422


def test_accounts_from_the_old_app_can_still_sign_in(client, db):
    db.add(User(email="Old.User@Example.com", username="old.user", password=hash_password("old")))
    db.commit()
    assert login(client, "old.user@example.com", "old").status_code == 200


def test_changing_password_signs_out_other_sessions(client, ana):
    assert ana.post("auth/password", json={"current": "wrong", "new": "another-pass-2"}).status_code == 403
    res = ana.post("auth/password", json={"current": PASSWORD, "new": "another-pass-2"})
    assert ana.get("me").status_code == 401
    assert ana.get("me", headers={"Authorization": f"Bearer {res.json()['access_token']}"}).status_code == 200


def test_everything_needs_a_sign_in(client):
    for path in ("me", "feed", "posts/1", "users/ana", "conversations", "notifications", "stories", "explore"):
        assert client.get(path).status_code == 401, path


def test_deleting_an_account(client, ana, ben):
    post = ana.share("bye")
    ana.say(ana.chat(ben)["id"], "hello")
    assert ana.post("me/delete", json={"password": "wrong"}).status_code == 403
    assert ana.post("me/delete", json={"password": PASSWORD}).status_code == 204
    assert ana.get("me").status_code == 401
    assert ben.get("users/ana").status_code == 404 and ben.get(f"posts/{post['id']}").status_code == 404


def test_wrong_guesses_behind_a_proxy_only_block_the_visitor_who_made_them(client, ana, monkeypatch):
    monkeypatch.setattr(settings, "client_ip_header", "X-Real-IP")

    def attempt(address, password):
        form = {"username": "ana", "password": password}
        return client.post("auth/login", data=form, headers={"X-Real-IP": address}).status_code

    assert [attempt("203.0.113.1", "wrong-password") for _ in range(11)] == [403] * 10 + [429]
    assert attempt("203.0.113.2", PASSWORD) == 200


def test_visitor_address_header_is_ignored_without_a_proxy(client, ana):
    codes = [
        client.post("auth/login", data={"username": "ana", "password": "wrong-password"}, headers={"X-Real-IP": f"203.0.113.{i}"}).status_code
        for i in range(11)
    ]
    assert codes[-1] == 429


def test_health_check_answers_without_signing_in(client):
    res = client.get("health")
    assert res.status_code == 200 and res.json() == {"status": "ok"}
