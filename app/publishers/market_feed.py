"""Publisher component: the market data feed.

The feed simulates an exchange. Every tick it moves a few prices with a small
random walk and publishes one message per changed stock to
``stocks.<sector>.<SYMBOL>``. It only talks to the broker; it does not know
which subscribers exist or how many there are.

Analysts (or an admin) can also publish a price by hand through
``publish_manual`` - a second, independent publisher on the same topics.
"""

import asyncio
import logging
import random
from datetime import datetime, timezone

from app.broker import Broker

from .catalog import STOCKS, Stock, get_stock

logger = logging.getLogger(__name__)

MAX_MANUAL_JUMP = 0.20  # a manual price may differ at most 20% from the last price


class PriceRejected(ValueError):
    """A manual price failed validation (circuit breaker)."""


class MarketFeed:
    def __init__(self, broker: Broker, interval: float = 1.5, seed=None):
        self.broker = broker
        self.interval = interval
        self.running = True
        self.ticks = 0
        self._rng = random.Random(seed)
        self._task = None
        self.prices = {s.symbol: s.base_price for s in STOCKS}
        self.open_prices = dict(self.prices)
        self.volumes = {s.symbol: 0 for s in STOCKS}

    # ---------------------------------------------------------------- quotes
    def _quote(self, stock: Stock, price: float, source: str) -> dict:
        open_price = self.open_prices[stock.symbol]
        previous = self.prices[stock.symbol]
        self.prices[stock.symbol] = price
        return {
            "symbol": stock.symbol,
            "name": stock.name,
            "sector": stock.sector,
            "price": round(price, 2),
            "previous": round(previous, 2),
            "change": round(price - open_price, 2),
            "change_pct": round((price - open_price) / open_price * 100, 2),
            "volume": self.volumes[stock.symbol],
            "source": source,
            "quoted_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        }

    def tick(self) -> int:
        """Move 2-5 random stocks and publish their new quotes. Returns messages sent."""
        self.ticks += 1
        chosen = self._rng.sample(STOCKS, k=self._rng.randint(2, 5))
        for stock in chosen:
            step = self._rng.gauss(0, 0.006)  # ~0.6% standard deviation per tick
            new_price = max(0.01, self.prices[stock.symbol] * (1 + step))
            self.volumes[stock.symbol] += self._rng.randint(100, 5000)
            self.broker.publish(stock.topic, self._quote(stock, new_price, "feed"), "market-feed")
        return len(chosen)

    def publish_manual(self, symbol: str, price: float, publisher: str = "analyst-desk") -> dict:
        """Publish a hand-entered price after validating it."""
        stock = get_stock(symbol)  # KeyError for unknown symbols
        if price is None or price <= 0:
            raise PriceRejected("Price must be greater than 0.")
        last = self.prices[stock.symbol]
        if abs(price - last) / last > MAX_MANUAL_JUMP:
            raise PriceRejected(
                f"Rejected by circuit breaker: {price:.2f} is more than "
                f"{int(MAX_MANUAL_JUMP * 100)}% away from the last price {last:.2f}."
            )
        quote = self._quote(stock, price, "manual")
        message = self.broker.publish(stock.topic, quote, publisher)
        return message.to_dict()

    # ----------------------------------------------------------- run / pause
    async def run(self) -> None:
        logger.info("Market feed started (interval %.1fs)", self.interval)
        while True:
            await asyncio.sleep(self.interval)
            if self.running:
                self.tick()

    def start(self) -> None:
        self._task = asyncio.create_task(self.run(), name="market-feed")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    def set_running(self, running: bool) -> None:
        self.running = running
        self.broker.publish(
            "market.status",
            {"status": "open" if running else "paused", "ticks": self.ticks},
            "market-feed",
        )
