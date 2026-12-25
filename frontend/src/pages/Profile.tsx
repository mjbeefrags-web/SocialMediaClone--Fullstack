import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Clapperboard, LayoutGrid, Link as LinkIcon, Lock, Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { PostGrid } from "../components/post";
import {
  Avatar, Confirm, count, Empty, FollowButton, Menu, Modal, More, PersonRow, Problem, Rich, Spinner, useApp,
} from "../components/ui";
import { api, type Conversation, type Highlight, type Person, type Post, type Profile as ProfileData, type Story, type StoryGroup } from "../lib/api";
import { patchPosts, usePages } from "../lib/hooks";

function PeopleDialog({ user, side, onClose }: { user: ProfileData; side: "followers" | "following"; onClose: () => void }) {
  const { attempt } = useApp();
  const client = useQueryClient();
  const query = usePages<Person>(["people", user.username, side, "pages"], `users/${user.username}/people/${side}`);
  return (
    <Modal title={side === "followers" ? "Followers" : "Following"} onClose={onClose} className="modal-small">
      <div className="scroll">
        {query.isPending ? <Spinner /> : query.items.length === 0 ? <p className="muted pad">Nobody yet.</p> : null}
        {query.items.map((p) => (
          <PersonRow key={p.username} user={p} onClick={onClose}>
            {user.follow === "self" && side === "followers" ? (
              <button className="button button-small" onClick={() => void attempt(async () => {
                await api(`users/${p.username}/follower`, "DELETE");
                void client.invalidateQueries({ queryKey: ["people"] });
                void client.invalidateQueries({ queryKey: ["profile"] });
              })}>Remove</button>
            ) : <FollowButton user={p} />}
          </PersonRow>
        ))}
        <More query={query} />
      </div>
    </Modal>
  );
}

function HighlightEditor({ current, onClose }: { current?: Highlight; onClose: () => void }) {
  const { attempt, me } = useApp();
  const client = useQueryClient();
  const query = usePages<Story>(["story-archive"], "stories/archive");
  const [title, setTitle] = useState(current?.title ?? "");
  const [picked, setPicked] = useState<number[]>(current?.story_ids ?? []);
  const done = async (work: () => Promise<unknown>) => {
    if (!(await attempt(work))) return;
    void client.invalidateQueries({ queryKey: ["highlights", me.username] });
    onClose();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void done(() => api(current ? `highlights/${current.id}` : "highlights", current ? "PUT" : "POST", { title, story_ids: picked }));
  };
  return (
    <Modal title={current ? "Edit highlight" : "New highlight"} onClose={onClose}>
      <form onSubmit={submit} className="form">
        <label>Name<input required maxLength={30} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        {query.isSuccess && query.items.length === 0 && <p className="muted">Share a story first, then you can keep it here.</p>}
        <div className="story-picker">
          {query.items.map((s) => {
            const on = picked.includes(s.id);
            return (
              <button type="button" key={s.id} aria-pressed={on} aria-label={`Story from ${new Date(s.created_at).toLocaleDateString()}`} onClick={() => setPicked(on ? picked.filter((i) => i !== s.id) : [...picked, s.id])}>
                {s.media.thumb && <img src={s.media.thumb} alt="" />}{on && <span className="tick on"><Check size={15} /></span>}
              </button>
            );
          })}
        </div>
        <More query={query} />
        <div className="row">
          {current && <button type="button" className="button button-danger" onClick={() => void done(() => api(`highlights/${current.id}`, "DELETE"))}>Delete highlight</button>}
          <button className="button button-primary push" disabled={!picked.length || !title.trim()}>Save</button>
        </div>
      </form>
    </Modal>
  );
}

