import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Clapperboard, Hash } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { Clip, Comments, CommentsDialog, PostActions, PostCard, PostGrid } from "../components/post";
import { StoryStrip } from "../components/stories";
import { Avatar, Empty, FollowButton, More, PersonRow, plural, Problem, Rich, Spinner, Time, useApp } from "../components/ui";
import { api, type Notice, type Person, type Post, type Story } from "../lib/api";
import { calmMotion, useInView, usePages } from "../lib/hooks";

const useSuggestions = () => useQuery({ queryKey: ["suggestions"], queryFn: () => api<Person[]>("suggestions") });
const useTrending = () => useQuery({ queryKey: ["trending"], queryFn: () => api<{ name: string; posts: number }[]>("trending") });

function Suggestions({ limit }: { limit: number }) {
  const { data } = useSuggestions();
  if (!data?.length) return null;
  return (
    <section className="card side-card">
      <h2>People to meet</h2>
      {data.slice(0, limit).map((u) => <PersonRow key={u.username} user={u}><FollowButton user={u} /></PersonRow>)}
    </section>
  );
}

function Trending() {
  const { data } = useTrending();
  if (!data?.length) return null;
  return (
    <section className="card side-card">
      <h2>Tonight's tags</h2>
      <div className="tag-list">
        {data.map((t) => <Link key={t.name} to={`/tags/${t.name}`}><span>#{t.name}</span><small>{plural(t.posts, "post")}</small></Link>)}
      </div>
    </section>
  );
}

export function Home() {
  const query = usePages<Post>(["posts", "feed"], "feed");
  const quiet = query.isSuccess && query.items.length === 0;
  return (
    <div className="home">
      <div className="feed">
        <h1 className="sr-only">Home</h1>
        <StoryStrip />
        {query.isPending && <Spinner />}
        {query.isError && <Problem error={query.error} retry={() => query.refetch()} />}
        {quiet && (
          <>
            <Empty title="It's quiet in here"><p className="muted">Follow a few people and their posts will land here.</p></Empty>
            <Suggestions limit={8} />
          </>
        )}
        {query.items.map((post) => <PostCard key={post.id} post={post} />)}
        <More query={query} />
        {query.isSuccess && query.items.length > 0 && !query.hasNextPage && <p className="muted center pad">That's everything. <Link to="/explore">Explore more</Link></p>}
      </div>
      <aside className="rail">{!quiet && <Suggestions limit={5} />}<Trending /></aside>
    </div>
  );
}

export function Explore() {
  const query = usePages<Post>(["posts", "explore"], "explore");
  const { data: tags = [] } = useTrending();
  return (
    <div className="wide">
      <h1>Explore</h1>
      {tags.length > 0 && <div className="chips">{tags.map((t) => <Link key={t.name} className="chip" to={`/tags/${t.name}`}>#{t.name}</Link>)}</div>}
      <PostGrid mosaic query={query} empty={{ title: "You've seen it all", text: "New posts from people you don't follow will show up here." }} />
    </div>
  );
}

export function Tag() {
  const name = useParams().name!.toLowerCase();
  const query = usePages<Post>(["posts", "tag", name], `tags/${encodeURIComponent(name)}`);
  const total = query.data?.pages[0].total;
  return (
    <div className="wide">
      <header className="tag-head"><span><Hash size={30} /></span><div><h1>{name}</h1>{total !== undefined && <p className="muted">{plural(total, "post")}</p>}</div></header>
      <PostGrid query={query} empty={{ title: "No posts with this tag", text: "Add it to a caption to start it off." }} />
    </div>
  );
}

export function PostPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const { data, isPending, error } = useQuery({ queryKey: ["post", id], queryFn: () => api<Post>(`posts/${id}`) });
  if (isPending) return <Spinner />;
  if (!data) return error ? <Problem error={error} /> : null;
  return (
    <div className="post-page">
      <PostCard full post={data} onGone={() => navigate(`/u/${data.owner.username}`, { replace: true })} />
      <div className="card comments-card"><h2>Comments</h2><Comments post={data} /></div>
    </div>
  );
}

// Flickers

function Flicker({ post }: { post: Post }) {
  const [ref, inView] = useInView<HTMLElement>(0.6);
  const [comments, setComments] = useState(false);
  return (
    <article ref={ref} className="flicker" aria-label={`Flicker by ${post.owner.username}`}>
      <div className="flicker-frame">
        <Clip media={post.media[0]} active={inView && !comments} fill />
        <div className="flicker-info">
          <div className="row">
            <Link to={`/u/${post.owner.username}`} className="person-link"><Avatar user={post.owner} size={38} /><strong>{post.owner.username}</strong></Link>
            {post.owner.follow === "none" && <FollowButton user={post.owner} />}
          </div>
          {post.content && <p><Rich text={post.content} /></p>}
        </div>
      </div>
      <PostActions post={post} onComments={() => setComments(true)} />
      {comments && <CommentsDialog post={post} onClose={() => setComments(false)} />}
    </article>
  );
}

export function Flickers() {
  const { compose } = useApp();
  const query = usePages<Post>(["posts", "flickers"], "flickers");
  const reel = useRef<HTMLDivElement>(null);
  const go = (by: 1 | -1) => reel.current?.scrollBy({ top: by * reel.current.clientHeight, behavior: calmMotion() ? "auto" : "smooth" });
  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, dialog, [role=menu]")) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        go(e.key === "ArrowDown" ? 1 : -1);
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, []);
  if (query.isPending) return <Spinner />;
  if (query.isError) return <Problem error={query.error} retry={() => query.refetch()} />;
  if (!query.items.length) {
    return <Empty icon={<Clapperboard size={32} />} title="No Flickers yet"><p className="muted">Short videos from everyone on Nocturne play here.</p><button className="button button-primary" onClick={() => compose("flicker")}>Share the first one</button></Empty>;
  }
  return (
    <div className="flickers">
      <h1 className="sr-only">Flickers</h1>
      <div className="reel" ref={reel} tabIndex={0} aria-label="Flickers, use the up and down arrow keys">
        {query.items.map((p) => <Flicker key={p.id} post={p} />)}
        <More query={query} />
      </div>
      <div className="reel-nav">
        <button className="icon-button" aria-label="Previous Flicker" onClick={() => go(-1)}><ArrowUp /></button>
        <button className="icon-button" aria-label="Next Flicker" onClick={() => go(1)}><ArrowDown /></button>
      </div>
    </div>
  );
}

// Activity

const SAYS: Record<string, string> = {
  like: "liked your post", comment: "commented", reply: "replied to you", mention: "mentioned you", comment_like: "liked your comment",
  follow: "started following you", follow_accept: "accepted your follow request", story_like: "liked your story",
};

export function Activity() {
  const { attempt } = useApp();
  const client = useQueryClient();
  const query = usePages<Notice>(["notifications"], "notifications");
  const requests = usePages<Person>(["requests"], "follow-requests");
  const newest = query.items[0]?.id;
  useEffect(() => {
    if (newest) api("notifications/read", "POST").then(() => client.invalidateQueries({ queryKey: ["counts"] }), () => {});
  }, [newest, client]);
  const answer = (username: string, yes: boolean) => attempt(async () => {
    await api(`follow-requests/${username}`, yes ? "POST" : "DELETE");
    for (const key of ["requests", "notifications", "counts", "profile"]) void client.invalidateQueries({ queryKey: [key] });
  });
  return (
    <div className="narrow">
      <h1>Activity</h1>
      {requests.items.length > 0 && (
        <section className="card side-card">
          <h2>Follow requests</h2>
          {requests.items.map((u) => (
            <PersonRow key={u.username} user={u}>
              <div className="row"><button className="button button-small button-primary" onClick={() => void answer(u.username, true)}>Accept</button><button className="button button-small" onClick={() => void answer(u.username, false)}>Decline</button></div>
            </PersonRow>
          ))}
          <More query={requests} />
        </section>
      )}
      {query.isPending && <Spinner />}
      {query.isError && <Problem error={query.error} retry={() => query.refetch()} />}
      {query.isSuccess && !query.items.length && !requests.items.length && <Empty title="Nothing yet"><p className="muted">Likes, comments and new followers will show up here.</p></Empty>}
      <ul className="notices">
        {query.items.map((n) => (
          <li key={n.id} className={n.read ? "" : "fresh"}>
            <Link to={`/u/${n.actor.username}`} aria-label={n.actor.username}><Avatar user={n.actor} size={44} /></Link>
            <p>
              <Link className="strong plain" to={`/u/${n.actor.username}`}>{n.actor.username}</Link>{" "}
              {n.post_id ? <Link className="plain" to={`/p/${n.post_id}`}>{SAYS[n.kind] ?? n.kind}{n.text && `: ${n.text}`}</Link> : SAYS[n.kind] ?? n.kind}{" "}
              <small className="muted"><Time date={n.created_at} /></small>
            </p>
            {n.kind === "follow" ? <FollowButton user={n.actor} back /> : n.thumb && (n.post_id ? <Link to={`/p/${n.post_id}`} tabIndex={-1} aria-hidden="true"><img src={n.thumb} alt="" /></Link> : <img src={n.thumb} alt="" />)}
          </li>
        ))}
      </ul>
      <More query={query} />
    </div>
  );
}

// Library: saved, liked and archived

const SHELVES = [
  { id: "saved", label: "Saved", empty: { title: "Nothing saved", text: "Use the bookmark on a post to keep it here. Only you can see this." } },
  { id: "liked", label: "Liked", empty: { title: "No likes yet", text: "Posts you like will be listed here." } },
  { id: "archive", label: "Archive", empty: { title: "Your archive is empty", text: "Archive a post to hide it from everyone without deleting it." } },
] as const;

function PastStories() {
  const { me, openStories } = useApp();
  const query = usePages<Story>(["story-archive"], "stories/archive");
  if (query.isPending) return <Spinner />;
  if (!query.items.length) return <Empty title="No stories yet"><p className="muted">Every story you share is kept here for you.</p></Empty>;
  return (
    <>
      <div className="grid">
        {query.items.map((s) => (
          <button key={s.id} className="tile tile-tall" aria-label={`Story from ${new Date(s.created_at).toLocaleDateString()}`} onClick={() => openStories([{ user: me, seen: true, stories: [s] }])}>
            {s.media.thumb && <img src={s.media.thumb} alt="" loading="lazy" />}
            <span className="tile-date">{new Date(s.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span>
          </button>
        ))}
      </div>
      <More query={query} />
    </>
  );
}

function Shelf({ id, empty }: { id: string; empty: { title: string; text: string } }) {
  return <PostGrid query={usePages<Post>(["posts", id], id)} empty={empty} />;
}

export function Library() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "saved";
  const shelf = SHELVES.find((s) => s.id === tab);
  return (
    <div className="wide">
      <h1>Library</h1>
      <div className="tabs" role="tablist" aria-label="Library">
        {[...SHELVES, { id: "stories", label: "Past stories" }].map((s) => <button key={s.id} role="tab" aria-selected={tab === s.id} onClick={() => setParams({ tab: s.id }, { replace: true })}>{s.label}</button>)}
      </div>
      {shelf ? <Shelf key={shelf.id} id={shelf.id} empty={shelf.empty} /> : <PastStories />}
    </div>
  );
}
