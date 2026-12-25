from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false, func, true,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def created() -> Mapped[datetime]:
    return mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


def fk(target: str, **kwargs):
    ondelete = kwargs.pop("ondelete", "CASCADE")
    return mapped_column(Integer, ForeignKey(target, ondelete=ondelete), **kwargs)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True)
    password: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = created()
    username: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60), server_default="")
    bio: Mapped[str] = mapped_column(String(200), server_default="")
    website: Mapped[str] = mapped_column(String(200), server_default="")
    avatar_path: Mapped[str | None] = mapped_column(String)
    is_private: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    # Raised when the password changes, which makes older tokens invalid.
    token_version: Mapped[int] = mapped_column(Integer, server_default="0", default=0)


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (
        CheckConstraint("kind in ('post', 'flicker')", name="ck_posts_kind"),
        Index("ix_posts_owner_id_id", "owner_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Only posts from before photos existed have a title.
    title: Mapped[str | None] = mapped_column(String)
    content: Mapped[str] = mapped_column(String, server_default="", default="")
    # False means archived: only the owner can see it.
    published: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    created_at: Mapped[datetime] = created()
    owner_id: Mapped[int] = fk("users.id", nullable=True)
    kind: Mapped[str] = mapped_column(String(10), server_default="post", default="post")
    location: Mapped[str] = mapped_column(String(80), server_default="", default="")
    comments_off: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    likes_hidden: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    edited_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))

    owner: Mapped[User] = relationship()
    media: Mapped[list["Media"]] = relationship(order_by="Media.position", back_populates="post")


class Media(Base):
    __tablename__ = "media"
    __table_args__ = (CheckConstraint("kind in ('image', 'video')", name="ck_media_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = fk("users.id", index=True)
    post_id: Mapped[int | None] = fk("posts.id", ondelete="SET NULL", index=True)
    # True once something uses the file; unused uploads are cleaned up after a day.
    attached: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    position: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    kind: Mapped[str] = mapped_column(String(5))
    path: Mapped[str] = mapped_column(String)
    thumb_path: Mapped[str | None] = mapped_column(String)
    width: Mapped[int | None]
    height: Mapped[int | None]
    alt: Mapped[str] = mapped_column(String(300), server_default="", default="")
    created_at: Mapped[datetime] = created()

    post: Mapped[Post | None] = relationship(back_populates="media")


class Like(Base):
    __tablename__ = "votes"

    user_id: Mapped[int] = fk("users.id", primary_key=True)
    post_id: Mapped[int] = fk("posts.id", primary_key=True, index=True)
    created_at: Mapped[datetime] = created()


class Save(Base):
    __tablename__ = "saves"

    user_id: Mapped[int] = fk("users.id", primary_key=True)
    post_id: Mapped[int] = fk("posts.id", primary_key=True, index=True)
    created_at: Mapped[datetime] = created()


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = fk("posts.id", index=True)
    user_id: Mapped[int] = fk("users.id", index=True)
    parent_id: Mapped[int | None] = fk("comments.id", index=True)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()

    user: Mapped[User] = relationship()


class CommentLike(Base):
    __tablename__ = "comment_likes"

    user_id: Mapped[int] = fk("users.id", primary_key=True)
    comment_id: Mapped[int] = fk("comments.id", primary_key=True, index=True)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)


class PostTag(Base):
    __tablename__ = "post_tags"

    post_id: Mapped[int] = fk("posts.id", primary_key=True)
    tag_id: Mapped[int] = fk("tags.id", primary_key=True, index=True)


class Follow(Base):
    __tablename__ = "follows"
    __table_args__ = (CheckConstraint("follower_id <> followee_id", name="ck_follows_not_self"),)

    follower_id: Mapped[int] = fk("users.id", primary_key=True)
    followee_id: Mapped[int] = fk("users.id", primary_key=True, index=True)
    accepted: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    created_at: Mapped[datetime] = created()


class Block(Base):
    __tablename__ = "blocks"

    blocker_id: Mapped[int] = fk("users.id", primary_key=True)
    blocked_id: Mapped[int] = fk("users.id", primary_key=True, index=True)
    created_at: Mapped[datetime] = created()


class Story(Base):
    __tablename__ = "stories"
    __table_args__ = (Index("ix_stories_user_expires", "user_id", "expires_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = fk("users.id")
    media_id: Mapped[int] = fk("media.id")
    caption: Mapped[str] = mapped_column(String(200), server_default="", default="")
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))

    user: Mapped[User] = relationship()
    media: Mapped[Media] = relationship()


class StoryView(Base):
    __tablename__ = "story_views"

    story_id: Mapped[int] = fk("stories.id", primary_key=True)
    user_id: Mapped[int] = fk("users.id", primary_key=True)
    liked: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    created_at: Mapped[datetime] = created()


class Highlight(Base):
    __tablename__ = "highlights"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = fk("users.id", index=True)
    title: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = created()


class HighlightStory(Base):
    __tablename__ = "highlight_stories"

    highlight_id: Mapped[int] = fk("highlights.id", primary_key=True)
    story_id: Mapped[int] = fk("stories.id", primary_key=True)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    # "<low id>:<high id>" for one-to-one chats, so a pair can only ever have one.
    direct_key: Mapped[str | None] = mapped_column(String, unique=True)
    title: Mapped[str] = mapped_column(String(60), server_default="", default="")
    created_at: Mapped[datetime] = created()


class Member(Base):
    __tablename__ = "conversation_members"

    conversation_id: Mapped[int] = fk("conversations.id", primary_key=True)
    user_id: Mapped[int] = fk("users.id", primary_key=True, index=True)
    last_read_id: Mapped[int] = mapped_column(BigInteger, server_default="0", default=0)

    user: Mapped[User] = relationship()


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_id_id", "conversation_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = fk("conversations.id")
    sender_id: Mapped[int] = fk("users.id", index=True)
    content: Mapped[str] = mapped_column(Text, server_default="", default="")
    media_id: Mapped[int | None] = fk("media.id", ondelete="SET NULL")
    post_id: Mapped[int | None] = fk("posts.id", ondelete="SET NULL")
    story_id: Mapped[int | None] = fk("stories.id", ondelete="SET NULL")
    # What was attached, kept so a deleted post still reads as "no longer available".
    attachment: Mapped[str] = mapped_column(String(10), server_default="", default="")
    reply_to_id: Mapped[int | None] = fk("messages.id", ondelete="SET NULL")
    unsent: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    created_at: Mapped[datetime] = created()

    sender: Mapped[User] = relationship()
    media: Mapped[Media | None] = relationship()


class Reaction(Base):
    __tablename__ = "message_reactions"

    message_id: Mapped[int] = fk("messages.id", primary_key=True)
    user_id: Mapped[int] = fk("users.id", primary_key=True)
    emoji: Mapped[str] = mapped_column(String(16))


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_id", "user_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = fk("users.id")
    actor_id: Mapped[int] = fk("users.id")
    # like, comment, reply, mention, comment_like, follow, follow_request, follow_accept, story_like
    kind: Mapped[str] = mapped_column(String(20))
    post_id: Mapped[int | None] = fk("posts.id")
    comment_id: Mapped[int | None] = fk("comments.id")
    story_id: Mapped[int | None] = fk("stories.id")
    read: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    created_at: Mapped[datetime] = created()

    actor: Mapped[User] = relationship(foreign_keys=[actor_id])


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("reporter_id", "target_type", "target_id", name="uq_reports_once"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    reporter_id: Mapped[int] = fk("users.id")
    target_type: Mapped[str] = mapped_column(String(10))
    target_id: Mapped[int]
    reason: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = created()
