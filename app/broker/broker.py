"""The message broker at the centre of the Publish-Subscribe architecture.

Publishers call ``publish(topic, payload)``. They never see who is listening.
Subscribers register topic patterns and receive matching messages through
their own bounded queue. The broker is the only component that knows both
sides, so publishers and subscribers stay fully decoupled.

Delivery rules
--------------
* Each subscription has its own ``asyncio.Queue`` (bounded). Publishing never
  waits for a slow subscriber: if a queue is full, the *oldest* message is
  dropped. For stock prices only the newest value matters.
* A subscription with a ``handler`` gets its own consumer task. If the handler
  raises, the error is counted and logged and the next message is processed;
  one failing subscriber can never stop the others.
"""

import asyncio
import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from .message import Message
from .topics import matches, validate_pattern, validate_topic

logger = logging.getLogger(__name__)

Handler = Callable[[Message], Awaitable[None]]


@dataclass
class Subscription:
    """One subscriber's registration with the broker."""

    name: str
    kind: str  # "client" (browser) or "service" (server-side subscriber)
    queue_size: int = 100
    handler: Optional[Handler] = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    patterns: set = field(default_factory=set)
    delivered: int = 0
    dropped: int = 0
    errors: int = 0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def __post_init__(self):
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=self.queue_size)
        self.task: Optional[asyncio.Task] = None

    def wants(self, topic: str) -> bool:
        return any(matches(p, topic) for p in self.patterns)

    def offer(self, message: Message) -> None:
        """Put a message in the queue without blocking; drop the oldest if full."""
        if self.queue.full():
            try:
                self.queue.get_nowait()
                self.dropped += 1
            except asyncio.QueueEmpty:  # pragma: no cover - race-free in one loop
                pass
        self.queue.put_nowait(message)
        self.delivered += 1

    async def get(self) -> Message:
        return await self.queue.get()

    def info(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "patterns": sorted(self.patterns),
            "delivered": self.delivered,
            "dropped": self.dropped,
            "errors": self.errors,
            "queued": self.queue.qsize(),
            "created_at": self.created_at,
        }


class Broker:
    """Topic-based, in-process message broker."""

    def __init__(self):
        self._subscriptions: dict[str, Subscription] = {}
        self.published = 0
        self.unrouted = 0  # messages that matched no subscriber
        self.topic_counts: Counter = Counter()
        self.recent: list[dict] = []  # last messages, for the monitor view
        self._recent_limit = 25

    # ------------------------------------------------------------- subscribing
    def subscribe(
        self,
        name: str,
        patterns=(),
        *,
        kind: str = "service",
        handler: Optional[Handler] = None,
        queue_size: int = 100,
    ) -> Subscription:
        """Register a subscriber. With a handler, the broker starts a consumer task for it."""
        sub = Subscription(name=name, kind=kind, queue_size=queue_size, handler=handler)
        for p in patterns:
            sub.patterns.add(validate_pattern(p))
        self._subscriptions[sub.id] = sub
        if handler is not None:
            sub.task = asyncio.create_task(self._consume(sub), name=f"sub-{name}")
        logger.info("Subscribed %s (%s) to %s", name, sub.id, sorted(sub.patterns))
        return sub

    def add_pattern(self, sub_id: str, pattern: str) -> None:
        self._get(sub_id).patterns.add(validate_pattern(pattern))

    def remove_pattern(self, sub_id: str, pattern: str) -> None:
        self._get(sub_id).patterns.discard(pattern)

    def unsubscribe(self, sub_id: str) -> None:
        sub = self._subscriptions.pop(sub_id, None)
        if sub and sub.task:
            sub.task.cancel()
        if sub:
            logger.info("Unsubscribed %s (%s)", sub.name, sub.id)

    def _get(self, sub_id: str) -> Subscription:
        try:
            return self._subscriptions[sub_id]
        except KeyError:
            raise KeyError(f"Unknown subscription '{sub_id}'") from None

    # -------------------------------------------------------------- publishing
    def publish(self, topic: str, payload: dict, publisher: str) -> Message:
        """Route one message to every subscription whose patterns match the topic."""
        validate_topic(topic)
        message = Message(topic=topic, payload=payload, publisher=publisher)
        self.published += 1
        self.topic_counts[topic] += 1

        receivers = [s for s in self._subscriptions.values() if s.wants(topic)]
        for sub in receivers:
            sub.offer(message)
        if not receivers:
            self.unrouted += 1

        self.recent.append({**message.to_dict(), "receivers": len(receivers)})
        del self.recent[: -self._recent_limit]
        return message

    # --------------------------------------------------------------- consuming
    async def _consume(self, sub: Subscription) -> None:
        while True:
            message = await sub.get()
            try:
                await sub.handler(message)
            except asyncio.CancelledError:
                raise
            except Exception:  # isolate the failure to this subscriber
                sub.errors += 1
                logger.exception("Subscriber %s failed on message %s", sub.name, message.id)

    async def close(self) -> None:
        for sub_id in list(self._subscriptions):
            self.unsubscribe(sub_id)

    # -------------------------------------------------------------- monitoring
    def stats(self) -> dict:
        subs = [s.info() for s in self._subscriptions.values()]
        return {
            "published": self.published,
            "delivered": sum(s["delivered"] for s in subs),
            "dropped": sum(s["dropped"] for s in subs),
            "unrouted": self.unrouted,
            "subscriptions": subs,
            "topics": [
                {"topic": t, "messages": n} for t, n in sorted(self.topic_counts.items())
            ],
            "recent": list(reversed(self.recent)),
        }
