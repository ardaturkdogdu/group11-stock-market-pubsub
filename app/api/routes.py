"""REST endpoints. They give the UI the data it needs and let an analyst publish prices.

The routes do not deliver price updates themselves - live updates always flow
publisher -> broker -> subscriber (see ws.py for the browser subscriber).
"""

from fastapi import APIRouter, Query, Request

from app.broker import InvalidTopic
from app.publishers import SECTORS, STOCKS, PriceRejected
from app.subscribers import InvalidAlert

from .errors import ApiError
from .schemas import CLIENT_ID, AlertRequest, FeedControl, PublishRequest

router = APIRouter(prefix="/api")


def services(request: Request):
    return request.app.state.services


@router.get("/health")
async def health(request: Request):
    s = services(request)
    return {"status": "ok", "feed_running": s.feed.running, "published": s.broker.published}


@router.get("/stocks")
async def stocks(request: Request):
    s = services(request)
    latest = s.history.latest()
    return [
        {
            "symbol": st.symbol,
            "name": st.name,
            "sector": st.sector,
            "topic": st.topic,
            "price": round(s.feed.prices[st.symbol], 2),
            "open": round(s.feed.open_prices[st.symbol], 2),
            "last_update": latest.get(st.symbol, {}).get("at"),
        }
        for st in STOCKS
    ]


@router.get("/topics")
async def topics():
    return {
        "sectors": SECTORS,
        "examples": [
            {"pattern": "stocks.#", "meaning": "every stock update"},
            {"pattern": "stocks.tech.*", "meaning": "every tech stock"},
            {"pattern": "stocks.*.AAPL", "meaning": "only Apple"},
            {"pattern": "stocks.bist.#", "meaning": "Borsa Istanbul stocks"},
        ],
    }


@router.get("/history/{symbol}")
async def history(symbol: str, request: Request):
    if symbol.upper() not in {s.symbol for s in STOCKS}:
        raise ApiError(404, "unknown_symbol", f"Unknown symbol '{symbol}'.")
    return {"symbol": symbol.upper(), "points": services(request).history.history(symbol)}


@router.post("/publish", status_code=201)
async def publish(body: PublishRequest, request: Request):
    """Analyst desk: a second publisher that sends a hand-entered price."""
    try:
        return services(request).feed.publish_manual(body.symbol, body.price)
    except KeyError as exc:
        raise ApiError(404, "unknown_symbol", str(exc).strip("'\""))
    except PriceRejected as exc:
        raise ApiError(409, "price_rejected", str(exc))


@router.get("/feed")
async def feed_status(request: Request):
    f = services(request).feed
    return {"running": f.running, "interval": f.interval, "ticks": f.ticks}


@router.post("/feed")
async def feed_control(body: FeedControl, request: Request):
    f = services(request).feed
    if body.interval is not None:
        f.interval = body.interval
    if body.running is not None and body.running != f.running:
        f.set_running(body.running)
    return {"running": f.running, "interval": f.interval, "ticks": f.ticks}


@router.get("/alerts")
async def list_alerts(request: Request, client_id: str = Query(pattern=CLIENT_ID)):
    return services(request).alerts.rules_for(client_id)


@router.post("/alerts", status_code=201)
async def create_alert(body: AlertRequest, request: Request):
    try:
        rule = services(request).alerts.add_rule(
            body.client_id, body.symbol, body.direction, body.threshold
        )
    except KeyError as exc:
        raise ApiError(404, "unknown_symbol", str(exc).strip("'\""))
    except InvalidAlert as exc:
        raise ApiError(400, "invalid_alert", str(exc))
    return {"id": rule.id, "symbol": rule.symbol, "direction": rule.direction,
            "threshold": rule.threshold, "topic": f"alerts.{rule.client_id}"}


@router.delete("/alerts/{rule_id}", status_code=204)
async def delete_alert(rule_id: str, request: Request):
    services(request).alerts.remove_rule(rule_id)


@router.get("/broker/stats")
async def broker_stats(request: Request):
    return services(request).broker.stats()


@router.get("/broker/match")
async def match(pattern: str, request: Request):
    """Which topics would this pattern receive? Used by the UI before subscribing."""
    from app.broker import matches, validate_pattern

    try:
        validate_pattern(pattern)
    except InvalidTopic as exc:
        raise ApiError(400, "invalid_pattern", str(exc))
    return {"pattern": pattern, "topics": [s.topic for s in STOCKS if matches(pattern, s.topic)]}
