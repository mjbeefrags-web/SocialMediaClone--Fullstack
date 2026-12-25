import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Eye, Heart, Pause, Play, Plus, Trash2, X } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api, type Conversation, type Person, type StoryGroup } from "../lib/api";
import { Avatar, Confirm, Menu, Modal, PersonRow, plural, Spinner, Time, useApp } from "./ui";

export const useStories = () => useQuery({ queryKey: ["stories"], queryFn: () => api<StoryGroup[]>("stories") });

/** Upright cards along the top of the feed. A gold edge means there's something new. */
export function StoryStrip() {
  const { compose, openStories } = useApp();
  const { data = [] } = useStories();
  return (
    <section className="strip" aria-label="Stories">
      <button className="lantern lantern-add" onClick={() => compose("story")}>
        <span className="lantern-plus"><Plus /></span>
        <span className="lantern-name">Add a story</span>
      </button>
      {data.map((group, i) => {
        const last = group.stories[group.stories.length - 1];
        const own = group.user.follow === "self";
        return (
          <button key={group.user.username} className={`lantern ${group.seen ? "" : "lantern-new"}`} onClick={() => openStories(data, i)}
            aria-label={`${own ? "Your story" : `Story by ${group.user.username}`}${group.seen ? "" : ", new"}`}>
            {(last.media.thumb ?? (last.media.kind === "image" && last.media.url)) && <img src={last.media.thumb ?? last.media.url} alt="" />}
            <Avatar user={group.user} size={34} />
            <span className="lantern-name">{own ? "Your story" : group.user.username}</span>
          </button>
        );
      })}
    </section>
  );
}

function Viewers({ id, onClose }: { id: number; onClose: () => void }) {
  const { data } = useQuery({ queryKey: ["viewers", id], queryFn: () => api<{ user: Person; liked: boolean }[]>(`stories/${id}/viewers`) });
  return (
    <Modal title="Seen by" onClose={onClose} className="modal-small">
      <div className="scroll">
        {!data ? <Spinner /> : data.length === 0 ? <p className="muted pad">Nobody yet.</p> : null}
        {data?.map(({ user, liked }) => (
          <PersonRow key={user.username} user={user} onClick={onClose}>{liked && <Heart className="is-liked" size={18} fill="currentColor" aria-label="Liked" />}</PersonRow>
        ))}
      </div>
    </Modal>
  );
}

const PHOTO_SECONDS = 6;