function Highlights({ username, own }: { username: string; own: boolean }) {
  const { attempt, openStories } = useApp();
  const { data = [] } = useQuery({ queryKey: ["highlights", username], queryFn: () => api<Highlight[]>(`users/${username}/highlights`) });
  const [editing, setEditing] = useState<Highlight | "new" | null>(null);
  if (!own && data.length === 0) return null;
  return (
    <section className="highlights" aria-label="Highlights">
      {data.map((h) => (
        <div key={h.id} className="highlight">
          <button onClick={() => void attempt(async () => openStories([await api<StoryGroup>(`highlights/${h.id}`)]))}>
            <span className="highlight-cover">{h.cover && <img src={h.cover} alt="" />}</span>{h.title}
          </button>
          {own && <button className="link small" onClick={() => setEditing(h)} aria-label={`Edit ${h.title}`}>Edit</button>}
        </div>
      ))}
      {own && <div className="highlight"><button onClick={() => setEditing("new")}><span className="highlight-cover"><Plus /></span>New</button></div>}
      {editing && <HighlightEditor current={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

export default function Profile() {
  const username = useParams().username!.toLowerCase();
  const { attempt, toast, openStories, report } = useApp();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [dialog, setDialog] = useState<"followers" | "following" | "block" | null>(null);
  const tab = params.get("tab") === "flickers" ? "flicker" : "post";
  const profile = useQuery({ queryKey: ["profile", username], queryFn: () => api<ProfileData>(`users/${username}`) });
  const user = profile.data;
  const posts = usePages<Post>(["posts", "user", username, tab], `users/${username}/posts?kind=${tab}`, !!user?.can_view);

  if (profile.isPending) return <Spinner />;
  if (!user) return <Problem error={profile.error} />;
  const own = user.follow === "self";
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["profile"] });
    void client.invalidateQueries({ queryKey: ["posts"] });
    void client.invalidateQueries({ queryKey: ["stories"] });
  };
  const block = async () => {
    const ok = await attempt(() => api(`users/${username}/block`, user.blocked ? "DELETE" : "POST"));
    if (!ok) return;
    patchPosts(client, (p) => p.owner.username === username, () => null);
    refresh();
    toast(user.blocked ? `${username} is unblocked` : `${username} is blocked`);
  };
  const stat = (n: number, label: string, side?: "followers" | "following") =>
    side && user.can_view ? <button onClick={() => setDialog(side)}><b>{count(n)}</b> {label}</button> : <span><b>{count(n)}</b> {label}</span>;
  const picture = <Avatar user={user} size={112} ring={user.has_story ? "new" : undefined} />;

  return (
    <div className="wide">
      <section className="profile">
        {user.has_story ? (
          <button className="profile-picture" aria-label={`Open ${username}'s story`} onClick={() => void attempt(async () => openStories(await api<StoryGroup[]>(`users/${username}/stories`)))}>{picture}</button>
        ) : <span className="profile-picture">{picture}</span>}
        <div className="profile-main">
          <div className="profile-title">
            <h1>{user.name || user.username}</h1>
            <p>@{user.username}{user.is_private && <Lock size={14} aria-label="Private account" />}{user.follows_you && <span className="chip-static">Follows you</span>}</p>
          </div>
          {user.bio && <p className="profile-bio"><Rich text={user.bio} /></p>}
          {user.website && <a className="profile-link" href={user.website} target="_blank" rel="noreferrer nofollow"><LinkIcon size={15} />{user.website.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}</a>}
          {user.shared.length > 0 && <p className="profile-shared">Followed by {user.shared.join(", ")}</p>}
          <div className="profile-stats">
            {stat(user.posts, user.posts === 1 ? "post" : "posts")}
            {stat(user.followers, user.followers === 1 ? "follower" : "followers", "followers")}
            {stat(user.following, "following", "following")}
          </div>
        </div>
        <div className="profile-actions">
          {own ? <Link className="button button-glass" to="/settings">Edit profile</Link> : user.blocked ? <button className="button" onClick={() => void block()}>Unblock</button> : (
            <>
              <FollowButton user={user} back={user.follows_you} onChange={refresh} />
              <button className="button button-small button-glass" onClick={() => void attempt(async () => navigate(`/messages/${(await api<Conversation>("conversations", "POST", { usernames: [username] })).id}`))}>Message</button>
            </>
          )}
          {!own && <Menu label="Account options" items={[
            { label: "Report", run: () => report({ target_type: "user", username }) },
            { label: user.blocked ? "Unblock" : "Block", danger: !user.blocked, run: () => (user.blocked ? void block() : setDialog("block")) },
          ]} />}
        </div>
      </section>

      {user.can_view ? (
        <>
          <Highlights username={username} own={own} />
          <div className="tabs" role="tablist" aria-label="Profile">
            <button role="tab" aria-selected={tab === "post"} onClick={() => setParams({}, { replace: true })}><LayoutGrid size={17} />Posts</button>
            <button role="tab" aria-selected={tab === "flicker"} onClick={() => setParams({ tab: "flickers" }, { replace: true })}><Clapperboard size={17} />Flickers</button>
          </div>
          <PostGrid query={posts} empty={own ? { title: "Nothing here yet", text: "Use Share in the menu to post your first one." } : { title: "Nothing here yet", text: `When ${username} shares something, you'll see it here.` }} />
        </>
      ) : (
        <Empty icon={<Lock size={30} />} title={user.blocked ? `You blocked ${username}` : "This account is private"}>
          <p className="muted">{user.blocked ? "Unblock them to see their posts." : user.follow === "requested" ? "Your request is waiting for an answer." : "Ask to follow it to see photos and videos."}</p>
        </Empty>
      )}

      {(dialog === "followers" || dialog === "following") && <PeopleDialog user={user} side={dialog} onClose={() => setDialog(null)} />}
      {dialog === "block" && <Confirm title={`Block ${username}?`} body="You won't see each other's posts, stories or profiles, and you can't message each other. They won't be told." action="Block" onYes={block} onClose={() => setDialog(null)} />}
    </div>
  );
}
