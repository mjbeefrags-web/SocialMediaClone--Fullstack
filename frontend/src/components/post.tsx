import {
  Bookmark, ChevronLeft, ChevronRight, Clapperboard, Forward, Heart, Images, MapPin, MessageSquare, Play, Volume2, VolumeX, X,
} from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { api, type Comment, type Media, type Post, type Person } from "../lib/api";
import { calmMotion, patchPosts, useInView, usePages, usePostActions } from "../lib/hooks";
import {
  Avatar, Confirm, count, Empty, FollowButton, Menu, Modal, More, PersonRow, plural, Problem, Rich, Spinner, Time, useApp,
} from "./ui";

let soundOn = false;

/** A video that plays quietly while it's on screen. */
export function Clip({ media, active = true, fill }: { media: Media; active?: boolean; fill?: boolean }) {
  const [box, inView] = useInView<HTMLDivElement>(0.6);
  const video = useRef<HTMLVideoElement>(null);
  const [muted, setMuted] = useState(!soundOn);
  const [paused, setPaused] = useState(true);
  const playing = inView && active;
  useEffect(() => {
    const element = video.current!;
    if (playing && !calmMotion()) {
      element.muted = !soundOn;
      setMuted(!soundOn);
      element.play().catch(() => {});
    } else element.pause();
  }, [playing]);
  return (
    <div ref={box} className={`clip ${fill ? "clip-fill" : ""}`}>
      <video
        ref={video} src={media.url} poster={media.thumb ?? undefined} loop playsInline muted={muted} preload="metadata"
        aria-label={media.alt || "Video"} onPlay={() => setPaused(false)} onPause={() => setPaused(true)}
      />
      <button
        className="clip-toggle" aria-label={paused ? "Play video" : "Pause video"}
        onClick={() => (video.current!.paused ? video.current!.play().catch(() => {}) : video.current!.pause())}
      >
        {paused && <Play fill="currentColor" />}
      </button>
      <button
        className="clip-sound" aria-label={muted ? "Turn sound on" : "Turn sound off"}
        onClick={() => { soundOn = muted; setMuted(!muted); }}
      >
        {muted ? <VolumeX /> : <Volume2 />}
      </button>
    </div>
  );
}

function Gallery({ post, onLike }: { post: Post; onLike: () => void }) {
  const track = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState(0);
  const [burst, setBurst] = useState(0);
  const lastTap = useRef(0);
  const first = post.media[0];
  // One frame size for the whole set, kept within sensible limits so nothing jumps as photos load.
  const ratio = Math.min(1.91, Math.max(0.75, (first.width ?? 1) / (first.height ?? 1)));
  const go = (to: number) =>
    track.current?.scrollTo({ left: to * track.current.clientWidth, behavior: calmMotion() ? "auto" : "smooth" });
  const tap = () => {
    const now = Date.now();
    if (now - lastTap.current < 300) {
      setBurst((n) => n + 1);
      if (!post.liked) onLike();
      lastTap.current = 0;
    } else lastTap.current = now;
  };
  return (
    <div className="gallery" style={{ aspectRatio: ratio }}>
      <div
        ref={track} className="gallery-track" onScroll={(e) => setAt(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))}
      >
        {post.media.map((m, i) => (
          <div key={m.id} className="gallery-item" onClick={m.kind === "image" ? tap : undefined}>
            {m.kind === "image" ? (
              <img src={m.url} alt={m.alt || `Photo by ${post.owner.username}`} loading="lazy" draggable={false} />
            ) : (
              <Clip media={m} active={at === i} />
            )}
          </div>
        ))}
      </div>
      {burst > 0 && <Heart key={burst} className="burst" fill="currentColor" aria-hidden="true" />}
      {post.media.length > 1 && (
        <>
          <span className="gallery-count">{at + 1} / {post.media.length}</span>
          {at > 0 && <button className="gallery-arrow left" aria-label="Previous" onClick={() => go(at - 1)}><ChevronLeft /></button>}
          {at < post.media.length - 1 && <button className="gallery-arrow right" aria-label="Next" onClick={() => go(at + 1)}><ChevronRight /></button>}
        </>
      )}
    </div>
  );
}

