"""Pure functions for the market indicators (no broker, easy to test)."""

import math
from statistics import pstdev


def sma(values, n: int):
    """Simple moving average of the last n values, or None if there are fewer than n."""
    if n <= 0 or len(values) < n:
        return None
    window = list(values)[-n:]
    return sum(window) / n


def volatility_pct(values, n: int):
    """Standard deviation of the last n tick-to-tick returns, in percent."""
    vals = list(values)[-(n + 1):]
    if len(vals) < 3:
        return None
    returns = [(b - a) / a for a, b in zip(vals, vals[1:]) if a > 0]
    if len(returns) < 2:
        return None
    return pstdev(returns) * 100


def trend(short_avg, long_avg):
    """'up' when the short average is above the long one, 'down' when below."""
    if short_avg is None or long_avg is None:
        return None
    if math.isclose(short_avg, long_avg, rel_tol=1e-9):
        return "flat"
    return "up" if short_avg > long_avg else "down"
