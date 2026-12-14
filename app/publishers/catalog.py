"""The stocks the system publishes prices for, grouped by sector.

The sector becomes the middle level of the topic: ``stocks.<sector>.<SYMBOL>``.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Stock:
    symbol: str
    name: str
    sector: str
    base_price: float

    @property
    def topic(self) -> str:
        return f"stocks.{self.sector}.{self.symbol}"


STOCKS = [
    Stock("AAPL", "Apple Inc.", "tech", 198.40),
    Stock("MSFT", "Microsoft Corp.", "tech", 431.20),
    Stock("NVDA", "NVIDIA Corp.", "tech", 128.75),
    Stock("GOOGL", "Alphabet Inc.", "tech", 176.10),
    Stock("JPM", "JPMorgan Chase", "finance", 212.30),
    Stock("GS", "Goldman Sachs", "finance", 508.90),
    Stock("XOM", "Exxon Mobil", "energy", 114.60),
    Stock("CVX", "Chevron Corp.", "energy", 152.80),
    Stock("THYAO", "Türk Hava Yolları", "bist", 289.50),
    Stock("ASELS", "Aselsan", "bist", 71.35),
    Stock("GARAN", "Garanti BBVA", "bist", 118.20),
]

BY_SYMBOL = {s.symbol: s for s in STOCKS}
SECTORS = sorted({s.sector for s in STOCKS})


def get_stock(symbol: str) -> Stock:
    try:
        return BY_SYMBOL[symbol.upper()]
    except KeyError:
        raise KeyError(f"Unknown symbol '{symbol}'.") from None
