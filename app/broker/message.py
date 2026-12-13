"""The message envelope that travels from a publisher, through the broker, to subscribers."""

import itertools
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

_sequence = itertools.count(1)


@dataclass(frozen=True)
class Message:
    topic: str
    payload: dict
    publisher: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    seq: int = field(default_factory=lambda: next(_sequence))
    published_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "seq": self.seq,
            "topic": self.topic,
            "publisher": self.publisher,
            "published_at": self.published_at,
            "payload": self.payload,
        }
