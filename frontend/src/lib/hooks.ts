import { type InfiniteData, type QueryClient, useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type Conversation, type Counts, type FollowState, type Page, type Post, session } from "./api";

export const useCounts = () => useQuery({ queryKey: ["counts"], queryFn: () => api<Counts>("counts"), refetchInterval: 60_000 });

export const useConversations = () => useQuery({ queryKey: ["conversations"], queryFn: () => api<Conversation[]>("conversations") });

/** A list that loads more as you scroll. Lists of posts use the key ["posts", ...]. */
export function usePages<T>(key: unknown[], path: string, enabled = true) {
  const query = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam }) => {
      const cursor = pageParam === null ? "" : `${path.includes("?") ? "&" : "?"}cursor=${pageParam}`;
      return api<Page<T>>(path + cursor);
    },
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next,
    enabled,
  });
  return { ...query, items: query.data?.pages.flatMap((p) => p.items) ?? [] };
}

type PostPages = InfiniteData<Page<Post>>;

/** Changes matching posts everywhere they're shown. Returning null removes the post. */
export function patchPosts(client: QueryClient, match: (post: Post) => boolean, change: (post: Post) => Post | null) {
  client.setQueriesData<PostPages>({ queryKey: ["posts"] }, (data) =>
    data?.pages
      ? {
          ...data,
          pages: data.pages.map((page) => ({
            ...page,
            items: page.items.map((p) => (match(p) ? change(p) : p)).filter((p): p is Post => p !== null),
          })),
        }
      : data,
  );
  client.setQueriesData<Post>({ queryKey: ["post"] }, (post) => (post && match(post) ? (change(post) ?? undefined) : post));
}

export function usePostActions(post: Post) {
  const client = useQueryClient();
  const change = (next: Partial<Post>) => patchPosts(client, (p) => p.id === post.id, (p) => ({ ...p, ...next }));

  async function toggle(field: "liked" | "saved", path: string) {
    const on = !post[field];
    const likes = field === "liked" && post.likes !== null ? { likes: post.likes + (on ? 1 : -1) } : {};
    change({ [field]: on, ...likes });
    try {
      await api(`posts/${post.id}/${path}`, on ? "POST" : "DELETE");
    } catch (error) {
      change({ [field]: !on, likes: post.likes });
      throw error;
    }
  }
  return {
    change,
    like: () => toggle("liked", "like"),
    save: () => toggle("saved", "save"),
    remove: () => patchPosts(client, (p) => p.id === post.id, () => null),
  };
}

/** Follow or unfollow, then bring everything that depends on it up to date. */
export function useFollow() {
  const client = useQueryClient();
  return async (username: string, current: FollowState): Promise<FollowState> => {
    const result = await api<{ follow: FollowState }>(`users/${username}/follow`, current === "none" ? "POST" : "DELETE");
    patchPosts(client, (p) => p.owner.username === username, (p) => ({ ...p, owner: { ...p.owner, follow: result.follow } }));
    for (const key of ["profile", "stories"]) void client.invalidateQueries({ queryKey: [key] });
    void client.invalidateQueries({ queryKey: ["posts", "feed"] });
    return result.follow;
  };
}

export type LiveEvent =
  | { type: "ready" }
  | { type: "activity" }
  | { type: "message"; conversation_id: number }
  | { type: "read"; conversation_id: number }
  | { type: "typing"; conversation_id: number; username: string };

const typingListeners = new Set<(event: Extract<LiveEvent, { type: "typing" }>) => void>();
let socket: WebSocket | null = null;

/** Keeps one live connection open while signed in, and reconnects when it drops. */
export function useLive() {
  const client = useQueryClient();
  useEffect(() => {
    let stopped = false;
    let tries = 0;
    let timer = 0;
    const refresh = (...keys: unknown[][]) => keys.forEach((queryKey) => void client.invalidateQueries({ queryKey }));

    function connect() {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      const current = (socket = new WebSocket(`${scheme}://${location.host}/api/ws`));
      current.onopen = () => current.send(JSON.stringify({ token: session.token }));
      current.onmessage = ({ data }) => {
        const event = JSON.parse(data) as LiveEvent;
        if (event.type === "ready") {
          if (tries > 0) refresh(["counts"], ["conversations"], ["messages"], ["notifications"]);
          tries = 0;
        } else if (event.type === "activity") refresh(["counts"], ["notifications"], ["requests"]);
        else if (event.type === "typing") typingListeners.forEach((listen) => listen(event));
        else {
          refresh(["conversations"], ["counts"], ["conversation", event.conversation_id]);
          if (event.type === "message") refresh(["messages", event.conversation_id]);
        }
      };
      current.onclose = () => {
        if (stopped) return;
        tries += 1;
        timer = window.setTimeout(connect, Math.min(30_000, 1000 * 2 ** Math.min(tries, 5)));
      };
    }
    // Waiting a tick avoids opening a second connection when React remounts in development.
    timer = window.setTimeout(connect);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      socket?.close();
      socket = null;
    };
  }, [client]);
}

/** Who is typing in a chat right now, plus a function that tells others you are. */
export function useTyping(conversationId: number) {
  const [names, setNames] = useState<string[]>([]);
  const lastSent = useRef(0);
  useEffect(() => {
    setNames([]);
    const timers = new Map<string, number>();
    const listen = (event: { conversation_id: number; username: string }) => {
      if (event.conversation_id !== conversationId) return;
      window.clearTimeout(timers.get(event.username));
      timers.set(event.username, window.setTimeout(() => setNames((now) => now.filter((n) => n !== event.username)), 3500));
      setNames((now) => (now.includes(event.username) ? now : [...now, event.username]));
    };
    typingListeners.add(listen);
    return () => {
      typingListeners.delete(listen);
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, [conversationId]);
  const tell = () => {
    if (socket?.readyState !== WebSocket.OPEN || Date.now() - lastSent.current < 2000) return;
    lastSent.current = Date.now();
    socket.send(JSON.stringify({ type: "typing", conversation_id: conversationId }));
  };
  return { names, tell };
}

/** True while the element is on screen by at least `amount`. */
export function useInView<T extends Element>(amount = 0.6) {
  const ref = useRef<T>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new IntersectionObserver(([entry]) => setInView(entry.isIntersecting), { threshold: amount });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [amount]);
  return [ref, inView] as const;
}

export function useDebounced<T>(value: T, wait = 250): T {
  const [slow, setSlow] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(value), wait);
    return () => window.clearTimeout(timer);
  }, [value, wait]);
  return slow;
}

export const calmMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
