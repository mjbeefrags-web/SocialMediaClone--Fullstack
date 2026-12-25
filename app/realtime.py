"""Live updates. Events only say that something changed; the app then fetches it with the usual checks."""
import asyncio
from collections import defaultdict
from collections.abc import Iterable

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self.sockets: dict[int, set[WebSocket]] = defaultdict(set)
        self.loop: asyncio.AbstractEventLoop | None = None

    def join(self, user_id: int, socket: WebSocket) -> None:
        self.loop = asyncio.get_running_loop()
        self.sockets[user_id].add(socket)

    def leave(self, user_id: int, socket: WebSocket) -> None:
        self.sockets[user_id].discard(socket)
        if not self.sockets[user_id]:
            del self.sockets[user_id]

    def push(self, user_ids: Iterable[int], event: dict) -> None:
        """Send from a normal (threaded) request handler."""
        targets = [uid for uid in set(user_ids) if uid in self.sockets]
        if targets and self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self.send(targets, event), self.loop)

    async def send(self, user_ids: Iterable[int], event: dict) -> None:
        for user_id in user_ids:
            for socket in list(self.sockets.get(user_id, ())):
                try:
                    await socket.send_json(event)
                except Exception:  # the socket closed; its own handler tidies up
                    pass


hub = Hub()
