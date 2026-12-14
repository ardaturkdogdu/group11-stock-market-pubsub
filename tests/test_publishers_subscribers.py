"""Publisher and server-side subscriber tests."""

import asyncio

import pytest

from app.broker import Broker
from app.publishers import MarketFeed, PriceRejected
from app.subscribers import AlertService, HistorySubscriber, InvalidAlert


async def test_feed_publishes_to_sector_topics():
    broker = Broker()
    sub = broker.subscribe("all", ["stocks.#"])
    feed = MarketFeed(broker, seed=1)
    sent = feed.tick()
    assert 2 <= sent <= 5 and sub.queue.qsize() == sent
    message = await sub.get()
    sector, symbol = message.topic.split(".")[1:]
    assert message.payload["symbol"] == symbol and message.payload["sector"] == sector
    assert message.publisher == "market-feed"


async def test_manual_price_is_validated():
    feed = MarketFeed(Broker(), seed=1)
    with pytest.raises(PriceRejected):
        feed.publish_manual("AAPL", -5)
    with pytest.raises(PriceRejected):  # more than 20% jump
        feed.publish_manual("AAPL", feed.prices["AAPL"] * 1.5)
    with pytest.raises(KeyError):
        feed.publish_manual("NOPE", 10)
    msg = feed.publish_manual("AAPL", round(feed.prices["AAPL"] * 1.01, 2))
    assert msg["topic"] == "stocks.tech.AAPL" and msg["payload"]["source"] == "manual"


async def test_history_subscriber_keeps_prices():
    broker = Broker()
    history = HistorySubscriber(broker, length=3)
    history.start()
    feed = MarketFeed(broker, seed=2)
    for p in (200, 201, 202, 203):
        feed.publish_manual("AAPL", p)
    await asyncio.sleep(0.05)
    assert [pt["price"] for pt in history.history("AAPL")] == [201, 202, 203]
    await broker.close()


async def test_alert_service_publishes_to_private_topic():
    broker = Broker()
    alerts = AlertService(broker)
    alerts.start()
    inbox = broker.subscribe("browser-u1", ["alerts.u1"])
    other = broker.subscribe("browser-u2", ["alerts.u2"])
    feed = MarketFeed(broker, seed=3)
    last = feed.prices["AAPL"]
    alerts.add_rule("u1", "AAPL", "above", last * 1.05)

    feed.publish_manual("AAPL", last * 1.02)  # below threshold: no alert
    feed.publish_manual("AAPL", last * 1.06)  # crosses it
    await asyncio.sleep(0.05)

    assert inbox.queue.qsize() == 1 and other.queue.qsize() == 0
    alert = await inbox.get()
    assert alert.topic == "alerts.u1" and alert.publisher == "alert-service"
    assert alerts.rules_for("u1")[0]["triggered"] is True
    await broker.close()


def test_invalid_alert_rules():
    alerts = AlertService(Broker())
    with pytest.raises(InvalidAlert):
        alerts.add_rule("u1", "AAPL", "sideways", 10)
    with pytest.raises(InvalidAlert):
        alerts.add_rule("u1", "AAPL", "above", 0)
    with pytest.raises(KeyError):
        alerts.add_rule("u1", "NOPE", "above", 10)
