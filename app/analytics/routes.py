"""REST endpoints of the analytics component (read only)."""

from fastapi import APIRouter, Request

from app.api.errors import ApiError
from app.publishers import STOCKS

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _analytics(request: Request):
    return request.app.state.services.analytics


@router.get("")
async def overview(request: Request):
    """Current indicators for every stock plus the latest signals."""
    return _analytics(request).snapshot()


@router.get("/{symbol}")
async def one_stock(symbol: str, request: Request):
    if symbol.upper() not in {s.symbol for s in STOCKS}:
        raise ApiError(404, "unknown_symbol", f"Unknown symbol '{symbol}'.")
    return _analytics(request).indicators(symbol.upper())
