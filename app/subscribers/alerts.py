"""Server-side subscriber that is also a publisher: price alerts.

A user registers a rule such as "AAPL above 200". The alert service subscribes
to ``stocks.#``; when a price crosses a rule's threshold it publishes a new
message to ``alerts.<client_id>``. The browser of that user is subscribed to
its own alert topic, so only that user receives it.

This shows how pub-sub components can be chained: the alert service consumes
one stream of events and produces another, without the feed knowing about it.
"""

import uuid
from dataclasses import asdict, dataclass, field

from app.broker import Broker, Message
from app.publishers.catalog import get_stock

MAX_RULES_PER_CLIENT = 10


class InvalidAlert(ValueError):
    pass


@dataclass
class AlertRule:
    client_id: str
    symbol: str
    direction: str  # "above" or "below"
    threshold: float
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    triggered: bool = False

    def crossed(self, previous: float, price: float) -> bool:
        if self.direction == "above":
            return previous < self.threshold <= price
        return previous > self.threshold >= price


class AlertService:
    def __init__(self, broker: Broker):
        self.broker = broker
        self.rules: dict[str, AlertRule] = {}
        self.sent = 0
        self.subscription = None

    def start(self) -> None:
        self.subscription = self.broker.subscribe(
            "alert-service", ["stocks.#"], handler=self.handle, queue_size=500
        )

    # ------------------------------------------------------------------ rules
    def add_rule(self, client_id: str, symbol: str, direction: str, threshold: float) -> AlertRule:
        stock = get_stock(symbol)  # KeyError if unknown
        if direction not in ("above", "below"):
            raise InvalidAlert("Direction must be 'above' or 'below'.")
        if threshold is None or threshold <= 0:
            raise InvalidAlert("Threshold must be greater than 0.")
        if len(self.rules_for(client_id)) >= MAX_RULES_PER_CLIENT:
            raise InvalidAlert(f"At most {MAX_RULES_PER_CLIENT} alerts per user.")
        rule = AlertRule(client_id, stock.symbol, direction, float(threshold))
        self.rules[rule.id] = rule
        return rule

    def remove_rule(self, rule_id: str) -> None:
        self.rules.pop(rule_id, None)

    def remove_client(self, client_id: str) -> None:
        for rid in [r.id for r in self.rules.values() if r.client_id == client_id]:
            self.rules.pop(rid)

    def rules_for(self, client_id: str) -> list:
        return [asdict(r) for r in self.rules.values() if r.client_id == client_id]

    # ---------------------------------------------------------------- consume
    async def handle(self, message: Message) -> None:
        q = message.payload
        for rule in list(self.rules.values()):
            if rule.symbol != q["symbol"] or rule.triggered:
                continue
            if rule.crossed(q["previous"], q["price"]):
                rule.triggered = True
                self.sent += 1
                self.broker.publish(
                    f"alerts.{rule.client_id}",
                    {
                        "rule_id": rule.id,
                        "symbol": rule.symbol,
                        "direction": rule.direction,
                        "threshold": rule.threshold,
                        "price": q["price"],
                        "text": f"{rule.symbol} is now {q['price']:.2f} "
                        f"({rule.direction} {rule.threshold:.2f})",
                        "cause_message_id": message.id,
                    },
                    "alert-service",
                )
