"""Market Analytics service: a subscriber that publishes trading signals.

It subscribes to every price (``stocks.#``) and keeps a short price window per
stock. From it, it computes a short and a long simple moving average (SMA)
and the volatility. When the short SMA crosses the long SMA it publishes a
signal to ``signals.<sector>.<SYMBOL>``:

* short crosses ABOVE long  -> "bullish" (prices are turning up)
* short crosses BELOW long  -> "bearish" (prices are turning down)

The market feed, the broker and the other subscribers did not change to add
this service: it plugs into the broker like any other subscriber, which is
the main promise of the Publish-Subscribe pattern.
"""

import logging
from collections import defaultdict, deque

from app.broker import Broker, Message

from .indicators import sma, trend, volatility_pct

logger = logging.getLogger(__name__)


class InvalidWindow(ValueError):
    pass


class AnalyticsService:
    def __init__(self, broker: Broker, short: int = 3, long: int = 8):
        if not (2 <= short < long <= 100):
            raise InvalidWindow("Windows must satisfy 2 <= short < long <= 100.")
        self.broker = broker
        self.short = short
        self.long = long
        self._prices = defaultdict(lambda: deque(maxlen=long + 1))
        self._sector = {}
        self._trend = {}  # symbol -> last "up" / "down"
        self.signals_sent = 0
        self.recent_signals = deque(maxlen=20)
        self.subscription = None

    def start(self) -> None:
        self.subscription = self.broker.subscribe(
            "analytics-service", ["stocks.#"], handler=self.handle, queue_size=500
        )

    # --------------------------------------------------------------- consume
    async def handle(self, message: Message) -> None:
        q = message.payload
        symbol = q["symbol"]
        self._sector[symbol] = q["sector"]
        self._prices[symbol].append(float(q["price"]))

        state = self.indicators(symbol)
        new_trend = state["trend"]
        if new_trend not in ("up", "down"):
            return
        old_trend = self._trend.get(symbol)
        self._trend[symbol] = new_trend
        if old_trend is not None and old_trend != new_trend:
            self._publish_signal(symbol, state, message.id)

    # --------------------------------------------------------------- publish
    def _publish_signal(self, symbol: str, state: dict, cause_id: str) -> None:
        kind = "bullish" if state["trend"] == "up" else "bearish"
        payload = {
            "symbol": symbol,
            "sector": self._sector[symbol],
            "signal": kind,
            "price": state["price"],
            "sma_short": state["sma_short"],
            "sma_long": state["sma_long"],
            "volatility_pct": state["volatility_pct"],
            "text": f"{symbol}: {kind} crossover – SMA{self.short} "
            f"{'above' if kind == 'bullish' else 'below'} SMA{self.long} at {state['price']:.2f}",
            "cause_message_id": cause_id,
        }
        msg = self.broker.publish(f"signals.{self._sector[symbol]}.{symbol}", payload, "analytics-service")
        self.signals_sent += 1
        self.recent_signals.appendleft(msg.to_dict())
        logger.info("Signal %s %s", symbol, kind)

    # ------------------------------------------------------------------ read
    def indicators(self, symbol: str) -> dict:
        prices = self._prices.get(symbol, [])
        s, l = sma(prices, self.short), sma(prices, self.long)
        return {
            "symbol": symbol,
            "sector": self._sector.get(symbol),
            "price": round(prices[-1], 2) if prices else None,
            "samples": len(prices),
            "sma_short": round(s, 2) if s is not None else None,
            "sma_long": round(l, 2) if l is not None else None,
            "volatility_pct": round(v, 3) if (v := volatility_pct(prices, self.long)) is not None else None,
            "trend": trend(s, l),
        }

    def snapshot(self) -> dict:
        return {
            "short_window": self.short,
            "long_window": self.long,
            "signals_sent": self.signals_sent,
            "stocks": [self.indicators(sym) for sym in sorted(self._prices)],
            "recent_signals": list(self.recent_signals),
        }
