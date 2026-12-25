import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CornerUpLeft, ImagePlus, Info, MessageCircleMore, PenLine, SendHorizontal, SmilePlus, Trash2, X } from "lucide-react";
import { type FormEvent, Fragment, useEffect, useRef, useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router";
import { Clip } from "../components/post";
import { ChatAvatar, chatName, PeoplePicker } from "../components/people";
import { ago, Avatar, Confirm, Empty, Modal, More, PersonRow, Problem, Spinner, useApp } from "../components/ui";
import { api, type Conversation, type Message, type Person, upload } from "../lib/api";
import { useConversations, usePages, useTyping } from "../lib/hooks";
import { isVideo, videoCover } from "../lib/media";

const EMOJI = ["❤️", "😂", "😮", "😢", "🔥", "👏"];

function NewChat({ onClose }: { onClose: () => void }) {
  const { attempt } = useApp();
  const navigate = useNavigate();
  const [people, setPeople] = useState<Person[]>([]);
  const [title, setTitle] = useState("");
  async function start(e: FormEvent) {
    e.preventDefault();
    await attempt(async () => {
      const chat = await api<Conversation>("conversations", "POST", { usernames: people.map((p) => p.username), title });
      onClose();
      navigate(`/messages/${chat.id}`);
    });
  }
  return (
    <Modal title="New message" onClose={onClose} className="modal-small">
      <form onSubmit={start} className="form">
        <PeoplePicker picked={people} onChange={setPeople} />
        {people.length > 1 && <label>Group name<input value={title} maxLength={60} onChange={(e) => setTitle(e.target.value)} placeholder="Optional" /></label>}
        <button className="button button-primary" disabled={!people.length}>{people.length > 1 ? "Start group" : "Start chat"}</button>
      </form>
    </Modal>
  );
}

function GroupInfo({ chat, onClose }: { chat: Conversation; onClose: () => void }) {
  const { attempt, toast } = useApp();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [title, setTitle] = useState(chat.title);
  const [adding, setAdding] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [people, setPeople] = useState<Person[]>([]);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["conversations"] });
    void client.invalidateQueries({ queryKey: ["conversation", chat.id] });
  };
  return (
    <Modal title={chat.group ? "Group details" : "Chat details"} onClose={onClose} className="modal-small">
      <div className="form">
        {chat.group && (
          <form className="row" onSubmit={async (e) => {
            e.preventDefault();
            if (await attempt(() => api(`conversations/${chat.id}`, "PATCH", { title }))) { refresh(); toast("Group renamed"); }
          }}>
            <input value={title} maxLength={60} onChange={(e) => setTitle(e.target.value)} aria-label="Group name" placeholder="Group name" />
            <button className="button button-small" disabled={title.trim() === chat.title}>Rename</button>
          </form>
        )}
        {adding ? (
          <>
            <PeoplePicker picked={people} onChange={setPeople} hide={chat.members.map((m) => m.user.username)} />
            <button className="button button-primary" disabled={!people.length} onClick={async () => {
              if (await attempt(() => api(`conversations/${chat.id}/members`, "POST", { usernames: people.map((p) => p.username) }))) {
                refresh();
                setAdding(false);
                setPeople([]);
              }
            }}>Add to group</button>
          </>
        ) : (
          <>
            <div className="scroll">{chat.members.map((m) => <PersonRow key={m.user.username} user={m.user} onClick={onClose} />)}</div>
            {chat.group && (
              <div className="row">
                <button className="button" onClick={() => setAdding(true)}>Add people</button>
                <button className="button button-danger push" onClick={() => setLeaving(true)}>Leave group</button>
              </div>
            )}
          </>
        )}
      </div>
      {leaving && (
        <Confirm title="Leave this group?" body="You won't get its messages any more. Someone in the group can add you back." action="Leave" onClose={() => setLeaving(false)}
          onYes={async () => {
            if (await attempt(() => api(`conversations/${chat.id}/members/me`, "DELETE"))) {
              refresh();
              onClose();
              navigate("/messages");
            }
          }} />
      )}
    </Modal>
  );
}