export function LikesDialog({ post, onClose }: { post: Post; onClose: () => void }) {
  const query = usePages<Person>(["likes", post.id], `posts/${post.id}/likes`);
  return (
    <Modal title="Liked by" onClose={onClose} className="modal-small">
      <div className="scroll">
        {query.isPending ? <Spinner /> : query.items.length === 0 ? <p className="muted pad">No likes yet.</p> : null}
        {query.items.map((u) => <PersonRow key={u.username} user={u} onClick={onClose}><FollowButton user={u} /></PersonRow>)}
        <More query={query} />
      </div>
    </Modal>
  );
}

function EditPost({ post, onClose }: { post: Post; onClose: () => void }) {
  const { attempt, toast } = useApp();
  const { change } = usePostActions(post);
  const [content, setContent] = useState(post.content);
  const [location, setLocation] = useState(post.location);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const ok = await attempt(async () => change(await api<Post>(`posts/${post.id}`, "PATCH", { content, location })));
    setBusy(false);
    if (ok) {
      toast("Changes saved");
      onClose();
    }
  }
  return (
    <Modal title="Edit post" onClose={onClose} className="modal-small">
      <form onSubmit={submit} className="form">
        <label>Caption<textarea rows={6} maxLength={2200} value={content} onChange={(e) => setContent(e.target.value)} /></label>
        <label>Location<input maxLength={80} value={location} onChange={(e) => setLocation(e.target.value)} /></label>
        <button className="button button-primary" disabled={busy}>Save changes</button>
      </form>
    </Modal>
  );
}

function usePostMenu(post: Post, onGone?: () => void) {
  const { attempt, toast, report } = useApp();
  const client = useQueryClient();
  const { change, remove } = usePostActions(post);
  const [dialog, setDialog] = useState<"edit" | "delete" | null>(null);
  const set = (next: Partial<Post>, done: string) =>
    attempt(async () => {
      change(await api<Post>(`posts/${post.id}`, "PATCH", next));
      toast(done);
    });
  async function archive() {
    const published = !post.published;
    const ok = await attempt(() => api(`posts/${post.id}`, "PATCH", { published }));
    if (!ok) return;
    remove();
    void client.invalidateQueries({ queryKey: ["posts"] });
    void client.invalidateQueries({ queryKey: ["profile"] });
    toast(published ? "Back on your profile" : "Moved to your archive");
    onGone?.();
  }
  const items = post.mine
    ? [
        { label: "Edit", run: () => setDialog("edit") },
        { label: post.likes_hidden ? "Show like count" : "Hide like count", run: () => void set({ likes_hidden: !post.likes_hidden }, post.likes_hidden ? "Like count is visible" : "Like count is hidden from others") },
        { label: post.comments_off ? "Turn comments on" : "Turn comments off", run: () => void set({ comments_off: !post.comments_off }, post.comments_off ? "Comments are on" : "Comments are off") },
        { label: post.published ? "Archive" : "Show on profile", run: () => void archive() },
        { label: "Delete", danger: true, run: () => setDialog("delete") },
      ]
    : [{ label: "Report", danger: true, run: () => report({ target_type: "post", target_id: post.id }) }];
  items.splice(-1, 0, {
    label: "Copy link",
    run: () => void attempt(async () => {
      await navigator.clipboard.writeText(`${location.origin}/p/${post.id}`);
      toast("Link copied");
    }),
  });
  const dialogs = (
    <>
      {dialog === "edit" && <EditPost post={post} onClose={() => setDialog(null)} />}
      {dialog === "delete" && (
        <Confirm
          title="Delete this post?" body="Its photos, likes and comments will be gone for good. To hide it instead, archive it."
          action="Delete" onClose={() => setDialog(null)}
          onYes={() => attempt(async () => {
            await api(`posts/${post.id}`, "DELETE");
            remove();
            void client.invalidateQueries({ queryKey: ["profile"] });
            toast("Post deleted");
            onGone?.();
          })}
        />
      )}
    </>
  );
  return { items, dialogs };
}

export function PostActions({ post, onComments }: { post: Post; onComments: () => void }) {
  const { share, attempt } = useApp();
  const { like, save } = usePostActions(post);
  return (
    <div className="actions">
      <button className={`action ${post.liked ? "is-liked" : ""}`} aria-pressed={post.liked} aria-label="Like" onClick={() => void attempt(like)}>
        <Heart fill={post.liked ? "currentColor" : "none"} />{!!post.likes && <span>{count(post.likes)}</span>}
      </button>
      <button className="action" aria-label={`Comments, ${post.comments}`} onClick={onComments}>
        <MessageSquare />{post.comments > 0 && <span>{count(post.comments)}</span>}
      </button>
      <button className="action" aria-label="Share" onClick={() => share(post)}><Forward /></button>
      <button className={`action push ${post.saved ? "is-saved" : ""}`} aria-pressed={post.saved} aria-label="Save" onClick={() => void attempt(save)}>
        <Bookmark fill={post.saved ? "currentColor" : "none"} />
      </button>
    </div>
  );
}

