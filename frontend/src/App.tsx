import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Clapperboard, Compass, House, Library as LibraryIcon, MessageCircleMore, Search, Settings as Cog, SquarePlus, X } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { Composer } from "./components/composer";
import { Guard } from "./components/guard";
import { ReportDialog, ShareDialog, useSearch } from "./components/people";
import { StoryViewer } from "./components/stories";
import { ThemeButton } from "./components/theme";
import { AppContext, type AppActions, Avatar, Brand, Empty, plural, Problem, Spinner, useApp, useToast } from "./components/ui";
import { api, type Me, type Post, session, type StoryGroup } from "./lib/api";
import { useCounts, useLive } from "./lib/hooks";
import { Settings, SignIn } from "./pages/account";
import { Activity, Explore, Flickers, Home, Library, PostPage, Tag } from "./pages/browse";
import Messages from "./pages/Messages";
import Profile from "./pages/Profile";

function SearchBox() {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const { data } = useSearch(text);
  const close = () => { setOpen(false); setText(""); input.current?.blur(); };
  useEffect(() => {
    const outside = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const shortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") { e.preventDefault(); input.current?.focus(); }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", shortcut);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", shortcut); };
  }, []);
  const first = data?.people[0] ? `/u/${data.people[0].username}` : data?.tags[0] ? `/tags/${data.tags[0].name}` : null;
  return (
    <div className="searchbox" ref={box} onKeyDown={(e) => e.key === "Escape" && close()}>
      <form className="search" role="search" onSubmit={(e) => { e.preventDefault(); if (first) { navigate(first); close(); } }}>
        <Search size={18} aria-hidden="true" />
        <input ref={input} value={text} onFocus={() => setOpen(true)} onChange={(e) => { setText(e.target.value); setOpen(true); }} placeholder="Search people and tags" aria-label="Search people and tags" autoComplete="off" />
        {text && <button type="button" className="icon-button" aria-label="Clear search" onClick={() => { setText(""); input.current?.focus(); }}><X size={16} /></button>}
      </form>
      {open && text.trim() && data && (
        <div className="search-results card">
          {!first && <p className="muted pad">Nothing matches "{text.trim()}".</p>}
          {data.people.map((u) => <Link key={u.username} to={`/u/${u.username}`} className="person-link" onClick={close}><Avatar user={u} size={38} /><span><strong>{u.username}</strong><small>{u.name}</small></span></Link>)}
          {data.tags.map((t) => <Link key={t.name} to={`/tags/${t.name}`} className="person-link" onClick={close}><span className="tag-mark">#</span><span><strong>{t.name}</strong><small>{plural(t.posts, "post")}</small></span></Link>)}
        </div>
      )}
    </div>
  );
}

function Shell({ children }: { children: ReactNode }) {
  const { me, compose } = useApp();
  const { data } = useCounts();
  const { pathname } = useLocation();
  useLive();
  // Newer browsers return a promise from scrollTo, which React would take for a cleanup function.
  useEffect(() => void window.scrollTo(0, 0), [pathname]);
  const alerts = (data?.activity ?? 0) + (data?.requests ?? 0);
  useEffect(() => {
    const total = alerts + (data?.messages ?? 0);
    document.title = total ? `(${total}) Nocturne` : "Nocturne";
  }, [alerts, data?.messages]);
  const link = (to: string, label: string, icon: ReactNode, badge = 0, extra = "") => (
    <NavLink to={to} end={to === "/"} className={`nav-item ${extra}`}>
      {icon}<span className="nav-label">{label}</span>{badge > 0 && <b className="badge" aria-label={`${badge} new`}>{badge > 99 ? "99+" : badge}</b>}
    </NavLink>
  );
  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <Brand />
        {link("/", "Home", <House />)}
        {link("/explore", "Explore", <Compass />)}
        {link("/flickers", "Flickers", <Clapperboard />)}
        <button className="nav-item nav-share" onClick={() => compose()}><SquarePlus /><span className="nav-label">Share</span></button>
        {link("/messages", "Messages", <MessageCircleMore />, data?.messages)}
        {link("/activity", "Activity", <Bell />, alerts, "wide-only")}
        {link("/library", "Library", <LibraryIcon />, 0, "wide-only")}
        {link("/settings", "Settings", <Cog />, 0, "wide-only")}
        <NavLink to={`/u/${me.username}`} className="nav-item nav-me"><Avatar user={me} size={32} /><span className="nav-label">{me.username}</span></NavLink>
      </nav>
      <div className="page">
        <header className="topbar">
          <span className="topbar-brand"><Brand /></span>
          <SearchBox />
          <span className="push row">
            <Link to="/activity" className="icon-button small-only" aria-label={`Activity${alerts ? `, ${alerts} new` : ""}`}><Bell />{alerts > 0 && <b className="dot" />}</Link>
            <Link to="/library" className="icon-button small-only" aria-label="Library"><LibraryIcon /></Link>
            <ThemeButton />
          </span>
        </header>
        <main><Guard address={pathname}>{children}</Guard></main>
      </div>
    </div>
  );
}

function SignedIn({ me }: { me: Me }) {
  const { toast, attempt, view } = useToast();
  const [mode, setMode] = useState<"post" | "story" | "flicker" | null>(null);
  const [stories, setStories] = useState<{ groups: StoryGroup[]; start: number } | null>(null);
  const [sharing, setSharing] = useState<Post | null>(null);
  const [reporting, setReporting] = useState<object | null>(null);
  const closeStories = useCallback(() => setStories(null), []);
  const actions = useMemo<AppActions>(() => ({
    me, toast, attempt,
    compose: (next = "post") => setMode(next),
    openStories: (groups, start = 0) => groups.length > 0 && setStories({ groups, start }),
    share: setSharing,
    report: setReporting,
  }), [me, toast, attempt]);
  return (
    <AppContext value={actions}>
      <Shell>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/explore" element={<Explore />} />
          <Route path="/tags/:name" element={<Tag />} />
          <Route path="/flickers" element={<Flickers />} />
          <Route path="/messages/:id?" element={<Messages />} />
          <Route path="/activity" element={<Activity />} />
          <Route path="/library" element={<Library />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/u/:username" element={<Profile />} />
          <Route path="/p/:id" element={<PostPage />} />
          <Route path="*" element={<Empty title="There's nothing at this address"><Link className="button" to="/">Go home</Link></Empty>} />
        </Routes>
      </Shell>
      {mode && <Composer initial={mode} onClose={() => setMode(null)} />}
      {stories && <StoryViewer groups={stories.groups} start={stories.start} onClose={closeStories} />}
      {sharing && <ShareDialog post={sharing} onClose={() => setSharing(null)} />}
      {reporting && <ReportDialog target={reporting} onClose={() => setReporting(null)} />}
      {view}
    </AppContext>
  );
}

export default function App() {
  const client = useQueryClient();
  const [token, setToken] = useState(session.token);
  useEffect(() => {
    const changed = () => {
      setToken(session.token);
      if (!session.token) client.clear();
    };
    window.addEventListener("nocturne-session", changed);
    window.addEventListener("storage", changed);
    return () => { window.removeEventListener("nocturne-session", changed); window.removeEventListener("storage", changed); };
  }, [client]);
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("me"), enabled: !!token, staleTime: Infinity });
  if (!token) return <SignIn />;
  if (me.data) return <SignedIn me={me.data} />;
  return me.isError ? <Problem error={me.error} retry={() => me.refetch()} /> : <Spinner />;
}
