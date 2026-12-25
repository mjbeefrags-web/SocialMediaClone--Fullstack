import re
from datetime import datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

T = TypeVar("T")


def _username(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{1,28}[a-z0-9_]", value) or ".." in value:
        raise ValueError("Use 3 to 30 letters, numbers, dots or underscores.")
    return value


def _password(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("That password is too long.")
    return value


def _website(value: str) -> str:
    value = value.strip()
    if value and not re.match(r"https?://", value, re.I):
        value = f"https://{value}"
    if value and not re.fullmatch(r"https?://[^\s/]+\.[^\s]+", value, re.I):
        raise ValueError("That doesn't look like a web address.")
    return value


Username = Annotated[str, AfterValidator(_username)]
NewPassword = Annotated[str, Field(min_length=8), AfterValidator(_password)]


def Text(limit: int, minimum: int = 0):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=minimum, max_length=limit)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    next: int | None = None


# Accounts

class Register(BaseModel):
    email: EmailStr
    username: Username
    name: Text(60) = ""
    password: NewPassword


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PasswordChange(BaseModel):
    current: str
    new: NewPassword


class PasswordConfirm(BaseModel):
    password: str


class ProfileUpdate(BaseModel):
    username: Username | None = None
    name: Text(60) | None = None
    bio: Text(200) | None = None
    website: Annotated[str, Field(max_length=190), AfterValidator(_website)] | None = None
    is_private: bool | None = None


FollowState = Literal["none", "requested", "following", "self"]


class UserMini(Out):
    username: str
    name: str
    avatar: str | None = None
    follow: FollowState = "none"


class Me(UserMini):
    email: str
    bio: str
    website: str
    is_private: bool


class Profile(UserMini):
    bio: str
    website: str
    is_private: bool
    posts: int
    followers: int
    following: int
    follows_you: bool
    blocked: bool
    can_view: bool
    has_story: bool
    shared: list[str] = []


# Posts

class MediaOut(Out):
    id: int
    kind: Literal["image", "video"]
    url: str
    thumb: str | None
    width: int | None
    height: int | None
    alt: str


class PostCreate(BaseModel):
    content: Text(2200) = ""
    media_ids: list[int] = Field(default=[], max_length=10)
    alts: list[Text(300)] = Field(default=[], max_length=10)
    kind: Literal["post", "flicker"] = "post"
    location: Text(80) = ""
    comments_off: bool = False
    likes_hidden: bool = False


class PostUpdate(BaseModel):
    content: Text(2200) | None = None
    location: Text(80) | None = None
    comments_off: bool | None = None
    likes_hidden: bool | None = None
    published: bool | None = None


class PostOut(Out):
    id: int
    kind: Literal["post", "flicker"]
    title: str | None
    content: str
    location: str
    published: bool
    comments_off: bool
    likes_hidden: bool
    created_at: datetime
    edited: bool
    owner: UserMini
    media: list[MediaOut]
    likes: int | None
    comments: int
    liked: bool
    saved: bool
    mine: bool


class CommentCreate(BaseModel):
    content: Text(1000, 1)
    parent_id: int | None = None


class CommentOut(Out):
    id: int
    content: str
    created_at: datetime
    user: UserMini
    likes: int
    liked: bool
    can_delete: bool
    replies: list["CommentOut"] = []


class TagOut(BaseModel):
    name: str
    posts: int


class TagPage(Page[PostOut]):
    total: int


class SearchResults(BaseModel):
    people: list[UserMini]
    tags: list[TagOut]


# Stories

class StoryCreate(BaseModel):
    media_id: int
    caption: Text(200) = ""


class StoryOut(Out):
    id: int
    media: MediaOut
    caption: str
    created_at: datetime
    seen: bool
    liked: bool
    views: int | None


class StoryGroup(BaseModel):
    user: UserMini
    seen: bool
    stories: list[StoryOut]


class StoryViewer(BaseModel):
    user: UserMini
    liked: bool


class HighlightIn(BaseModel):
    title: Text(30, 1)
    story_ids: list[int] = Field(min_length=1, max_length=50)


class HighlightOut(BaseModel):
    id: int
    title: str
    cover: str | None
    story_ids: list[int]


# Messages

class ConversationCreate(BaseModel):
    usernames: list[str] = Field(min_length=1, max_length=31)
    title: Text(60) = ""


class ConversationUpdate(BaseModel):
    title: Text(60)


class MembersAdd(BaseModel):
    usernames: list[str] = Field(min_length=1, max_length=31)


class MessageCreate(BaseModel):
    content: Text(2000) = ""
    media_id: int | None = None
    post_id: int | None = None
    story_id: int | None = None
    reply_to_id: int | None = None


class ReactionIn(BaseModel):
    emoji: Literal["❤️", "😂", "😮", "😢", "🔥", "👏"]


class ReactionOut(BaseModel):
    emoji: str
    username: str


class ReplyPreview(BaseModel):
    id: int
    username: str
    text: str


class MessageOut(BaseModel):
    id: int
    sender: UserMini
    mine: bool
    content: str
    media: MediaOut | None
    attachment: str
    post: PostOut | None
    story: StoryOut | None
    reply_to: ReplyPreview | None
    reactions: list[ReactionOut]
    unsent: bool
    created_at: datetime


class MemberOut(BaseModel):
    user: UserMini
    last_read_id: int


class ConversationOut(BaseModel):
    id: int
    group: bool
    title: str
    members: list[MemberOut]
    preview: str
    last_at: datetime
    unread: int
    can_send: bool


# Activity

class NotificationOut(BaseModel):
    id: int
    kind: str
    actor: UserMini
    post_id: int | None
    thumb: str | None
    text: str
    read: bool
    created_at: datetime


class Counts(BaseModel):
    activity: int
    messages: int
    requests: int


class ReportIn(BaseModel):
    target_type: Literal["user", "post", "comment", "story", "message"]
    target_id: int | None = None
    username: str | None = None
    reason: Literal["spam", "harassment", "nudity", "violence", "false-information", "other"]