export function PostCard({ post, full, onGone }: { post: Post; full?: boolean; onGone?: () => void }) {
  const { attempt } = useApp();
  const { like } = usePostActions(post);
  const [dialog, setDialog] = useState<"likes" | "comments" | null>(null);
  const [open, setOpen] = useState(false);
  const menu = usePostMenu(post, onGone);
  const long = !full && !open && post.content.length > 220;
  const textOnly = post.media.length === 0;
  const body = post.content && (
    <p className="caption">
      <Rich text={long ? `${post.content.slice(0, 200).trimEnd()}… ` : post.content} />
      {long && <button className="link" onClick={() => setOpen(true)}>Read more</button>}
    </p>
  );
  return (
    <article className={`card post ${textOnly ? "post-text" : ""}`} aria-label={`Post by ${post.owner.username}`}>
      <header className="post-head">
        <Link to={`/u/${post.owner.username}`} className="person-link">
          <Avatar user={post.owner} size={42} />
          <span>
            <strong>{post.owner.username}</strong>
            <small>
              <Time date={post.created_at} />{post.edited && " · edited"}
              {post.location && <> · <MapPin size={12} aria-hidden="true" /> {post.location}</>}
            </small>
          </span>
        </Link>
        {post.owner.follow === "none" && <FollowButton user={post.owner} />}
        <Menu items={menu.items} label="Post options" />
      </header>
      {textOnly && <div className="post-words">{post.title && <h3>{post.title}</h3>}{body}</div>}
      {!textOnly && <Gallery post={post} onLike={() => void attempt(like)} />}
      <PostActions post={post} onComments={() => (full ? document.getElementById("comment-box")?.focus() : setDialog("comments"))} />
      <div className="post-foot">
        {!!post.likes && <button className="link strong" onClick={() => setDialog("likes")}>{plural(post.likes, "like")}</button>}
        {!textOnly && body}
        {!full && post.comments > 0 && (
          <button className="link muted" onClick={() => setDialog("comments")}>
            {post.comments === 1 ? "See the comment" : `See all ${count(post.comments)} comments`}
          </button>
        )}
      </div>
      {dialog === "likes" && <LikesDialog post={post} onClose={() => setDialog(null)} />}
      {dialog === "comments" && <CommentsDialog post={post} onClose={() => setDialog(null)} />}
      {menu.dialogs}
    </article>
  );
}

// Comments

function CommentRow({ comment, post, onReply, refresh }: { comment: Comment; post: Post; onReply: (c: Comment) => void; refresh: () => void }) {
  const { attempt, report } = useApp();
  const client = useQueryClient();
  const [liked, setLiked] = useState(comment.liked);
  useEffect(() => setLiked(comment.liked), [comment.liked]);
  const likes = comment.likes + Number(liked) - Number(comment.liked);
  return (
    <div className="comment">
      <Link to={`/u/${comment.user.username}`} aria-label={comment.user.username}><Avatar user={comment.user} size={34} /></Link>
      <div className="comment-main">
        <p><Link to={`/u/${comment.user.username}`} className="strong plain">{comment.user.username}</Link> <Rich text={comment.content} /></p>
        <div className="comment-meta">
          <Time date={comment.created_at} />
          {likes > 0 && <span>{plural(likes, "like")}</span>}
          {!post.comments_off && <button className="link" onClick={() => onReply(comment)}>Reply</button>}
          {comment.can_delete ? (
            <button className="link" onClick={() => void attempt(async () => {
              await api(`comments/${comment.id}`, "DELETE");
              patchPosts(client, (p) => p.id === post.id, (p) => ({ ...p, comments: Math.max(0, p.comments - 1 - comment.replies.length) }));
              refresh();
            })}>Delete</button>
          ) : (
            <button className="link" onClick={() => report({ target_type: "comment", target_id: comment.id })}>Report</button>
          )}
        </div>
      </div>
      <button
        className={`comment-like ${liked ? "is-liked" : ""}`} aria-label="Like comment" aria-pressed={liked}
        onClick={async () => {
          setLiked(!liked);
          if (!(await attempt(() => api(`comments/${comment.id}/like`, liked ? "DELETE" : "POST")))) setLiked(liked);
        }}
      >
        <Heart size={15} fill={liked ? "currentColor" : "none"} />
      </button>
    </div>
  );
}

