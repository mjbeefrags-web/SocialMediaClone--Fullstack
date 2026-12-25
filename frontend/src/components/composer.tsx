import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, ImagePlus, X } from "lucide-react";
import { type DragEvent, type FormEvent, useEffect, useRef, useState } from "react";
import { api, type Post, upload } from "../lib/api";
import { ACCEPT, canUseLooks, editPhoto, isVideo, type Look, LOOKS, type Shape, SHAPES, videoCover } from "../lib/media";
import { Modal, useApp } from "./ui";

type Mode = "post" | "story" | "flicker";

interface Item {
  key: number;
  file: File;
  url: string;
  look: Look;
  alt: string;
}

const MODES: { id: Mode; label: string; hint: string; max: number }[] = [
  { id: "post", label: "Post", hint: "Up to 10 photos or videos, or just words", max: 10 },
  { id: "story", label: "Story", hint: "One photo or video, gone after 24 hours", max: 1 },
  { id: "flicker", label: "Flicker", hint: "One short video. Upright works best", max: 1 },
];

let nextKey = 1;

export function Composer({ initial, onClose }: { initial: Mode; onClose: () => void }) {
  const { attempt, toast } = useApp();
  const client = useQueryClient();
  const [mode, setMode] = useState<Mode>(initial);
  const [items, setItems] = useState<Item[]>([]);
  const [at, setAt] = useState(0);
  const [shape, setShape] = useState<Shape>("original");
  const [caption, setCaption] = useState("");
  const [place, setPlace] = useState("");
  const [options, setOptions] = useState({ comments_off: false, likes_hidden: false });
  const [progress, setProgress] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const rules = MODES.find((m) => m.id === mode)!;
  const current = items[Math.min(at, items.length - 1)];
  const busy = progress !== null;

  const latest = useRef(items);
  latest.current = items;
  useEffect(() => () => latest.current.forEach((i) => URL.revokeObjectURL(i.url)), []);

  function add(files: FileList | null) {
    const usable = [...(files ?? [])].filter((f) => (mode === "flicker" ? isVideo(f) : isVideo(f) || f.type.startsWith("image/")));
    if (!usable.length) {
      if (files?.length) toast(mode === "flicker" ? "A Flicker needs a video." : "Choose a photo or a video.");
      return;
    }
    const room = rules.max - (rules.max === 1 ? 0 : items.length);
    if (usable.length > room) toast(rules.max === 1 ? "Only the first file was added." : "A post can have up to 10 photos or videos.");
    const fresh = usable.slice(0, room).map((file): Item => ({ key: nextKey++, file, url: URL.createObjectURL(file), look: "none", alt: "" }));
    if (rules.max === 1) items.forEach((i) => URL.revokeObjectURL(i.url));
    const next = rules.max === 1 ? fresh : [...items, ...fresh];
    setItems(next);
    setAt(next.length - fresh.length);
  }

  function switchMode(next: Mode) {
    const max = MODES.find((m) => m.id === next)!.max;
    const kept = items.filter((i) => next !== "flicker" || isVideo(i.file)).slice(0, max);
    items.filter((i) => !kept.includes(i)).forEach((i) => URL.revokeObjectURL(i.url));
    setItems(kept);
    setAt(0);
    setMode(next);
  }

  const update = (change: Partial<Item>) => setItems(items.map((i) => (i === current ? { ...i, ...change } : i)));

  function shift(by: 1 | -1) {
    const from = items.indexOf(current);
    const next = [...items];
    [next[from], next[from + by]] = [next[from + by], next[from]];
    setItems(next);
    setAt(from + by);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProgress(0);
    const ok = await attempt(async () => {
      const ids: number[] = [];
      for (const [i, item] of items.entries()) {
        const step = (part: number) => setProgress((i + part) / items.length);
        const media = isVideo(item.file)
          ? await upload(item.file, await videoCover(item.file), step)
          : await upload(await editPhoto(item.file, shape, item.look), null, step);
        ids.push(media.id);
      }
      if (mode === "story") await api("stories", "POST", { media_id: ids[0], caption });
      else await api<Post>("posts", "POST", { kind: mode, content: caption, location: place, media_ids: ids, alts: items.map((i) => i.alt), ...options });
    });
    setProgress(null);
    if (!ok) return;
    for (const key of mode === "story" ? ["stories", "story-archive", "profile"] : ["posts", "profile", "trending"]) void client.invalidateQueries({ queryKey: [key] });
    toast(mode === "story" ? "Your story is up for 24 hours" : mode === "flicker" ? "Your Flicker is live" : "Posted");
    onClose();
  }

  const ratio = SHAPES.find((s) => s.id === shape)!.ratio;
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!busy) add(e.dataTransfer.files);
  };

  return (
    <Modal title="Share something" onClose={() => !busy && onClose()} className="modal-composer">
      <div className="tabs" role="tablist" aria-label="What to share">
        {MODES.map((m) => (
          <button key={m.id} role="tab" aria-selected={mode === m.id} disabled={busy} onClick={() => switchMode(m.id)}>{m.label}</button>
        ))}
      </div>
      <form className="composer" onSubmit={submit}>
        <div className="composer-media">
          <input ref={picker} type="file" hidden multiple={rules.max > 1} accept={mode === "flicker" ? "video/mp4,video/webm,video/quicktime" : ACCEPT}
            onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          {!current ? (
            <button
              type="button" className={`dropzone ${dragging ? "dragging" : ""}`} onClick={() => picker.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={drop}
            >
              <ImagePlus size={34} />
              <strong>{mode === "flicker" ? "Choose a video" : "Choose or drop files"}</strong>
              <small>{rules.hint}</small>
            </button>
          ) : (
            <>
              <div className="preview" onDragOver={(e) => e.preventDefault()} onDrop={drop}>
                {isVideo(current.file) ? <video key={current.key} src={current.url} controls playsInline muted /> : (
                  <img src={current.url} alt="Preview" style={{ filter: LOOKS.find((l) => l.id === current.look)!.css, ...(ratio ? { aspectRatio: ratio, objectFit: "cover" } : {}) }} />
                )}
              </div>
              <div className="thumbs">
                {items.map((item, i) => (
                  <button type="button" key={item.key} className={item === current ? "on" : ""} aria-label={`Item ${i + 1}`} onClick={() => setAt(i)}>
                    {isVideo(item.file) ? <video src={item.url} muted preload="metadata" /> : <img src={item.url} alt="" style={{ filter: LOOKS.find((l) => l.id === item.look)!.css }} />}
                  </button>
                ))}
                {items.length < rules.max && <button type="button" className="thumb-add" aria-label="Add more" onClick={() => picker.current?.click()}><ImagePlus size={20} /></button>}
              </div>
              <div className="row">
                {items.length > 1 && (
                  <>
                    <button type="button" className="icon-button" aria-label="Move earlier" disabled={items[0] === current} onClick={() => shift(-1)}><ArrowLeft /></button>
                    <button type="button" className="icon-button" aria-label="Move later" disabled={items[items.length - 1] === current} onClick={() => shift(1)}><ArrowRight /></button>
                  </>
                )}
                <button type="button" className="button button-small push" disabled={busy} onClick={() => {
                  URL.revokeObjectURL(current.url);
                  setItems(items.filter((i) => i !== current));
                  setAt(Math.max(0, at - 1));
                }}><X size={16} />Remove</button>
              </div>
            </>
          )}
        </div>
        <div className="composer-details form">
          {items.some((i) => !isVideo(i.file)) && (
            <fieldset>
              <legend>Shape</legend>
              <div className="chips">
                {SHAPES.map((s) => <button type="button" key={s.id} className="chip" aria-pressed={shape === s.id} onClick={() => setShape(s.id)}>{s.label}</button>)}
              </div>
            </fieldset>
          )}
          {current && !isVideo(current.file) && canUseLooks && (
            <fieldset>
              <legend>Look</legend>
              <div className="looks">
                {LOOKS.map((l) => (
                  <button type="button" key={l.id} aria-pressed={current.look === l.id} onClick={() => update({ look: l.id })}>
                    <img src={current.url} alt="" style={{ filter: l.css }} />{l.label}
                  </button>
                ))}
              </div>
            </fieldset>
          )}
          <label>{mode === "story" ? "Text on your story" : "Caption"}
            <textarea rows={mode === "story" ? 2 : 5} maxLength={mode === "story" ? 200 : 2200} value={caption} onChange={(e) => setCaption(e.target.value)}
              placeholder={mode === "story" ? "Optional" : "What's happening? Use #tags and @names"} />
          </label>
          {mode !== "story" && (
            <>
              <label>Location<input value={place} maxLength={80} onChange={(e) => setPlace(e.target.value)} placeholder="Optional" /></label>
              {current && <label>Describe this {isVideo(current.file) ? "video" : "photo"} for people who can't see it<input value={current.alt} maxLength={300} onChange={(e) => update({ alt: e.target.value })} placeholder="Optional" /></label>}
              <label className="switch"><input type="checkbox" checked={options.likes_hidden} onChange={(e) => setOptions({ ...options, likes_hidden: e.target.checked })} />Hide the like count</label>
              <label className="switch"><input type="checkbox" checked={options.comments_off} onChange={(e) => setOptions({ ...options, comments_off: e.target.checked })} />Turn comments off</label>
            </>
          )}
          {busy && <progress value={progress} aria-label="Uploading" />}
          <button className="button button-primary" disabled={busy || (!current && (mode !== "post" || !caption.trim()))}>
            {busy ? "Sharing…" : mode === "story" ? "Share story" : mode === "flicker" ? "Share Flicker" : "Share post"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
