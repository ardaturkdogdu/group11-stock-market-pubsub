"""Server-side subscriber: keeps the recent price history of every stock.

It subscribes to ``stocks.#`` like any other subscriber. The REST API reads
from it to draw charts and to give a newly connected browser the latest
prices straight away (a "last value cache").
"""

from collections import defaultdict, deque

from app.broker import Broker, Message

HISTORY_LENGTH = 60


class HistorySubscriber:
    def __init__(self, broker: Broker, length: int = HISTORY_LENGTH):
        self.broker = broker
        self._history = defaultdict(lambda: deque(maxlen=length))
        self.subscription = None

    def start(self) -> None:
        self.subscription = self.broker.subscribe(
            "history-store", ["stocks.#"], handler=self.handle, queue_size=500
        )

    async def handle(self, message: Message) -> None:
        q = message.payload
        self._history[q["symbol"]].append(
            {"price": q["price"], "at": q["quoted_at"], "source": q.get("source", "feed")}
        )

    def history(self, symbol: str) -> list:
        return list(self._history.get(symbol.upper(), []))

    def latest(self) -> dict:
        return {sym: points[-1] for sym, points in self._history.items() if points}
