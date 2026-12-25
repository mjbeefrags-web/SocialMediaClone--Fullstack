import { EllipsisVertical, LoaderCircle, X } from "lucide-react";
import {
  createContext, Fragment, type ReactNode, useCallback, useContext, useEffect, useId, useMemo, useRef, useState,
} from "react";
import { Link } from "react-router";
import type { FollowState, Me, Person, Post, StoryGroup } from "../lib/api";
import { message } from "../lib/api";
import { useFollow } from "../lib/hooks";

// What any screen can ask the app to do

export interface AppActions {
  me: Me;
  toast: (text: string) => void;
  attempt: (work: () => Promise<unknown>) => Promise<boolean>;
  compose: (mode?: "post" | "story" | "flicker") => void;
  openStories: (groups: StoryGroup[], start?: number) => void;
  share: (post: Post) => void;
  report: (target: { target_type: string; target_id?: number; username?: string }) => void;
}

export const AppContext = createContext<AppActions | null>(null);
export const useApp = () => useContext(AppContext)!;

export function useToast() {
  const [text, setText] = useState("");
  const timer = useRef(0);
  const toast = useCallback((next: string) => {
    window.clearTimeout(timer.current);
    setText(next);
    timer.current = window.setTimeout(() => setText(""), 4000);
  }, []);
  const attempt = useCallback(
    async (work: () => Promise<unknown>) => {
      try {
        await work();
        return true;
      } catch (error) {
        toast(message(error));
        return false;
      }
    },
    [toast],
  );
  // A popover sits above open dialogs, which ordinary elements can't do.
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (text) ref.current?.showPopover?.();
    else ref.current?.hidePopover?.();
  }, [text]);
  const view = <div ref={ref} popover="manual" className="toast" role="status">{text}</div>;
  return { toast, attempt, view };
}

// Small pieces

export function Owl({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 12 8 5l7 5M27 12l-3-7-7 5" />
      <path d="M5 17a11 11 0 0 1 22 0c0 6-5 10-11 10S5 23 5 17Z" />
      <circle cx="12" cy="17" r="2" fill="currentColor" stroke="none" />
      <circle cx="20" cy="17" r="2" fill="currentColor" stroke="none" />
      <path d="m14 21 2 2 2-2" strokeWidth="1.7" />
    </svg>
  );
}

export const Brand = () => (
  <Link to="/" className="brand" aria-label="Nocturne home">
    <span className="brand-mark"><Owl /></span>
    <span className="brand-name">nocturne</span>
  </Link>
);

export const Spinner = () => <div className="spinner" role="status" aria-label="Loading"><LoaderCircle /></div>;

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon">{icon ?? <Owl size={34} />}</span>
      <h2>{title}</h2>
      {children}
    </div>
  );
}

export function Problem({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <Empty title={message(error)}>
      {retry && <button className="button" onClick={retry}>Try again</button>}
    </Empty>
  );
}

const TINTS = ["#33507d", "#7a5a34", "#3f6b5c", "#7b4a55", "#57508a", "#4d6672"];

export function Avatar({ user, size = 40, ring }: { user: Pick<Person, "username" | "name" | "avatar">; size?: number; ring?: "new" | "seen" }) {
  const tint = TINTS[[...user.username].reduce((sum, c) => sum + c.charCodeAt(0), 0) % TINTS.length];
  return (
    <span className={`avatar ${ring ? `ring-${ring}` : ""}`} style={{ width: size, height: size, fontSize: size * 0.42, background: tint }} aria-hidden="true">
      {user.avatar ? <img src={user.avatar} alt="" width={size} height={size} loading="lazy" /> : (user.name || user.username)[0].toUpperCase()}
    </span>
  );
}

const UNITS: [number, string][] = [[604800, "w"], [86400, "d"], [3600, "h"], [60, "m"]];

export function ago(date: string): string {
  const seconds = (Date.now() - new Date(date).getTime()) / 1000;
  if (seconds > 86400 * 45) {
    const year = new Date(date).getFullYear() === new Date().getFullYear() ? undefined : "numeric";
    return new Date(date).toLocaleDateString(undefined, { day: "numeric", month: "short", year });
  }
  const unit = UNITS.find(([size]) => seconds >= size);
  return unit ? `${Math.floor(seconds / unit[0])}${unit[1]}` : "now";
}

export const Time = ({ date }: { date: string }) => (
  <time dateTime={date} title={new Date(date).toLocaleString()}>{ago(date)}</time>
);

