"""Analytics component: computes indicators from prices and publishes trading signals."""

from .service import AnalyticsService, InvalidWindow

__all__ = ["AnalyticsService", "InvalidWindow"]