export function StoryViewer({ groups, start, onClose }: { groups: StoryGroup[]; start: number; onClose: () => void }) {
  const { attempt, toast, report } = useApp();
  const client = useQueryClient();
  const firstNew = (g: number) => Math.max(0, groups[g].stories.findIndex((s) => !s.seen));
  const [at, setAt] = useState({ group: start, story: firstNew(start) });
  const [part, setPart] = useState(0);
  const [held, setHeld] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [dialog, setDialog] = useState<"viewers" | "delete" | null>(null);
  const [text, setText] = useState("");
  const [replying, setReplying] = useState(false);
  const pressed = useRef(0);
  const [likes, setLikes] = useState<Record<number, boolean>>({});
  const video = useRef<HTMLVideoElement>(null);

  const group = groups[at.group];
  const story = group.stories[at.story];
  const own = group.user.follow === "self";
  const liked = likes[story.id] ?? story.liked;
  const paused = held || stopped || dialog !== null || replying || text !== "";

  const move = useCallback((by: 1 | -1) => {
    setPart(0);
    setText("");
    const next = at.story + by;
    if (groups[at.group].stories[next]) setAt({ ...at, story: next });
    else if (groups[at.group + by]) setAt({ group: at.group + by, story: by === 1 ? firstNew(at.group + 1) : groups[at.group - 1].stories.length - 1 });
    else if (by === 1) onClose();
  }, [at, groups, onClose]);

  useEffect(() => {
    if (!story.seen) api(`stories/${story.id}/view`, "POST").catch(() => {});
  }, [story.id, story.seen]);

  useEffect(() => () => {
    void client.invalidateQueries({ queryKey: ["stories"] });
    void client.invalidateQueries({ queryKey: ["profile"] });
  }, [client]);

  // Photos run on a timer; videos report their own progress.
  useEffect(() => {
    if (story.media.kind === "video") {
      if (paused) video.current?.pause();
      else video.current?.play().catch(() => {
        // Browsers may refuse sound until the person interacts.
        if (video.current) {
          video.current.muted = true;
          void video.current.play().catch(() => {});
        }
      });
      return;
    }
    if (paused) return;
    let frame = 0;
    let last = performance.now();
    let total = part;
    const step = (now: number) => {
      total += (now - last) / 1000 / PHOTO_SECONDS;
      last = now;
      if (total >= 1) return move(1);
      setPart(total);
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
    // `part` only seeds the timer when it resumes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [story.id, paused, move]);

  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      if (dialog || (e.target as HTMLElement).closest("input, [role=menu]")) return;
      if (e.key === "ArrowRight") move(1);
      else if (e.key === "ArrowLeft") move(-1);
      else if (e.key === " " && !(e.target as HTMLElement).closest("button, a")) {
        e.preventDefault();
        setStopped((s) => !s);
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [move, dialog]);

  /** A quick tap changes story. Letting go after holding to pause does not. */
  const tap = (by: 1 | -1) => { if (Date.now() - pressed.current < 350) move(by); };

  async function reply(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    const ok = await attempt(async () => {
      const chat = await api<Conversation>("conversations", "POST", { usernames: [group.user.username] });
      await api(`conversations/${chat.id}/messages`, "POST", { content: text, story_id: story.id });
    });
    if (ok) {
      setText("");
      toast("Reply sent");
    }
  }

  return (
    <Modal title={`Story by ${group.user.username}`} bare onClose={onClose} className="viewer">
      <div className="stage">
        <div className="bars" aria-hidden="true">
          {group.stories.map((s, i) => (
            <span key={s.id}><i style={{ transform: `scaleX(${i < at.story ? 1 : i === at.story ? part : 0})` }} /></span>
          ))}
        </div>
        <header className="stage-head">
          <Link to={`/u/${group.user.username}`} className="person-link" onClick={onClose}>
            <Avatar user={group.user} size={36} />
            <span><strong>{group.user.username}</strong><small><Time date={story.created_at} /></small></span>
          </Link>
          <button className="icon-button" aria-label={stopped ? "Resume" : "Pause"} onClick={() => setStopped(!stopped)}>{stopped ? <Play /> : <Pause />}</button>
          {!own && <Menu label="Story options" items={[{ label: "Report", danger: true, run: () => report({ target_type: "story", target_id: story.id }) }]} />}
          <button className="icon-button" aria-label="Close" onClick={onClose}><X /></button>
        </header>
        <div className="stage-media" onPointerDown={() => { pressed.current = Date.now(); setHeld(true); }} onPointerUp={() => setHeld(false)} onPointerCancel={() => setHeld(false)} onPointerLeave={() => setHeld(false)}>
          {story.media.kind === "image" ? (
            <img key={story.id} src={story.media.url} alt={story.caption || `Story by ${group.user.username}`} draggable={false} />
          ) : (
            <video
              key={story.id} ref={video} src={story.media.url} poster={story.media.thumb ?? undefined} playsInline
              onTimeUpdate={(e) => setPart(e.currentTarget.currentTime / (e.currentTarget.duration || 1))} onEnded={() => move(1)} onError={() => move(1)}
            />
          )}
          <button className="zone zone-back" tabIndex={-1} aria-hidden="true" onClick={() => tap(-1)} />
          <button className="zone zone-next" tabIndex={-1} aria-hidden="true" onClick={() => tap(1)} />
        </div>
        {story.caption && <p className="stage-caption">{story.caption}</p>}
        <footer className="stage-foot">
          {own ? (
            <>
              <button className="button button-glass" onClick={() => setDialog("viewers")}><Eye size={18} />Seen by {story.views}</button>
              <button className="icon-button push" aria-label="Delete story" onClick={() => setDialog("delete")}><Trash2 /></button>
            </>
          ) : (
            <>
              <form onSubmit={reply} className="stage-reply">
                <input value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} onFocus={() => setReplying(true)} onBlur={() => setReplying(false)} placeholder={`Reply to ${group.user.username}`} aria-label={`Reply to ${group.user.username}`} />
                {text.trim() && <button className="link strong">Send</button>}
              </form>
              <button
                className={`icon-button ${liked ? "is-liked" : ""}`} aria-label="Like story" aria-pressed={liked}
                onClick={async () => {
                  setLikes({ ...likes, [story.id]: !liked });
                  if (!(await attempt(() => api(`stories/${story.id}/like?liked=${!liked}`, "PUT")))) setLikes({ ...likes, [story.id]: liked });
                }}
              >
                <Heart fill={liked ? "currentColor" : "none"} />
              </button>
            </>
          )}
        </footer>
      </div>
      <button className="stage-arrow left" aria-label="Previous story" onClick={() => move(-1)}><ChevronLeft /></button>
      <button className="stage-arrow right" aria-label="Next story" onClick={() => move(1)}><ChevronRight /></button>
      {dialog === "viewers" && <Viewers id={story.id} onClose={() => setDialog(null)} />}
      {dialog === "delete" && (
        <Confirm
          title="Delete this story?" body={`It will disappear for everyone, including from your highlights. ${story.views ? `${plural(story.views, "person has", "people have")} seen it.` : ""}`}
          action="Delete" onClose={() => setDialog(null)}
          onYes={async () => {
            if (await attempt(() => api(`stories/${story.id}`, "DELETE"))) {
              toast("Story deleted");
              onClose();
            }
          }}
        />
      )}
    </Modal>
  );
}
