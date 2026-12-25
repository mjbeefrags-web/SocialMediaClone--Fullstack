export type FollowState = "none" | "requested" | "following" | "self";

export interface Person {
  username: string;
  name: string;
  avatar: string | null;
  follow: FollowState;
}

export interface Me extends Person {
  email: string;
  bio: string;
  website: string;
  is_private: boolean;
}

export interface Profile extends Person {
  bio: string;
  website: string;
  is_private: boolean;
  posts: number;
  followers: number;
  following: number;
  follows_you: boolean;
  blocked: boolean;
  can_view: boolean;
  has_story: boolean;
  shared: string[];
}

export interface Media {
  id: number;
  kind: "image" | "video";
  url: string;
  thumb: string | null;
  width: number | null;
  height: number | null;
  alt: string;
}

export interface Post {
  id: number;
  kind: "post" | "flicker";
  title: string | null;
  content: string;
  location: string;
  published: boolean;
  comments_off: boolean;
  likes_hidden: boolean;
  created_at: string;
  edited: boolean;
  owner: Person;
  media: Media[];
  likes: number | null;
  comments: number;
  liked: boolean;
  saved: boolean;
  mine: boolean;
}

export interface Comment {
  id: number;
  content: string;
  created_at: string;
  user: Person;
  likes: number;
  liked: boolean;
  can_delete: boolean;
  replies: Comment[];
}

export interface Story {
  id: number;
  media: Media;
  caption: string;
  created_at: string;
  seen: boolean;
  liked: boolean;
  views: number | null;
}

export interface StoryGroup {
  user: Person;
  seen: boolean;
  stories: Story[];
}

export interface Highlight {
  id: number;
  title: string;
  cover: string | null;
  story_ids: number[];
}

export interface Conversation {
  id: number;
  group: boolean;
  title: string;
  members: { user: Person; last_read_id: number }[];
  preview: string;
  last_at: string;
  unread: number;
  can_send: boolean;
}

export interface Message {
  id: number;
  sender: Person;
  mine: boolean;
  content: string;
  media: Media | null;
  attachment: string;
  post: Post | null;
  story: Story | null;
  reply_to: { id: number; username: string; text: string } | null;
  reactions: { emoji: string; username: string }[];
  unsent: boolean;
  created_at: string;
}

export interface Notice {
  id: number;
  kind: string;
  actor: Person;
  post_id: number | null;
  thumb: string | null;
  text: string;
  read: boolean;
  created_at: string;
}

export interface Counts {
  activity: number;
  messages: number;
  requests: number;
}

export interface Page<T> {
  items: T[];
  next: number | null;
  total?: number;
}

const TOKEN = "nocturne-token";

export const session = {
  get token() {
    return localStorage.getItem(TOKEN);
  },
  set(token: string | null) {
    if (token) localStorage.setItem(TOKEN, token);
    else localStorage.removeItem(TOKEN);
    window.dispatchEvent(new Event("nocturne-session"));
  },
};

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

function explain(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg).replace(/^Value error, /, "");
  return status >= 500 ? "Something went wrong on our side. Try again." : "That didn't work. Try again.";
}

function fail(body: unknown, status: number): ApiError {
  if (status === 401 && session.token) session.set(null);
  return new ApiError(explain(body, status), status);
}

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  const raw = body instanceof FormData || body instanceof URLSearchParams;
  if (body !== undefined && !raw) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : raw ? (body as BodyInit) : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Can't reach Nocturne. Check your connection and try again.", 0);
  }
  const result = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw fail(result, response.status);
  return result as T;
}

/** Uploads one file and reports progress from 0 to 1. */
export function upload(file: Blob, poster?: Blob | null, onProgress?: (part: number) => void): Promise<Media> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file, file instanceof File ? file.name : "photo.jpg");
    if (poster) form.append("poster", poster, "poster.jpg");
    const request = new XMLHttpRequest();
    request.open("POST", "/api/media");
    request.setRequestHeader("Authorization", `Bearer ${session.token}`);
    request.responseType = "json";
    request.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    request.onload = () => (request.status < 300 ? resolve(request.response) : reject(fail(request.response, request.status)));
    request.onerror = () => reject(new ApiError("The upload was interrupted. Try again.", 0));
    request.send(form);
  });
}

export const message = (error: unknown) => (error instanceof Error ? error.message : "That didn't work. Try again.");
