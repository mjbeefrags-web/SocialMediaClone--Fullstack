"""Fills an empty database with sample accounts, posts, stories and chats.

    python -m app.seed

Every picture is drawn by this file. Accounts are named after the people below and share one
password, so never run this on a site that other people can reach.
"""
import math
import os
import random
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy import func, select

from . import storage
from .database import SessionLocal
from .models import (
    Comment, CommentLike, Conversation, Follow, Highlight, HighlightStory, Like, Media, Member, Message, Notification,
    Post, PostTag, Reaction, Save, Story, StoryView, Tag, User,
)
from .notify import tags_in
from .oauth2 import hash_password
from .views import now

PASSWORD = os.environ.get("SEED_PASSWORD", "nocturne-demo")
CLIPS = Path(__file__).parent / "seed_clips"

PEOPLE = [
    ("wren", "Wren Adair", "Night walks and long exposures.\nUsually near the harbour.", "example.com/wren"),
    ("tobias.lune", "Tobias Lune", "Amateur astronomer, professional napper", ""),
    ("ines_vale", "Inés Vale", "Hills, fog, film", "example.com/ines"),
    ("marlo", "Marlo Quist", "Drawing the city one window at a time", ""),
    ("junipr", "Juniper Oyelaran", "Baker. Awake at 4am so you don't have to be.", ""),
    ("sol.hart", "Sol Hart", "Synths, shapes, loops", "example.com/sol"),
    ("quiet.kit", "Kit Renner", "Close friends only", ""),
]
PRIVATE = {"quiet.kit"}

POSTS = [
    ("wren", "Last ferry in. The whole harbour went still for about a minute. #harbour #nightwalk", "Old Harbour", ["harbour", "city"]),
    ("tobias.lune", "Forty minutes of standing in a field for this. Worth it. #stars #longexposure", "Fenn Ridge", ["stars"]),
    ("marlo", "Counted 61 lit windows from my kitchen. Somebody on the fourth floor is always up. #city #windows", "", ["city", "city", "shapes"]),
    ("ines_vale", "Fog rolled in and the hills turned into paper cutouts. #hills #fog", "Vale Pass", ["hills"]),
    ("junipr", "4am. Oven's on, street's empty, moon's still out. Best hour of the day, @marlo will disagree.", "", ["moon"]),
    ("sol.hart", "Shape study for a track that doesn't exist yet. #shapes", "", ["shapes", "shapes"]),
    ("wren", "Same spot, three nights apart. #harbour #longexposure", "Old Harbour", ["harbour", "stars", "harbour"]),
    ("quiet.kit", "Just for you lot. Back garden, 2am.", "", ["moon"]),
    ("tobias.lune", "Reminder that the sky is free and open all night.", "", []),
    ("ines_vale", "First clear evening in weeks with @wren. #hills #stars", "", ["hills", "moon"]),
    ("marlo", "New print: the block after a power cut. #city", "", ["city"]),
    ("junipr", "Walked home the long way. #nightwalk #moon", "", ["moon", "hills"]),
]
FLICKERS = [  # owner, caption, place, clip, comments
    ("sol.hart", "Loop for falling asleep to #shapes #loops", "", "drift", [("wren", "Watched this eleven times. Send help.")]),
    ("wren", "Rain on the harbour wall. Sound on. #harbour #rain", "Old Harbour", "rain", [("junipr", "This is my new white noise"), ("marlo", "I can smell this video")]),
    ("marlo", "One pencil, eight seconds, no plan #drawing #city", "", "sketch", [("ines_vale", "The windows filling in at the end!"), ("sol.hart", "How is the dome so smooth")]),
    ("tobias.lune", "The sky, but faster #stars", "Fenn Ridge", "spin", [("quiet.kit", "Making me dizzy in a good way")]),
    ("junipr", "Forty minutes of oven in eight seconds. Watch the tops split. #baking #bread", "", "bread", [("tobias.lune", "Is there any left"), ("marlo", "The DING"), ("wren", "On my way over")]),
    ("sol.hart", "Twelve weights, each one swinging slightly faster. Wait for them to line up. #loops #satisfying", "", "pendulum", [("marlo", "The halfway point got me"), ("tobias.lune", "Physics is showing off again"), ("junipr", "The sound!!")]),
    ("ines_vale", "Last train over the hills, terrible coffee, perfect window #trains #hills", "Vale Pass", "train", [("wren", "The cup wobble is so real"), ("quiet.kit", "I know this exact seat")]),
    ("tobias.lune", "Clouds cancelled the stargazing so we did this instead #campfire #nightwalk", "Fenn Ridge", "campfire", [("ines_vale", "Better than stars. Don't tell the stars.")]),
    ("marlo", "Dusk to dawn from my kitchen window. Fourth floor never sleeps. #city #windows", "", "windows", [("wren", "Told you it was the fourth floor"), ("sol.hart", "The moon doing laps")]),
    ("ines_vale", "First snow. Stood under this lamp until my hands stopped working. #snow", "Vale Pass", "snow", [("junipr", "Come in, I have soup"), ("tobias.lune", "So quiet")]),
    ("sol.hart", "Warm, slow and slightly suspicious #loops #shapes", "", "lava", [("marlo", "I'm putting this on my wall")]),
    ("wren", "Counted the beam all the way home #harbour #lighthouse", "Old Harbour", "lighthouse", [("ines_vale", "This one. This is the one."), ("marlo", "Can I draw this?"), ("tobias.lune", "Eight seconds exactly, I checked")]),
]
REMARKS = [
    "This is gorgeous.", "How long was the exposure?", "I can almost hear it.", "Taking me with you next time?",
    "The light in this one!", "Saving this for a bad day.", "Print it. Print it huge.", "Okay, now I have to go outside.",
]