function Bubble({ message, group, partner, onReply, seen }: {
  message: Message; group: boolean; partner?: Person; onReply: () => void; seen: Person[];
}) {
  const { attempt, me, openStories } = useApp();
  const client = useQueryClient();
  const [picking, setPicking] = useState(false);
  const own = message.reactions.find((r) => r.username === me.username)?.emoji;
  const refresh = () => void client.invalidateQueries({ queryKey: ["messages"] });
  const react = (emoji: string) => {
    setPicking(false);
    return attempt(async () => {
      if (emoji === own) await api(`messages/${message.id}/reaction`, "DELETE");
      else await api(`messages/${message.id}/reaction`, "PUT", { emoji });
      refresh();
    });
  };
  const cover = message.post?.media[0];
  const tally = [...new Set(message.reactions.map((r) => r.emoji))];
  return (
    <div className={`message ${message.mine ? "mine" : ""}`}>
      {!message.mine && group && <Avatar user={message.sender} size={28} />}
      <div className="message-main">
        {!message.mine && group && <small className="muted">{message.sender.username}</small>}
        {message.unsent ? <p className="bubble unsent">Message unsent</p> : (
          <>
            {message.reply_to && <p className="quote"><strong>{message.reply_to.username}</strong> {message.reply_to.text}</p>}
            {message.media && (message.media.kind === "image"
              ? <a href={message.media.url} target="_blank" rel="noreferrer"><img className="message-media" src={message.media.url} alt={`Photo from ${message.sender.username}`} width={message.media.width ?? undefined} height={message.media.height ?? undefined} /></a>
              : <div className="message-media"><Clip media={message.media} /></div>)}
            {message.attachment === "post" && (message.post ? (
              <Link to={`/p/${message.post.id}`} className="shared">
                <span className="person-link"><Avatar user={message.post.owner} size={26} /><strong>{message.post.owner.username}</strong></span>
                {cover && <img src={cover.thumb ?? cover.url} alt="" />}
                {(message.post.title || message.post.content) && <p>{message.post.title || message.post.content}</p>}
              </Link>
            ) : <p className="shared muted pad">This post isn't available to you.</p>)}
            {message.attachment === "story" && (message.story ? (
              <button className="shared shared-story" onClick={() => openStories([{ user: message.story!.views === null && partner ? partner : me, seen: true, stories: [message.story!] }])}>
                <small>{message.mine ? "You replied to a story" : "Replied to a story"}</small>
                {message.story.media.thumb && <img src={message.story.media.thumb} alt="Story" />}
              </button>
            ) : <p className="shared muted pad">This story has ended.</p>)}
            {message.content && <p className="bubble">{message.content}</p>}
            {tally.length > 0 && <span className="reactions" title={message.reactions.map((r) => `${r.username} ${r.emoji}`).join(", ")}>{tally.join("")}{message.reactions.length > 1 && ` ${message.reactions.length}`}</span>}
          </>
        )}
        {seen.length > 0 && <small className="muted seen">Seen{group ? ` by ${seen.map((u) => u.username).join(", ")}` : ""}</small>}
      </div>
      {!message.unsent && (
        <div className={`message-tools ${picking ? "open" : ""}`}>
          {picking ? EMOJI.map((e) => <button key={e} className={e === own ? "on" : ""} aria-label={`React ${e}`} onClick={() => void react(e)}>{e}</button>) : (
            <>
              <button aria-label="React" onClick={() => setPicking(true)}><SmilePlus size={17} /></button>
              <button aria-label="Reply" onClick={onReply}><CornerUpLeft size={17} /></button>
              {message.mine && <button aria-label="Unsend" onClick={() => void attempt(async () => { await api(`messages/${message.id}`, "DELETE"); refresh(); })}><Trash2 size={17} /></button>}
            </>
          )}
          {picking && <button aria-label="Close reactions" onClick={() => setPicking(false)}><X size={17} /></button>}
        </div>
      )}
    </div>
  );
}

function Thread({ id }: { id: number }) {
  const { attempt, toast } = useApp();
  const client = useQueryClient();
  const chat = useQuery({ queryKey: ["conversation", id], queryFn: () => api<Conversation>(`conversations/${id}`) });
  const query = usePages<Message>(["messages", id], `conversations/${id}/messages`);
  const typing = useTyping(id);
  const [text, setText] = useState("");
  const [file, setFile] = useState<{ file: File; url: string } | null>(null);
  const [target, setTarget] = useState<Message | null>(null);
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const newest = query.items[0]?.id;

  // Mark as read only while the chat is actually being looked at.
  useEffect(() => {
    if (!newest) return;
    const read = () => {
      if (document.visibilityState !== "visible") return;
      api(`conversations/${id}/read`, "POST").then(() => {
        void client.invalidateQueries({ queryKey: ["counts"] });
        void client.invalidateQueries({ queryKey: ["conversations"] });
      }, () => {});
    };
    read();
    document.addEventListener("visibilitychange", read);
    return () => document.removeEventListener("visibilitychange", read);
  }, [id, newest, client]);

  useEffect(() => () => { if (file) URL.revokeObjectURL(file.url); }, [file]);

  if (chat.isPending) return <Spinner />;
  if (chat.isError) return <Problem error={chat.error} />;
  const { name, others } = chatName(chat.data);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    if (busy || (!text.trim() && !file)) return;
    setBusy(true);
    const ok = await attempt(async () => {
      const media = file ? await upload(file.file, isVideo(file.file) ? await videoCover(file.file) : null) : null;
      await api(`conversations/${id}/messages`, "POST", { content: text, media_id: media?.id, reply_to_id: target?.id });
      await client.invalidateQueries({ queryKey: ["messages", id] });
    });
    setBusy(false);
    if (ok) {
      setText("");
      setFile(null);
      setTarget(null);
      list.current?.scrollTo({ top: 0 });
      void client.invalidateQueries({ queryKey: ["conversations"] });
    }
    input.current?.focus();
  }
  const choose = (next?: File) => {
    if (!next) return;
    if (!next.type.startsWith("image/") && !isVideo(next)) toast("Choose a photo or a video.");
    else setFile({ file: next, url: URL.createObjectURL(next) });
  };
  const lastMine = query.items.find((m) => m.mine);
  const readers = lastMine && lastMine.id === newest ? chat.data.members.filter((m) => m.user.follow !== "self" && m.last_read_id >= lastMine.id).map((m) => m.user) : [];

  return (
    <section className="thread" aria-label={`Chat with ${name}`}>
      <header className="thread-head">
        <Link to="/messages" className="icon-button thread-back" aria-label="Back to all chats"><ArrowLeft /></Link>
        <ChatAvatar chat={chat.data} size={42} />
        <div className="thread-name">
          <strong>{chat.data.group || !others[0] ? name : <Link className="plain" to={`/u/${others[0].username}`}>{name}</Link>}</strong>
          <small className="muted" aria-live="polite">
            {typing.names.length ? (chat.data.group ? `${typing.names.join(", ")} typing…` : "typing…") : chat.data.group ? `${chat.data.members.length} people` : others[0]?.username}
          </small>
        </div>
        <button className="icon-button push" aria-label="Chat details" onClick={() => setInfo(true)}><Info /></button>
      </header>
      <div className="thread-list" ref={list}>
        {query.isPending && <Spinner />}
        {query.isSuccess && query.items.length === 0 && <Empty icon={<ChatAvatar chat={chat.data} size={72} />} title={`Say hello to ${name}`} />}
        {query.items.map((m, i) => {
          const older = query.items[i + 1];
          const gap = !older || new Date(m.created_at).getTime() - new Date(older.created_at).getTime() > 3600_000;
          return (
            <Fragment key={m.id}>
              <Bubble message={m} group={chat.data.group} partner={others[0]} onReply={() => { setTarget(m); input.current?.focus(); }} seen={m === lastMine ? readers : []} />
              {gap && <time className="thread-time" dateTime={m.created_at}>{new Date(m.created_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit", day: "numeric", month: "short" })}</time>}
            </Fragment>
          );
        })}
        <More query={query} />
      </div>
      {chat.data.can_send ? (
        <form className="thread-form" onSubmit={send}>
          {target && <p className="replying"><span>Replying to <strong>{target.sender.username}</strong> {target.content}</span><button type="button" className="icon-button" aria-label="Stop replying" onClick={() => setTarget(null)}><X size={16} /></button></p>}
          {file && (
            <div className="attached">
              {isVideo(file.file) ? <video src={file.url} muted /> : <img src={file.url} alt="Photo to send" />}
              <button type="button" className="icon-button" aria-label="Remove attachment" onClick={() => setFile(null)}><X size={16} /></button>
            </div>
          )}
          <div className="row">
            <input ref={picker} type="file" hidden accept="image/*,video/mp4,video/webm" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
            <button type="button" className="icon-button" aria-label="Add a photo or video" onClick={() => picker.current?.click()}><ImagePlus /></button>
            <textarea
              ref={input} rows={1} value={text} maxLength={2000} placeholder="Write a message" aria-label="Write a message"
              onChange={(e) => { setText(e.target.value); if (e.target.value) typing.tell(); }}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) void send(e); }}
              onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); choose(e.clipboardData.files[0]); } }}
            />
            <button className="send" aria-label="Send" disabled={busy || (!text.trim() && !file)}><SendHorizontal /></button>
          </div>
        </form>
      ) : <p className="muted pad center">You can't send messages in this chat.</p>}
      {info && <GroupInfo chat={chat.data} onClose={() => setInfo(false)} />}
    </section>
  );
}

