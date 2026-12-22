"""Analytics component tests: indicators, crossover signals and its endpoints."""

import asyncio

import pytest

from app.analytics import AnalyticsService, InvalidWindow
from app.analytics.indicators import sma, trend, volatility_pct
from app.broker import Broker


def quote(symbol, price, sector="tech"):
    return {"symbol": symbol, "sector": sector, "price": price, "previous": price}


def test_indicator_functions():
    assert sma([1, 2, 3, 4], 2) == 3.5
    assert sma([1, 2], 3) is None
    assert volatility_pct([100, 100, 100, 100], 3) == 0
    assert volatility_pct([100], 3) is None
    assert trend(11, 10) == "up" and trend(9, 10) == "down" and trend(None, 10) is None


def test_invalid_windows_are_rejected():
    with pytest.raises(InvalidWindow):
        AnalyticsService(Broker(), short=5, long=5)
    with pytest.raises(InvalidWindow):
        AnalyticsService(Broker(), short=1, long=8)


async def _feed(broker, prices, symbol="AAPL"):
    for p in prices:
        broker.publish(f"stocks.tech.{symbol}", quote(symbol, p), "test")
    await asyncio.sleep(0.05)


async def test_no_signal_before_enough_prices():
    broker = Broker()
    analytics = AnalyticsService(broker, short=2, long=4)
    analytics.start()
    inbox = broker.subscribe("watcher", ["signals.#"])
    await _feed(broker, [100, 101, 102])  # fewer than `long` prices
    assert inbox.queue.qsize() == 0
    assert analytics.indicators("AAPL")["sma_long"] is None
    await broker.close()


async def test_bullish_then_bearish_crossover_is_published():
    broker = Broker()
    analytics = AnalyticsService(broker, short=2, long=4)
    analytics.start()
    inbox = broker.subscribe("watcher", ["signals.tech.*"])

    await _feed(broker, [110, 108, 106, 104, 102])  # falling: short below long
    assert inbox.queue.qsize() == 0  # first trend is only recorded
    await _feed(broker, [108, 115])  # turns up: bullish crossover
    await _feed(broker, [100, 95])  # turns down: bearish crossover

    first, second = await inbox.get(), await inbox.get()
    assert first.topic == "signals.tech.AAPL" and first.payload["signal"] == "bullish"
    assert second.payload["signal"] == "bearish"
    assert first.publisher == "analytics-service"
    assert analytics.signals_sent == 2
    await broker.close()


async def test_signals_go_only_to_matching_subscribers():
    broker = Broker()
    analytics = AnalyticsService(broker, short=2, long=4)
    analytics.start()
    tech = broker.subscribe("tech", ["signals.tech.*"])
    bist = broker.subscribe("bist", ["signals.bist.*"])
    await _feed(broker, [110, 108, 106, 104, 102, 108, 115])
    assert tech.queue.qsize() == 1 and bist.queue.qsize() == 0
    await broker.close()


def test_analytics_endpoints(client):
    r = client.get("/api/analytics")
    assert r.status_code == 200 and r.json()["short_window"] < r.json()["long_window"]
    assert client.get("/api/analytics/NOPE").status_code == 404
    assert client.get("/api/analytics/AAPL").json()["symbol"] == "AAPL"


def test_browser_can_subscribe_to_signals(client):
    with client.websocket_connect("/ws?client_id=signals1") as ws:
        ws.receive_json()
        ws.send_json({"action": "subscribe", "pattern": "signals.#"})
        assert ws.receive_json()["type"] == "subscribed"
