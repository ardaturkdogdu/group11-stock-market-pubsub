"""Broker tests: topic matching, routing, isolation and back-pressure."""

import asyncio

import pytest

from app.broker import Broker, InvalidTopic, matches, validate_pattern, validate_topic


@pytest.mark.parametrize(
    "pattern, topic, expected",
    [
        ("stocks.tech.AAPL", "stocks.tech.AAPL", True),
        ("stocks.tech.*", "stocks.tech.AAPL", True),
        ("stocks.tech.*", "stocks.finance.JPM", False),
        ("stocks.*.AAPL", "stocks.tech.AAPL", True),
        ("stocks.#", "stocks.tech.AAPL", True),
        ("stocks.#", "stocks", True),
        ("#", "alerts.u123", True),
        ("stocks.tech", "stocks.tech.AAPL", False),
        ("stocks.tech.AAPL.x", "stocks.tech.AAPL", False),
    ],
)
def test_pattern_matching(pattern, topic, expected):
    assert matches(pattern, topic) is expected


@pytest.mark.parametrize("bad", ["", "stocks..AAPL", "stocks.#.AAPL", "stocks.te ch.*", "a.b.c.d.e.f.g"])
def test_invalid_patterns_are_rejected(bad):
    with pytest.raises(InvalidTopic):
        validate_pattern(bad)


def test_wildcards_not_allowed_in_published_topics():
    with pytest.raises(InvalidTopic):
        validate_topic("stocks.*.AAPL")


async def test_message_goes_only_to_matching_subscribers():
    broker = Broker()
    tech = broker.subscribe("tech", ["stocks.tech.*"])
    bist = broker.subscribe("bist", ["stocks.bist.*"])
    broker.publish("stocks.tech.AAPL", {"price": 1}, "test")
    assert tech.queue.qsize() == 1
    assert bist.queue.qsize() == 0
    assert (await tech.get()).payload == {"price": 1}


async def test_publish_without_subscribers_is_counted_as_unrouted():
    broker = Broker()
    broker.publish("stocks.tech.AAPL", {}, "test")
    assert broker.unrouted == 1 and broker.published == 1


async def test_subscriber_receives_once_even_if_two_patterns_match():
    broker = Broker()
    sub = broker.subscribe("x", ["stocks.#", "stocks.tech.*"])
    broker.publish("stocks.tech.AAPL", {}, "test")
    assert sub.queue.qsize() == 1


async def test_full_queue_drops_oldest_message():
    broker = Broker()
    sub = broker.subscribe("slow", ["stocks.#"], queue_size=2)
    for i in range(3):
        broker.publish("stocks.tech.AAPL", {"n": i}, "test")
    assert sub.dropped == 1
    assert [(await sub.get()).payload["n"] for _ in range(2)] == [1, 2]


async def test_failing_handler_does_not_stop_other_subscribers():
    broker = Broker()
    got = []

    async def bad(_):
        raise RuntimeError("boom")

    async def good(m):
        got.append(m.payload["n"])

    bad_sub = broker.subscribe("bad", ["t.#"], handler=bad)
    broker.subscribe("good", ["t.#"], handler=good)
    for i in range(3):
        broker.publish("t.x", {"n": i}, "test")
    await asyncio.sleep(0.05)
    assert got == [0, 1, 2]
    assert bad_sub.errors == 3
    await broker.close()


async def test_unsubscribe_stops_delivery():
    broker = Broker()
    sub = broker.subscribe("x", ["stocks.#"])
    broker.unsubscribe(sub.id)
    broker.publish("stocks.tech.AAPL", {}, "test")
    assert sub.queue.qsize() == 0
    assert broker.stats()["subscriptions"] == []