# Pictures

def gradient(size, top, bottom):
    strip = Image.new("RGB", (1, 256))
    for y in range(256):
        strip.putpixel((0, y), tuple(round(a + (b - a) * y / 255) for a, b in zip(top, bottom)))
    return strip.resize(size, Image.Resampling.BICUBIC)


def glow(image, centre, radius, colour, strength=0.6):
    mask = Image.new("L", image.size)
    x, y = centre
    ImageDraw.Draw(mask).ellipse((x - radius, y - radius, x + radius, y + radius), fill=round(255 * strength))
    image.paste(Image.new("RGB", image.size, colour), mask=mask.filter(ImageFilter.GaussianBlur(radius * 0.45)))


def sprinkle(draw, size, rng, amount, floor=1.0):
    for _ in range(amount):
        x, y, r = rng.random() * size[0], rng.random() ** 1.4 * size[1] * floor, rng.choice([1, 1, 1.6, 2.4])
        shade = rng.randint(150, 255)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(shade, shade, min(255, shade + 15)))


def ridge(draw, size, rng, base, height, colour):
    a, b, c = (rng.random() * 6 for _ in range(3))
    points = [
        (x, base - height * (0.5 * math.sin(x / size[0] * 5 + a) + 0.3 * math.sin(x / size[0] * 11 + b) + 0.1 * math.sin(x / size[0] * 31 + c)))
        for x in range(0, size[0] + 8, 8)
    ]
    draw.polygon([(0, size[1]), *points, (size[0], size[1])], fill=colour)


def moon(size, rng):
    image = gradient(size, (14, 22, 40), (64, 70, 104))
    sprinkle(ImageDraw.Draw(image), size, rng, 140, 0.7)
    x, y, r = size[0] * rng.uniform(0.35, 0.68), size[1] * rng.uniform(0.26, 0.4), min(size) * rng.uniform(0.13, 0.2)
    glow(image, (x, y), r * 2, (222, 184, 130), 0.5)
    draw = ImageDraw.Draw(image)
    draw.ellipse((x - r, y - r, x + r, y + r), fill=(244, 224, 188))
    for dx, dy, s in ((-0.3, -0.2, 0.2), (0.25, 0.3, 0.15), (0.35, -0.3, 0.1)):
        draw.ellipse((x + (dx - s) * r, y + (dy - s) * r, x + (dx + s) * r, y + (dy + s) * r), fill=(228, 203, 160))
    ridge(draw, size, rng, size[1] * 0.86, size[1] * 0.07, (17, 24, 40))
    return image