export default function Messages() {
  const { id } = useParams();
  const chats = useConversations();
  const [creating, setCreating] = useState(false);
  return (
    <div className={`inbox ${id ? "has-thread" : ""}`}>
      <aside className="inbox-list" aria-label="Chats">
        <header className="row"><h1>Messages</h1><button className="icon-button push" aria-label="New message" onClick={() => setCreating(true)}><PenLine /></button></header>
        {chats.isPending && <Spinner />}
        {chats.isError && <Problem error={chats.error} retry={() => chats.refetch()} />}
        {chats.data?.length === 0 && <p className="muted pad">No chats yet. Start one with the pen button.</p>}
        {chats.data?.map((chat) => (
          <NavLink key={chat.id} to={`/messages/${chat.id}`} className={`inbox-item ${chat.unread ? "unread" : ""}`}>
            <ChatAvatar chat={chat} size={50} />
            <span className="inbox-text">
              <strong>{chatName(chat).name}</strong>
              <small>{chat.preview || "New group"}</small>
            </span>
            <span className="inbox-side"><small>{ago(chat.last_at)}</small>{chat.unread > 0 && <b className="badge" aria-label={`${chat.unread} unread`}>{chat.unread}</b>}</span>
          </NavLink>
        ))}
      </aside>
      {id ? <Thread key={id} id={Number(id)} /> : (
        <div className="inbox-blank">
          <Empty icon={<MessageCircleMore size={34} />} title="Pick a chat"><button className="button button-primary" onClick={() => setCreating(true)}>New message</button></Empty>
        </div>
      )}
      {creating && <NewChat onClose={() => setCreating(false)} />}
    </div>
  );
}
