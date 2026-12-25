import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { Avatar, Brand, Modal, More, Owl, PersonRow, useApp } from "../components/ui";
import { api, type Me, message, type Person, session } from "../lib/api";
import { usePages } from "../lib/hooks";
import { ThemeButton } from "../components/theme";

export function SignIn() {
  const client = useQueryClient();
  const [joining, setJoining] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    setBusy(true);
    setError("");
    try {
      const { access_token } = joining
        ? await api<{ access_token: string }>("auth/register", "POST", form)
        : await api<{ access_token: string }>("auth/login", "POST", new URLSearchParams(form));
      client.clear();
      session.set(access_token);
    } catch (problem) {
      setError(message(problem));
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <main className="auth-panel">
        <header className="row"><Brand /><span className="push"><ThemeButton /></span></header>
        <div className="auth-copy">
          <h1>Stay curious.<br /><span>See more.</span></h1>
          <p>Photos, short videos and late-night conversations with people you like.</p>
        </div>
        <form key={String(joining)} className="form auth-form" onSubmit={submit}>
          <h2>{joining ? "Create your account" : "Welcome back"}</h2>
          {joining ? (
            <>
              <label>Email<input name="email" type="email" autoComplete="email" required /></label>
              <label>Name<input name="name" autoComplete="name" maxLength={60} /></label>
              <label>Username<input name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} required minLength={3} maxLength={30} pattern="[A-Za-z0-9_.]+" title="Letters, numbers, dots and underscores" /></label>
            </>
          ) : <label>Username or email<input name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} required /></label>}
          <label>Password<input name="password" type="password" autoComplete={joining ? "new-password" : "current-password"} required minLength={joining ? 8 : undefined} maxLength={72} />{joining && <small>At least 8 characters</small>}</label>
          <p className="form-error" role="alert">{error}</p>
          <button className="button button-primary" disabled={busy}>{joining ? "Create account" : "Sign in"}</button>
          <p className="muted center">{joining ? "Already have an account?" : "New around here?"} <button type="button" className="link strong" onClick={() => { setJoining(!joining); setError(""); }}>{joining ? "Sign in" : "Create an account"}</button></p>
        </form>
      </main>
      <aside className="auth-art" aria-hidden="true">
        <div className="auth-moon" />
        <i className="star" style={{ left: "18%", top: "22%" }} /><i className="star" style={{ left: "72%", top: "14%" }} /><i className="star" style={{ left: "84%", top: "46%" }} /><i className="star" style={{ left: "30%", top: "64%" }} /><i className="star" style={{ left: "62%", top: "76%" }} />
        <Owl size={230} />
        <p>Look closer.<br />Listen longer.</p>
      </aside>
    </div>
  );
}

function Blocked() {
  const { attempt } = useApp();
  const client = useQueryClient();
  const query = usePages<Person>(["blocked"], "me/blocked");
  if (query.isSuccess && !query.items.length) return <p className="muted">You haven't blocked anyone.</p>;
  return (
    <>
      {query.items.map((u) => (
        <PersonRow key={u.username} user={u}><button className="button button-small" onClick={() => void attempt(async () => {
          await api(`users/${u.username}/block`, "DELETE");
          void client.invalidateQueries({ queryKey: ["blocked"] });
          void client.invalidateQueries({ queryKey: ["profile"] });
        })}>Unblock</button></PersonRow>
      ))}
      <More query={query} />
    </>
  );
}

function DeleteAccount({ onClose }: { onClose: () => void }) {
  const { attempt } = useApp();
  const [password, setPassword] = useState("");
  return (
    <Modal title="Delete your account?" onClose={onClose} className="modal-small">
      <form className="form" onSubmit={async (e) => {
        e.preventDefault();
        if (await attempt(() => api("me/delete", "POST", { password }))) session.set(null);
      }}>
        <p className="muted">Your profile, posts, stories, comments and messages will be removed for good. This can't be undone.</p>
        <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        <button className="button button-danger">Delete my account</button>
      </form>
    </Modal>
  );
}

export function Settings() {
  const { me, attempt, toast } = useApp();
  const client = useQueryClient();
  const [form, setForm] = useState({ name: me.name, username: me.username, bio: me.bio, website: me.website });
  const [deleting, setDeleting] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const field = (key: keyof typeof form) => ({ value: form[key], onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }) });

  /** Saves, then refreshes every place that shows your name or picture. */
  const save = (work: () => Promise<Me>, done: string) => attempt(async () => {
    const next = await work();
    client.setQueryData(["me"], next);
    setForm({ name: next.name, username: next.username, bio: next.bio, website: next.website });
    void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    toast(done);
  });

  async function changePassword(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const element = e.currentTarget;
    const body = Object.fromEntries(new FormData(element));
    await attempt(async () => {
      const { access_token } = await api<{ access_token: string }>("auth/password", "POST", body);
      session.set(access_token);
      element.reset();
      toast("Password changed. Other devices are signed out.");
    });
  }

  return (
    <div className="narrow settings">
      <h1>Settings</h1>
      <section className="card form">
        <h2>Profile</h2>
        <div className="row">
          <Avatar user={me} size={72} />
          <input ref={picker} type="file" hidden accept="image/*" onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            const body = new FormData();
            body.append("file", file);
            void save(() => api<Me>("me/avatar", "POST", body), "Picture updated");
          }} />
          <button className="button button-small" onClick={() => picker.current?.click()}>Change picture</button>
          {me.avatar && <button className="link" onClick={() => void save(() => api<Me>("me/avatar", "DELETE"), "Picture removed")}>Remove</button>}
        </div>
        <form className="form" onSubmit={(e) => { e.preventDefault(); void save(() => api<Me>("me", "PATCH", form), "Profile saved"); }}>
          <label>Name<input maxLength={60} {...field("name")} /></label>
          <label>Username<input required minLength={3} maxLength={30} autoCapitalize="none" spellCheck={false} {...field("username")} /></label>
          <label>Bio<textarea rows={3} maxLength={200} {...field("bio")} /></label>
          <label>Website<input maxLength={190} inputMode="url" {...field("website")} /></label>
          <button className="button button-primary">Save profile</button>
        </form>
      </section>
      <section className="card form">
        <h2>Privacy</h2>
        <label className="switch"><input type="checkbox" checked={me.is_private} onChange={(e) => { const on = e.target.checked; void save(() => api<Me>("me", "PATCH", { is_private: on }), on ? "Your account is private" : "Your account is public"); }} />
          <span>Private account<small>Only people you accept can see your posts and stories. Going public accepts everyone who's waiting.</small></span></label>
        <h3>Blocked accounts</h3>
        <Blocked />
      </section>
      <form className="card form" onSubmit={changePassword}>
        <h2>Password</h2>
        <input hidden readOnly autoComplete="username" value={me.username} />
        <label>Current password<input name="current" type="password" autoComplete="current-password" required /></label>
        <label>New password<input name="new" type="password" autoComplete="new-password" required minLength={8} maxLength={72} /></label>
        <button className="button">Change password</button>
      </form>
      <section className="card form">
        <h2>Account</h2>
        <p className="muted">Signed in as {me.email}</p>
        <div className="row"><button className="button" onClick={() => session.set(null)}>Sign out</button><button className="button button-danger push" onClick={() => setDeleting(true)}>Delete account</button></div>
      </section>
      {deleting && <DeleteAccount onClose={() => setDeleting(false)} />}
    </div>
  );
}
