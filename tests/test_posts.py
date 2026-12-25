import pytest
from PIL import Image

from app.config import settings
from app.models import Post, User
from tests.conftest import picture


def test_post_with_photos_tags_and_mentions(ana, ben):
    post = ana.share("Dusk with @ben and @nobody #Night #night #2024", photos=3, location="Pier", alts=["first"])
    assert [m["kind"] for m in post["media"]] == ["image"] * 3
    assert post["media"][0]["alt"] == "first" and post["location"] == "Pier" and post["mine"]
    assert [n["kind"] for n in ben.items("notifications")] == ["mention"]
    page = ben.get("tags/NIGHT").json()
    assert page["total"] == 1 and page["items"][0]["id"] == post["id"]
    assert ben.get("tags/2024").json()["total"] == 0


def test_text_only_posts_still_work_and_empty_ones_do_not(ana):
    assert ana.post("posts", json={"content": "just words"}).status_code == 201
    assert ana.post("posts", json={"content": "   "}).status_code == 400


def test_old_posts_keep_their_title(ana, db):
    owner = db.query(User).filter_by(username="ana").one()
    db.add(Post(title="Old title", content="Old words", owner_id=owner.id))
    db.commit()
    assert ana.items("feed")[0]["title"] == "Old title"


def test_uploads_belong_to_one_person_and_one_post(ana, ben):
    photo = ana.upload()
    assert ben.post("posts", json={"media_ids": [photo]}).status_code == 400
    assert ana.post("posts", json={"media_ids": [photo]}).status_code == 201
    assert ana.post("posts", json={"media_ids": [photo]}).status_code == 400
    other = ana.upload()
    assert ana.post("posts", json={"media_ids": [other, other]}).status_code == 400


@pytest.mark.parametrize("name,data,kind", [
    ("fake.png", b"<script>alert(1)</script>", "image/png"),
    ("cut.jpg", picture(format="JPEG", size=(600, 600))[:300], "image/jpeg"),
    ("page.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"),
    ("fake.mp4", b"not a video at all", "video/mp4"),
    ("empty.png", b"", "image/png"),
])
def test_files_that_are_not_photos_or_videos_are_refused(ana, name, data, kind):
    assert ana.post("media", files={"file": (name, data, kind)}).status_code == 415


def test_location_details_are_removed_from_photos(ana):
    exif = Image.Exif()
    exif[0x010E] = "secret place"
    res = ana.post("media", files={"file": ("a.jpg", picture(format="JPEG", exif=exif), "image/jpeg")}).json()
    saved = settings.media_dir / res["url"].removeprefix("/media/")
    assert b"secret place" not in saved.read_bytes()


def test_flicker_needs_one_video(ana):
    assert ana.post("posts", json={"kind": "flicker", "media_ids": [ana.upload()]}).status_code == 400
    clip = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
    files = {"file": ("a.mp4", clip, "video/mp4"), "poster": ("p.png", picture(size=(90, 160)), "image/png")}
    video = ana.post("media", files=files).json()
    assert (video["width"], video["height"]) == (90, 160) and video["thumb"]
    assert ana.post("posts", json={"kind": "flicker", "media_ids": [video["id"]]}).status_code == 201
    assert len(ana.items("flickers")) == 1


def test_feed_shows_only_people_you_follow_and_pages_cleanly(ana, ben, cleo):
    ana.follow(ben)
    ids = [ben.post("posts", json={"content": f"post {i}"}).json()["id"] for i in range(11)]
    cleo.share("not followed")
    first = ana.get("feed").json()
    ben.post("posts", json={"content": "arrived while scrolling"})
    second = ana.get(f"feed?cursor={first['next']}").json()
    assert [p["id"] for p in first["items"] + second["items"]] == ids[::-1] and second["next"] is None
    assert [p["owner"]["username"] for p in ana.items("explore")] == ["cleo"]


def test_like_and_save_are_repeatable(ana, ben):
    post = ana.share("hi")
    for _ in range(2):
        assert ben.post(f"posts/{post['id']}/like").status_code == 204
        assert ben.post(f"posts/{post['id']}/save").status_code == 204
    seen = ben.get(f"posts/{post['id']}").json()
    assert (seen["likes"], seen["liked"], seen["saved"]) == (1, True, True)
    assert len(ana.items("notifications")) == 1 and ana.get("counts").json()["activity"] == 1
    assert len(ben.items("saved")) == len(ben.items("liked")) == 1
    ana.post("notifications/read")
    assert ana.get("counts").json()["activity"] == 0
    ben.delete(f"posts/{post['id']}/like")
    ben.delete(f"posts/{post['id']}/save")
    assert ben.items("saved") == ben.items("liked") == ana.items("notifications") == []


