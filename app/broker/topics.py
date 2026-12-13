"""Topic names and topic patterns used by the broker.

Topics are dot-separated words, for example ``stocks.tech.AAPL``.
Subscribers use patterns, which may contain two wildcards:

* ``*`` matches exactly one level   (``stocks.tech.*``  -> every tech stock)
* ``#`` matches zero or more levels (``stocks.#``       -> every stock update)

``#`` is only allowed as the last level, like in AMQP / MQTT.
"""

import re

_LEVEL = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MAX_LEVELS = 6


class InvalidTopic(ValueError):
    """Raised when a topic name or a topic pattern is malformed."""


def validate_topic(topic: str) -> str:
    """Check a concrete topic (no wildcards) and return it unchanged."""
    if not isinstance(topic, str) or not topic:
        raise InvalidTopic("Topic must be a non-empty string.")
    levels = topic.split(".")
    if len(levels) > MAX_LEVELS:
        raise InvalidTopic(f"Topic '{topic}' has more than {MAX_LEVELS} levels.")
    for level in levels:
        if not _LEVEL.match(level):
            raise InvalidTopic(
                f"Invalid level '{level}' in topic '{topic}'. "
                "Use letters, digits, '_' or '-', and no empty levels."
            )
    return topic


def validate_pattern(pattern: str) -> str:
    """Check a subscription pattern (wildcards allowed) and return it unchanged."""
    if not isinstance(pattern, str) or not pattern:
        raise InvalidTopic("Pattern must be a non-empty string.")
    levels = pattern.split(".")
    if len(levels) > MAX_LEVELS:
        raise InvalidTopic(f"Pattern '{pattern}' has more than {MAX_LEVELS} levels.")
    for i, level in enumerate(levels):
        if level == "#":
            if i != len(levels) - 1:
                raise InvalidTopic("'#' is only allowed as the last level of a pattern.")
            continue
        if level == "*":
            continue
        if not _LEVEL.match(level):
            raise InvalidTopic(
                f"Invalid level '{level}' in pattern '{pattern}'. "
                "Use letters, digits, '_', '-', '*' or a final '#'."
            )
    return pattern


def matches(pattern: str, topic: str) -> bool:
    """Return True when ``topic`` is covered by ``pattern``."""
    p_levels = pattern.split(".")
    t_levels = topic.split(".")
    for i, p in enumerate(p_levels):
        if p == "#":
            return True  # '#' matches the rest, including nothing
        if i >= len(t_levels):
            return False
        if p != "*" and p != t_levels[i]:
            return False
    return len(p_levels) == len(t_levels)