def stars(size, rng):
    image = gradient(size, (8, 12, 28), (48, 42, 84))
    for i in range(14):
        t = i / 13
        glow(image, (size[0] * (0.1 + 0.8 * t), size[1] * (0.75 - 0.6 * t) + rng.randint(-40, 40)), min(size) * 0.14, rng.choice([(126, 108, 170), (92, 120, 180), (196, 150, 130)]), 0.2)
    draw = ImageDraw.Draw(image)
    sprinkle(draw, size, rng, 620)
    ridge(draw, size, rng, size[1] * 0.92, size[1] * 0.05, (8, 11, 22))
    return image


def hills(size, rng):
    image = gradient(size, (52, 62, 98), (226, 170, 134))
    glow(image, (size[0] * 0.7, size[1] * 0.42), min(size) * 0.2, (255, 222, 176), 0.8)
    draw = ImageDraw.Draw(image)
    for i in range(6):
        t = i / 5
        colour = tuple(round(a + (b - a) * t) for a, b in zip((158, 130, 138), (22, 30, 52)))
        ridge(draw, size, rng, size[1] * (0.5 + 0.1 * i), size[1] * 0.08, colour)
    return image


def city(size, rng):
    image = gradient(size, (18, 26, 50), (96, 78, 108))
    draw = ImageDraw.Draw(image)
    sprinkle(draw, size, rng, 60, 0.5)
    for layer, shade in enumerate(((52, 54, 86), (32, 38, 64), (18, 24, 42))):
        x = -rng.randint(0, 60)
        while x < size[0]:
            width = rng.randint(size[0] // 11, size[0] // 6)
            top = round(size[1] * rng.uniform(0.2 + 0.16 * layer, 0.5 + 0.14 * layer))
            draw.rectangle((x, top, x + width, size[1]), fill=shade)
            for wy in range(top + 22, size[1], 40):
                for wx in range(x + 14, x + width - 20, 30):
                    if rng.random() < 0.28 + 0.06 * layer:
                        draw.rectangle((wx, wy, wx + 13, wy + 19), fill=rng.choice([(246, 205, 130), (224, 164, 92), (255, 228, 176), (140, 170, 214)]))
            x += width + rng.randint(0, 14)
    return image


def harbour(size, rng):
    image = gradient(size, (16, 28, 52), (172, 116, 110))
    line = round(size[1] * 0.56)
    water = gradient((size[0], size[1] - line), (112, 86, 100), (10, 18, 36))
    image.paste(water, (0, line))
    lamps = [(round(size[0] * (i + rng.uniform(0.2, 0.8)) / 9), rng.choice([(255, 212, 142), (255, 176, 104), (176, 206, 240)])) for i in range(9)]
    draw = ImageDraw.Draw(image)
    ridge(draw, size, rng, line - size[1] * 0.03, size[1] * 0.04, (24, 30, 50))
    draw.rectangle((0, line - 6, size[0], line), fill=(16, 22, 38))
    for x, colour in lamps:
        glow(image, (x, line - 34), 26, colour, 0.9)
        draw = ImageDraw.Draw(image)
        draw.ellipse((x - 6, line - 40, x + 6, line - 28), fill=colour)
        for y in range(line + 12, size[1], 14):
            fade = 1 - (y - line) / (size[1] - line)
            w = rng.randint(6, 34) * (0.6 + fade)
            under = image.getpixel((x, min(y, size[1] - 1)))
            draw.rounded_rectangle((x - w, y, x + w, y + 4), 2, fill=tuple(round(u + (c - u) * 0.65 * fade) for u, c in zip(under, colour)))
    return image


def shapes(size, rng):
    paper, *inks = rng.choice([
        [(238, 230, 214), (20, 30, 48), (208, 156, 92), (178, 84, 72), (86, 112, 140)],
        [(24, 34, 56), (236, 222, 196), (208, 156, 92), (112, 138, 168), (194, 98, 92)],
    ])
    image = Image.new("RGB", size, paper)
    draw = ImageDraw.Draw(image)
    columns, rows = 4, max(3, round(4 * size[1] / size[0]))
    w, h = size[0] / columns, size[1] / rows
    for column in range(columns):
        for row in range(rows):
            box = (column * w + 14, row * h + 14, (column + 1) * w - 14, (row + 1) * h - 14)
            kind, ink = rng.randrange(5), rng.choice(inks)
            if kind == 0:
                draw.ellipse(box, fill=ink)
            elif kind == 1:
                draw.pieslice(box, *rng.choice([(0, 180), (90, 270), (180, 360), (270, 450)]), fill=ink)
            elif kind == 2:
                draw.rounded_rectangle(box, 24, fill=ink)
            elif kind == 3:
                for inset in range(0, round(min(w, h) / 2) - 16, 22):
                    draw.ellipse((box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset), outline=ink, width=9)
    return image


SCENES = {f.__name__: f for f in (moon, stars, hills, city, harbour, shapes)}


def picture(scene: str, size, rng) -> BytesIO:
    out = BytesIO()
    SCENES[scene](size, rng).save(out, "PNG")
    out.seek(0)
    return out


# Filling the database

def seed() -> None:
    rng = random.Random(7)
    with SessionLocal() as db:
        taken = db.scalars(select(User.username).where(User.username.in_([p[0] for p in PEOPLE]))).all()
        if taken:
            print(f"Sample accounts are already here ({', '.join(taken)}). Nothing was changed.")
            return
        start = now()

        def add(row):
            db.add(row)
            db.flush()
            return row

        def photo(owner, scene, size=(1200, 1200)):
            return add(Media(owner_id=owner.id, attached=True, **storage.save_image(picture(scene, size, rng))))

        hashed = hash_password(PASSWORD)
        looks = dict(zip([p[0] for p in PEOPLE], ["harbour", "stars", "hills", "city", "moon", "shapes", "moon"]))
        users = {
            username: add(User(
                email=f"{username}@example.com", username=username, name=name, bio=bio, password=hashed,
                website=f"https://{site}" if site else "", is_private=username in PRIVATE,
                avatar_path=storage.save_avatar(picture(looks[username], (400, 400), rng)), created_at=start - timedelta(days=90),
            ))
            for username, name, bio, site in PEOPLE
        }
        wren, everyone = users["wren"], list(users.values())

        # Two accounts stay unfollowed by Wren so Explore and suggestions have something to show.
        strangers = {"sol.hart", "junipr"}
        for a in everyone:
            for b in everyone:
                if a is b or (a is wren and b.username in strangers) or (a is not wren and b.is_private and a.username != "marlo"):
                    continue
                db.add(Follow(follower_id=a.id, followee_id=b.id, created_at=start - timedelta(days=rng.randint(5, 60))))
        db.add(Follow(follower_id=users["sol.hart"].id, followee_id=users["quiet.kit"].id, accepted=False))

        posts = []

        def finish(post, media):
            for position, item in enumerate(media):
                item.post_id, item.position = post.id, position
            for name in sorted(tags_in(post.content)):
                tag = db.scalar(select(Tag).where(Tag.name == name)) or add(Tag(name=name))
                db.add(PostTag(post_id=post.id, tag_id=tag.id))
            posts.append(post)

        total = len(POSTS) + len(FLICKERS)
        # Photos and videos take turns, ending with the newest of each.
        entries = [entry for pair in zip([(*p, None, []) for p in POSTS], [(f[0], f[1], f[2], [], f[3], f[4]) for f in FLICKERS], strict=True) for entry in pair]
        said = {}
        for i, (owner, text, place, scenes, clip, remarks) in enumerate(entries):
            user = users[owner]
            when = start - timedelta(hours=(total - i) * 7, minutes=rng.randint(0, 59))
            post = add(Post(owner_id=user.id, content=text, location=place, kind="flicker" if clip else "post", created_at=when))
            if clip:
                with (CLIPS / f"{clip}.mp4").open("rb") as video, (CLIPS / f"{clip}.jpg").open("rb") as cover:
                    media = [add(Media(owner_id=user.id, attached=True, **storage.save_video(video, cover)))]
            else:
                size = rng.choice([(1200, 1200), (1200, 1500), (1500, 1100)])
                media = [photo(user, scene, size) for scene in scenes]
            finish(post, media)
            said[post.id] = [(users[who], remark) for who, remark in remarks]

        for post in posts:
            owner = db.get(User, post.owner_id)
            fans = [u for u in everyone if u is not owner and (not owner.is_private or u.username in ("wren", "marlo"))]
            for fan in rng.sample(fans, rng.randint(1, len(fans))):
                when = post.created_at + timedelta(minutes=rng.randint(5, 400))
                db.add(Like(user_id=fan.id, post_id=post.id, created_at=when))
                if owner is wren:
                    db.add(Notification(user_id=wren.id, actor_id=fan.id, kind="like", post_id=post.id, created_at=when))
            remarks = said[post.id] or [(fan, rng.choice(REMARKS)) for fan in rng.sample(fans, min(len(fans), rng.randint(0, 3)))]
            for fan, remark in remarks:
                when = post.created_at + timedelta(minutes=rng.randint(20, 400))
                comment = add(Comment(post_id=post.id, user_id=fan.id, content=remark, created_at=when))
                db.add(CommentLike(user_id=owner.id, comment_id=comment.id))
                if rng.random() < 0.5:
                    db.add(Comment(post_id=post.id, user_id=owner.id, parent_id=comment.id, content=f"@{fan.username} thank you!", created_at=when + timedelta(minutes=9)))
                if owner is wren:
                    db.add(Notification(user_id=wren.id, actor_id=fan.id, kind="comment", post_id=post.id, comment_id=comment.id, created_at=when))
        for post in posts[1:4]:
            db.add(Save(user_id=wren.id, post_id=post.id))

        # Stories: some live, and a few older ones of Wren's kept in a highlight.
        for username, scene, text, hours in [
            ("tobias.lune", "stars", "Clear skies tonight", 2), ("tobias.lune", "moon", "", 1), ("ines_vale", "hills", "Almost home", 5),
            ("marlo", "city", "Still up", 3), ("quiet.kit", "moon", "shh", 4), ("wren", "harbour", "Back at the wall", 6),
        ]:
            user = users[username]
            when = start - timedelta(hours=hours)
            story = add(Story(user_id=user.id, media_id=photo(user, scene, (1080, 1920)).id, caption=text, created_at=when, expires_at=when + timedelta(hours=24)))
            if user is wren:
                db.add_all(StoryView(story_id=story.id, user_id=u.id, liked=u.username == "marlo") for u in everyone[1:5])
        highlight = add(Highlight(user_id=wren.id, title="Harbour"))
        for days in (9, 6):
            when = start - timedelta(days=days)
            story = add(Story(user_id=wren.id, media_id=photo(wren, "harbour", (1080, 1920)).id, created_at=when, expires_at=when + timedelta(hours=24)))
            db.add(HighlightStory(highlight_id=highlight.id, story_id=story.id))

        def chat(people, lines, title=""):
            members = [users[p] for p in people]
            low_high = sorted(m.id for m in members)
            row = add(Conversation(direct_key=f"{low_high[0]}:{low_high[1]}" if len(members) == 2 else None, title=title))
            last = None
            for i, (sender, text, extra) in enumerate(lines):
                when = start - timedelta(minutes=(len(lines) - i) * 7)
                last = add(Message(conversation_id=row.id, sender_id=users[sender].id, content=text, created_at=when, **extra))
            for member in members:
                unread = member is wren and lines[-1][0] != "wren"
                db.add(Member(conversation_id=row.id, user_id=member.id, last_read_id=last.id - 1 if unread else last.id))
            return last

        ridge_post = next(p for p in posts if "Forty minutes" in p.content)
        last = chat(["wren", "tobias.lune"], [
            ("tobias.lune", "Are you around on Friday? Forecast says no cloud at all.", {}),
            ("wren", "Yes! Fenn Ridge again?", {}),
            ("wren", "", {"post_id": ridge_post.id, "attachment": "post"}),
            ("tobias.lune", "Exactly there. I'll bring the good thermos.", {}),
        ])
        db.add(Reaction(message_id=last.id, user_id=wren.id, emoji="🔥"))
        chat(["wren", "marlo", "ines_vale"], [
            ("ines_vale", "Who's in for a late walk on Sunday?", {}),
            ("marlo", "Me. I'm bringing a sketchbook.", {}),
            ("wren", "Count me in. Harbour wall at ten?", {}),
            ("ines_vale", "Perfect", {}),
        ], "Night walks")
        chat(["wren", "junipr"], [("junipr", "There are leftover buns if you're passing at six.", {}), ("wren", "I will absolutely be passing at six.", {})])
        db.commit()
        count = db.scalar(select(func.count()).select_from(Post))
    print(f"Added {len(PEOPLE)} sample accounts and {count} posts.")
    print("Sign in as 'wren'. The password is the one set by PASSWORD in app/seed.py, or by SEED_PASSWORD.")


if __name__ == "__main__":
    seed()