def test_hidden_like_counts(ana, ben):
    post = ana.share("hi", likes_hidden=True)
    ben.post(f"posts/{post['id']}/like")
    assert ben.get(f"posts/{post['id']}").json()["likes"] is None
    assert ben.get(f"posts/{post['id']}/likes").status_code == 403
    assert ana.get(f"posts/{post['id']}").json()["likes"] == 1


def test_only_the_owner_can_change_a_post(ana, ben):
    post = ana.share("first #one")
    assert ben.patch(f"posts/{post['id']}", json={"content": "x"}).status_code == 403
    assert ben.delete(f"posts/{post['id']}").status_code == 403
    edited = ana.patch(f"posts/{post['id']}", json={"content": "second #two"}).json()
    assert edited["edited"] and ana.get("tags/one").json()["total"] == 0 and ana.get("tags/two").json()["total"] == 1


def test_archived_posts_are_only_visible_to_their_owner(ana, ben):
    post = ana.share("quiet #tag")
    ben.post(f"posts/{post['id']}/save")
    ana.patch(f"posts/{post['id']}", json={"published": False})
    assert ben.get(f"posts/{post['id']}").status_code == 404 and ben.items("saved") == ben.items("tags/tag") == []
    assert ana.items("users/ana/posts") == ana.items("feed") == []
    assert [p["id"] for p in ana.items("archive")] == [post["id"]]


def test_deleting_a_post_removes_its_files(ana):
    post = ana.share("bye")
    file = settings.media_dir / post["media"][0]["url"].removeprefix("/media/")
    assert file.exists()
    assert ana.delete(f"posts/{post['id']}").status_code == 204
    assert not file.exists() and ana.get(f"posts/{post['id']}").status_code == 404


def test_comments_replies_and_likes(ana, ben, cleo):
    post = ana.share("talk")
    path = f"posts/{post['id']}/comments"
    top = ben.post(path, json={"content": "first"}).json()
    reply = ana.post(path, json={"content": "reply @cleo", "parent_id": top["id"]}).json()
    cleo.post(path, json={"content": "reply to a reply", "parent_id": reply["id"]})
    ana.post(f"comments/{top['id']}/like")
    thread = ana.items(path)
    assert len(thread) == 1 and [r["content"] for r in thread[0]["replies"]] == ["reply @cleo", "reply to a reply"]
    assert thread[0]["likes"] == 1 and thread[0]["liked"]
    assert ana.get(f"posts/{post['id']}").json()["comments"] == 3
    assert {n["kind"] for n in ben.items("notifications")} == {"reply", "comment_like"}
    assert cleo.delete(f"comments/{top['id']}").status_code == 403
    assert ana.delete(f"comments/{top['id']}").status_code == 204
    assert ana.items(path) == []


def test_comment_rules(ana, ben):
    post, other = ana.share("a", comments_off=True), ana.share("b")
    assert ben.post(f"posts/{post['id']}/comments", json={"content": "hi"}).status_code == 403
    assert ben.post(f"posts/{other['id']}/comments", json={"content": "  "}).status_code == 422
    top = ben.post(f"posts/{other['id']}/comments", json={"content": "hi"}).json()
    third = ana.share("c")
    assert ben.post(f"posts/{third['id']}/comments", json={"content": "x", "parent_id": top["id"]}).status_code == 400


def test_mentions_do_not_leak_private_posts(ana, ben):
    ana.patch("me", json={"is_private": True})
    ana.share("hey @ben")
    assert ben.items("notifications") == []


def test_reports(ana, ben, db):
    post = ana.share("x")
    for _ in range(2):
        assert ben.post("reports", json={"target_type": "post", "target_id": post["id"], "reason": "spam"}).status_code == 204
    assert ben.post("reports", json={"target_type": "user", "username": "ana", "reason": "spam"}).status_code == 204
    assert ben.post("reports", json={"target_type": "post", "target_id": 999, "reason": "spam"}).status_code == 404