export const count = (n: number) => Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(n);
export const plural = (n: number, one: string, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;

const RICH = /((?<![\w#&])#\w{1,60}|(?<![\w@.])@[A-Za-z0-9_][A-Za-z0-9_.]{1,28}[A-Za-z0-9_]|https?:\/\/[^\s<]+[^\s<.,:;"')\]])/g;

/** Text with working tags, mentions and links. */
export function Rich({ text }: { text: string }) {
  const parts = useMemo(() => text.split(RICH), [text]);
  return (
    <>
      {parts.map((part, i) => {
        if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>;
        if (part[0] === "#" && !/^#\d+$/.test(part)) return <Link key={i} to={`/tags/${part.slice(1).toLowerCase()}`}>{part}</Link>;
        if (part[0] === "@") return <Link key={i} to={`/u/${part.slice(1).toLowerCase()}`}>{part}</Link>;
        if (part[0] === "h") return <a key={i} href={part} target="_blank" rel="noreferrer nofollow">{part.replace(/^https?:\/\//, "")}</a>;
        return part;
      })}
    </>
  );
}

export function Modal({ title, onClose, children, className = "", bare }: {
  title: string; onClose: () => void; children: ReactNode; className?: string; bare?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={`modal ${className}`}
      aria-labelledby={bare ? undefined : heading}
      aria-label={bare ? title : undefined}
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return;
        e.preventDefault();
        onClose();
      }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
    >
      <div className="modal-body">
        {!bare && (
          <header className="modal-head">
            <h2 id={heading}>{title}</h2>
            <button className="icon-button" onClick={onClose} aria-label="Close"><X /></button>
          </header>
        )}
        {children}
      </div>
    </dialog>
  );
}

export interface MenuItem {
  label: string;
  run: () => void;
  danger?: boolean;
}

export function Menu({ items, label = "More options" }: { items: (MenuItem | false)[]; label?: string }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    const outside = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const keys = (e: React.KeyboardEvent) => {
    if (!open) return;
    const options = [...box.current!.querySelectorAll<HTMLElement>("[role=menuitem]")];
    const at = options.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      box.current?.querySelector("button")?.focus();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      options[(at + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length].focus();
    }
  };
  return (
    <div className="menu" ref={box} onKeyDown={keys}>
      <button className="icon-button" aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <EllipsisVertical />
      </button>
      {open && (
        <div className="menu-list" role="menu">
          {items.filter((i): i is MenuItem => !!i).map((item) => (
            <button key={item.label} role="menuitem" className={item.danger ? "danger" : ""} onClick={() => { setOpen(false); item.run(); }}>
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function Confirm({ title, body, action, onYes, onClose }: {
  title: string; body: string; action: string; onYes: () => Promise<unknown> | void; onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} onClose={onClose} className="modal-small">
      <p className="muted">{body}</p>
      <div className="row end">
        <button className="button" onClick={onClose}>Cancel</button>
        <button className="button button-danger" disabled={busy} onClick={async () => { setBusy(true); await onYes(); onClose(); }}>{action}</button>
      </div>
    </Modal>
  );
}

const FOLLOW_LABEL: Record<FollowState, string> = { none: "Follow", requested: "Requested", following: "Following", self: "" };

export function FollowButton({ user, onChange, back }: { user: Person; onChange?: (state: FollowState) => void; back?: boolean }) {
  const { attempt } = useApp();
  const follow = useFollow();
  const [state, setState] = useState(user.follow);
  const [busy, setBusy] = useState(false);
  useEffect(() => setState(user.follow), [user.follow]);
  if (state === "self") return null;
  return (
    <button
      className={`button button-small ${state === "none" ? "button-primary" : ""}`}
      disabled={busy}
      aria-label={`${state === "none" ? "Follow" : state === "requested" ? "Cancel request to" : "Unfollow"} ${user.username}`}
      onClick={async () => {
        setBusy(true);
        await attempt(async () => {
          const next = await follow(user.username, state);
          setState(next);
          onChange?.(next);
        });
        setBusy(false);
      }}
    >
      {state === "none" && back ? "Follow back" : FOLLOW_LABEL[state]}
    </button>
  );
}

export function PersonRow({ user, children, note, onClick }: { user: Person; children?: ReactNode; note?: ReactNode; onClick?: () => void }) {
  return (
    <div className="person">
      <Link to={`/u/${user.username}`} onClick={onClick} className="person-link">
        <Avatar user={user} size={44} />
        <span>
          <strong>{user.username}</strong>
          <small>{note ?? user.name}</small>
        </span>
      </Link>
      {children}
    </div>
  );
}

/** Loads the next page when it scrolls into view, with a button as a fallback. */
export function More({ query }: { query: { hasNextPage: boolean; isFetchingNextPage: boolean; fetchNextPage: () => unknown } }) {
  const ref = useRef<HTMLButtonElement>(null);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = query;
  useEffect(() => {
    if (!ref.current || !hasNextPage || isFetchingNextPage) return;
    // The early-loading margin only works against the area that scrolls, which isn't always the page.
    const root = ref.current.closest(".reel, .scroll, .thread-list");
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && fetchNextPage(), { root, rootMargin: "600px" });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);
  if (!hasNextPage) return null;
  return isFetchingNextPage ? <Spinner /> : <button ref={ref} className="button more" onClick={() => fetchNextPage()}>Show more</button>;
}