export function Comments({ post }: { post: Post }) {
  const { attempt, me } = useApp();
  const client = useQueryClient();
  const query = usePages<Comment>(["comments", post.id], `posts/${post.id}/comments`);
  const [text, setText] = useState("");
  const [target, setTarget] = useState<Comment | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const refresh = () => void client.invalidateQueries({ queryKey: ["comments", post.id] });
  const reply = (comment: Comment) => {
    setTarget(comment);
    setText(`@${comment.user.username} `);
    input.current?.focus();
  };
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    const ok = await attempt(() => api(`posts/${post.id}/comments`, "POST", { content: text, parent_id: target?.id }));
    setBusy(false);
    if (!ok) return;
    setText("");
    setTarget(null);
    patchPosts(client, (p) => p.id === post.id, (p) => ({ ...p, comments: p.comments + 1 }));
    refresh();
  }
  return (
    <section className="comments" aria-label="Comments">
      <div className="scroll">
        {query.isPending && <Spinner />}
        {query.isError && <Problem error={query.error} retry={() => query.refetch()} />}
        {query.isSuccess && query.items.length === 0 && (
          <p className="muted pad">{post.comments_off ? "Comments are turned off." : "No comments yet. Say something kind."}</p>
        )}
        {query.items.map((comment) => (
          <div key={comment.id}>
            <CommentRow comment={comment} post={post} onReply={reply} refresh={refresh} />
            {comment.replies.length > 0 && (
              <div className="replies">
                {comment.replies.map((r) => <CommentRow key={r.id} comment={r} post={post} onReply={reply} refresh={refresh} />)}
              </div>
            )}
          </div>
        ))}
        <More query={query} />
      </div>
      {!post.comments_off && (
        <form className="comment-form" onSubmit={submit}>
          {target && (
            <p className="replying">Replying to {target.user.username}
              <button type="button" className="icon-button" aria-label="Stop replying" onClick={() => { setTarget(null); setText(""); }}><X size={15} /></button>
            </p>
          )}
          <div className="row">
            <Avatar user={me} size={34} />
            <input id="comment-box" ref={input} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} placeholder="Add a comment" aria-label="Add a comment" autoComplete="off" />
            <button className="button button-primary button-small" disabled={busy || !text.trim()}>Post</button>
          </div>
        </form>
      )}
    </section>
  );
}

export const CommentsDialog = ({ post, onClose }: { post: Post; onClose: () => void }) => (
  <Modal title="Comments" onClose={onClose} className="modal-comments"><Comments post={post} /></Modal>
);

// Grid

export function PostGrid({ query, empty, mosaic }: {
  query: ReturnType<typeof usePages<Post>>; empty: { title: string; text: string }; mosaic?: boolean;
}) {
  const navigate = useNavigate();
  if (query.isPending) return <Spinner />;
  if (query.isError) return <Problem error={query.error} retry={() => query.refetch()} />;
  if (query.items.length === 0) return <Empty title={empty.title}><p className="muted">{empty.text}</p></Empty>;
  return (
    <>
      <div className={`grid ${mosaic ? "mosaic" : ""}`}>
        {query.items.map((post) => {
          const cover = post.media[0];
          const image = cover && (cover.thumb ?? (cover.kind === "image" ? cover.url : null));
          return (
            <button
              key={post.id} className="tile" onClick={() => navigate(`/p/${post.id}`)}
              aria-label={`Post by ${post.owner.username}${post.content ? `: ${post.content.slice(0, 60)}` : ""}`}
            >
              {image ? <img src={image} alt="" loading="lazy" /> : <span className="tile-words">{post.title || post.content || "Video"}</span>}
              {(post.kind === "flicker" || cover?.kind === "video") && <Clapperboard className="tile-kind" size={18} />}
              {post.media.length > 1 && <Images className="tile-kind" size={18} />}
              <span className="tile-stats" aria-hidden="true">
                {post.likes !== null && <span><Heart size={16} fill="currentColor" />{count(post.likes)}</span>}
                <span><MessageSquare size={16} fill="currentColor" />{count(post.comments)}</span>
              </span>
            </button>
          );
        })}
      </div>
      <More query={query} />
    </>
  );
}
