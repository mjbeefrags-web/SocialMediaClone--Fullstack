import { useQuery } from "@tanstack/react-query";
import { Check, Search } from "lucide-react";
import { type FormEvent, useState } from "react";
import { api, type Conversation, type Person, type Post } from "../lib/api";
import { useConversations, useDebounced } from "../lib/hooks";
import { Avatar, Modal, Spinner, useApp } from "./ui";

export interface Found {
  people: Person[];
  tags: { name: string; posts: number }[];
}

export function useSearch(text: string) {
  const q = useDebounced(text.trim());
  return useQuery({ queryKey: ["search", q], queryFn: () => api<Found>(`search?q=${encodeURIComponent(q)}`), enabled: q.length > 0 });
}

/** The other people in a chat, and what to call it. */
export function chatName(chat: Conversation) {
  const others = chat.members.filter((m) => m.user.follow !== "self").map((m) => m.user);
  return { others, name: chat.title || others.map((u) => (chat.group ? u.username : u.name || u.username)).join(", ") || "Just you" };
}

export function ChatAvatar({ chat, size = 48 }: { chat: Conversation; size?: number }) {
  const { others } = chatName(chat);
  if (others.length < 2) return others[0] ? <Avatar user={others[0]} size={size} /> : <span className="avatar" style={{ width: size, height: size }} />;
  return (
    <span className="avatar-pair" style={{ width: size, height: size }}>
      <Avatar user={others[0]} size={size * 0.7} /><Avatar user={others[1]} size={size * 0.7} />
    </span>
  );
}

export function PeoplePicker({ picked, onChange, hide = [] }: { picked: Person[]; onChange: (people: Person[]) => void; hide?: string[] }) {
  const { me } = useApp();
  const [text, setText] = useState("");
  const search = useSearch(`@${text.replace(/^@/, "")}`);
  const following = useQuery({ queryKey: ["people", me.username, "following"], queryFn: () => api<{ items: Person[] }>(`users/${me.username}/people/following`) });
  const searching = text.trim() !== "";
  const list = (searching ? search.data?.people : following.data?.items)?.filter((p) => p.username !== me.username && !hide.includes(p.username));
  const toggle = (person: Person) => {
    onChange(picked.some((p) => p.username === person.username) ? picked.filter((p) => p.username !== person.username) : [...picked, person]);
    setText("");
  };
  return (
    <>
      <label className="search"><Search size={18} /><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search people" aria-label="Search people" /></label>
      {picked.length > 0 && (
        <div className="chips">{picked.map((p) => <button type="button" key={p.username} className="chip" aria-pressed onClick={() => toggle(p)} aria-label={`Remove ${p.username}`}>{p.username} ×</button>)}</div>
      )}
      <div className="scroll picker">
        {!list ? <Spinner /> : list.length === 0 ? <p className="muted pad">{searching ? "Nobody by that name." : "People you follow show up here. Search to find anyone else."}</p> : null}
        {list?.map((p) => {
          const on = picked.some((x) => x.username === p.username);
          return (
            <button type="button" key={p.username} className="person pick" aria-pressed={on} onClick={() => toggle(p)}>
              <Avatar user={p} size={42} /><span><strong>{p.username}</strong><small>{p.name}</small></span>
              <span className={`tick ${on ? "on" : ""}`}>{on && <Check size={15} />}</span>
            </button>
          );
        })}
      </div>
    </>
  );
}

/** Sends a post to one or more chats. */
export function ShareDialog({ post, onClose }: { post: Post; onClose: () => void }) {
  const { attempt, toast } = useApp();
  const chats = useConversations();
  const [chatIds, setChatIds] = useState<number[]>([]);
  const [people, setPeople] = useState<Person[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const recent = chats.data?.filter((c) => c.can_send).slice(0, 6) ?? [];
  const total = chatIds.length + people.length;

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const ok = await attempt(async () => {
      const opened = await Promise.all(people.map((p) => api<Conversation>("conversations", "POST", { usernames: [p.username] })));
      const ids = new Set([...chatIds, ...opened.map((c) => c.id)]);
      await Promise.all([...ids].map((id) => api(`conversations/${id}/messages`, "POST", { post_id: post.id, content: note })));
    });
    setBusy(false);
    if (ok) {
      toast("Sent");
      onClose();
    }
  }
  return (
    <Modal title="Send to" onClose={onClose} className="modal-small">
      <form onSubmit={send} className="form">
        {recent.length > 0 && (
          <div className="recent">
            {recent.map((c) => {
              const on = chatIds.includes(c.id);
              return (
                <button type="button" key={c.id} aria-pressed={on} onClick={() => setChatIds(on ? chatIds.filter((i) => i !== c.id) : [...chatIds, c.id])}>
                  <ChatAvatar chat={c} size={52} /><span>{chatName(c).name}</span>{on && <Check size={15} className="recent-tick" />}
                </button>
              );
            })}
          </div>
        )}
        <PeoplePicker picked={people} onChange={setPeople} />
        {post.owner.follow !== "self" && <p className="muted small">If this account is private, only its followers will be able to open the post.</p>}
        <input value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="Add a message" aria-label="Add a message" />
        <button className="button button-primary" disabled={busy || total === 0}>{total > 1 ? `Send to ${total}` : "Send"}</button>
      </form>
    </Modal>
  );
}

const REASONS = [
  ["spam", "Spam or a scam"], ["harassment", "Bullying or harassment"], ["nudity", "Nudity or sexual content"],
  ["violence", "Violence or threats"], ["false-information", "False information"], ["other", "Something else"],
] as const;

export function ReportDialog({ target, onClose }: { target: object; onClose: () => void }) {
  const { attempt, toast } = useApp();
  const [reason, setReason] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await attempt(() => api("reports", "POST", { ...target, reason }))) {
      toast("Thanks. Your report was saved.");
      onClose();
    }
  }
  return (
    <Modal title="What's wrong?" onClose={onClose} className="modal-small">
      <form onSubmit={submit} className="form">
        {REASONS.map(([id, label]) => (
          <label key={id} className="switch"><input type="radio" name="reason" checked={reason === id} onChange={() => setReason(id)} />{label}</label>
        ))}
        <button className="button button-primary" disabled={!reason}>Send report</button>
      </form>
    </Modal>
  );
}
