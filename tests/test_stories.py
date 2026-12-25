from datetime import timedelta

from sqlalchemy import update

from app.models import Story
from app.views import now


def expire(db):
    db.execute(update(Story).values(expires_at=now() - timedelta(minutes=1)))
    db.commit()


def test_tray_views_and_likes(ana, ben, cleo):
    ana.follow(ben)
    story = ben.story()
    cleo.story()
    tray = ana.get("stories").json()
    assert [g["user"]["username"] for g in tray] == ["ben"] and tray[0]["seen"] is False
    assert tray[0]["stories"][0]["views"] is None
    for _ in range(2):
        assert ana.post(f"stories/{story['id']}/view").status_code == 204
    ana.put(f"stories/{story['id']}/like")
    assert ana.get("stories").json()[0]["seen"] is True
    assert [(v["user"]["username"], v["liked"]) for v in ben.get(f"stories/{story['id']}/viewers").json()] == [("ana", True)]
    assert ana.get(f"stories/{story['id']}/viewers").status_code == 403
    assert [n["kind"] for n in ben.items("notifications")][0] == "story_like"


def test_expired_stories_disappear_for_others(ana, ben, db):
    ana.follow(ben)
    story = ben.story()
    expire(db)
    assert ana.get("stories").json() == ana.get("users/ben/stories").json() == []
    assert ana.post(f"stories/{story['id']}/view").status_code == 404
    assert len(ben.items("stories/archive")) == 1


def test_highlights_keep_expired_stories(ana, ben, db):
    story, other = ben.story(), ana.story()
    expire(db)
    assert ben.post("highlights", json={"title": "x", "story_ids": [other["id"]]}).status_code == 400
    made = ben.post("highlights", json={"title": "Best", "story_ids": [story["id"]]}).json()
    assert made["cover"]
    assert [h["title"] for h in ana.get("users/ben/highlights").json()] == ["Best"]
    assert ana.get(f"highlights/{made['id']}").json()["stories"][0]["id"] == story["id"]
    assert ana.delete(f"highlights/{made['id']}").status_code == 404
    ben.patch("me", json={"is_private": True})
    assert ana.get("users/ben/highlights").json() == [] and ana.get(f"highlights/{made['id']}").status_code == 404
    assert ben.delete(f"stories/{story['id']}").status_code == 204
    assert ben.get("users/ben/highlights").json() == []
