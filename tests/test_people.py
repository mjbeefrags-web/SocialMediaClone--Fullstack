def test_follow_is_repeatable_and_shows_in_counts(ana, ben):
    assert ana.follow(ben) == "following"
    assert ana.follow(ben) == "following"
    profile = ana.get("users/ben").json()
    assert (profile["followers"], profile["follow"]) == (1, "following")
    assert ben.get("users/ana").json()["follows_you"] is True
    assert [u["username"] for u in ana.items("users/ben/people/followers")] == ["ana"]
    assert [n["kind"] for n in ben.items("notifications")] == ["follow"]
    ana.delete("users/ben/follow")
    assert ana.get("users/ben").json()["followers"] == 0
    assert ben.items("notifications") == []


def test_cannot_follow_yourself(ana):
    assert ana.post("users/ana/follow").status_code == 400


def test_private_account_hides_everything_until_accepted(ana, ben):
    post = ben.share("secret #hidden", location="Home")
    ben.story()
    ana.post(f"posts/{post['id']}/save")
    ben.patch("me", json={"is_private": True})

    def sees_anything():
        profile = ana.get("users/ben").json()
        return any([
            profile["can_view"], profile["has_story"], ana.items("users/ben/posts"), ana.items("feed"), ana.items("explore"),
            ana.items("tags/hidden"), ana.items("saved"), ana.get("search?q=hidden").json()["tags"], ana.get("trending").json(),
            ana.get("stories").json(), ana.get("users/ben/stories").json(), ana.get(f"posts/{post['id']}").status_code != 404,
            ana.post(f"posts/{post['id']}/like").status_code != 404, ana.get(f"posts/{post['id']}/comments").status_code != 404,
            ana.get("users/ben/people/followers").status_code != 403,
        ])

    assert not sees_anything()
    assert ana.follow(ben) == "requested"
    assert not sees_anything()
    assert ben.get("counts").json()["requests"] == 1
    assert [u["username"] for u in ben.items("follow-requests")] == ["ana"]
    assert ben.post("follow-requests/ana").status_code == 204
    assert len(ana.items("feed")) == len(ana.items("saved")) == len(ana.get("stories").json()) == 1
    assert [n["kind"] for n in ana.items("notifications")] == ["follow_accept"]


def test_declining_and_going_public(ana, ben, cleo):
    ben.patch("me", json={"is_private": True})
    ana.follow(ben)
    cleo.follow(ben)
    assert ben.delete("follow-requests/ana").status_code == 204
    assert ana.get("users/ben").json()["follow"] == "none"
    ben.patch("me", json={"is_private": False})
    assert cleo.get("users/ben").json()["follow"] == "following"
    assert ben.get("counts").json()["requests"] == 0


def test_blocking_hides_both_people_from_each_other(ana, ben, cleo):
    post = ben.share("hello @ana")
    ana.follow(ben)
    ben.follow(ana)
    shared = cleo.share("open")
    ben.post(f"posts/{shared['id']}/comments", json={"content": "from ben"})
    ben.post(f"posts/{shared['id']}/like")
    chat = ana.chat(ben)
    assert ana.post("users/ben/block").status_code == 204

    assert ben.get("users/ana").status_code == 404
    blocked = ana.get("users/ben").json()
    assert blocked["blocked"] and not blocked["can_view"] and blocked["follow"] == "none"
    assert ana.get(f"posts/{post['id']}").status_code == 404
    assert ana.get("search?q=ben").json()["people"] == [] and ben.get("search?q=ana").json()["people"] == []
    assert ana.items(f"posts/{shared['id']}/comments") == [] and ana.items(f"posts/{shared['id']}/likes") == []
    seen = ana.get(f"posts/{shared['id']}").json()
    assert (seen["comments"], seen["likes"]) == (0, 0)
    assert ana.say(chat["id"], "hi").status_code == 403 and ben.say(chat["id"], "hi").status_code == 403
    assert ana.post("users/ben/follow").status_code == 403
    assert [u["username"] for u in ana.items("me/blocked")] == ["ben"]
    ana.delete("users/ben/block")
    assert ben.get("users/ana").status_code == 200


def test_editing_a_profile(ana, ben):
    res = ana.patch("me", json={"bio": " night owl ", "website": "example.com", "username": "Ana.K"}).json()
    assert (res["bio"], res["website"], res["username"]) == ("night owl", "https://example.com", "ana.k")
    assert ana.patch("me", json={"username": "ben"}).status_code == 409
    assert ana.patch("me", json={"website": "javascript:alert(1)"}).status_code == 422


def test_suggestions_skip_people_you_follow(ana, ben, cleo):
    ana.follow(ben)
    ben.follow(cleo)
    assert [u["username"] for u in ana.get("suggestions").json()] == ["cleo"]


def test_search_treats_wildcards_as_text(ana, ben):
    assert ana.get("search", params={"q": "%"}).json()["people"] == []
    assert [u["username"] for u in ana.get("search", params={"q": "@BE"}).json()["people"]] == ["ben"]
