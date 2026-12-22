"""Application entry point: wires publishers, the broker and subscribers together.

    MarketFeed / analyst desk  --publish-->  Broker  --deliver-->  subscribers
                                                       (browsers via WebSocket,
                                                        HistorySubscriber,
                                                        AlertService)

Run locally:  uvicorn app.main:app --reload
"""

import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analytics import AnalyticsService
from app.analytics import routes as analytics_routes
from app.api import errors, routes, ws
from app.broker import Broker
from app.publishers import MarketFeed
from app.subscribers import AlertService, HistorySubscriber

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@dataclass
class Services:
    broker: Broker
    feed: MarketFeed
    history: HistorySubscriber
    alerts: AlertService
    analytics: AnalyticsService


def build_services(start_feed: bool = True, interval: float = None, seed=None) -> Services:
    broker = Broker()
    history = HistorySubscriber(broker)
    alerts = AlertService(broker)
    analytics = AnalyticsService(
        broker,
        short=int(os.getenv("SMA_SHORT", "3")),
        long=int(os.getenv("SMA_LONG", "8")),
    )
    feed = MarketFeed(broker, interval=interval or float(os.getenv("FEED_INTERVAL", "1.5")), seed=seed)
    history.start()
    alerts.start()
    analytics.start()
    if start_feed:
        feed.start()
    return Services(broker=broker, feed=feed, history=history, alerts=alerts, analytics=analytics)


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_feed = os.getenv("START_FEED", "1") == "1"
    app.state.services = build_services(start_feed=start_feed)
    yield
    await app.state.services.feed.stop()
    await app.state.services.broker.close()


app = FastAPI(
    title="Group 11 - Stock Market Updates (Publish-Subscribe)",
    version="1.0.0",
    lifespan=lifespan,
)
errors.install(app)
app.include_router(routes.router)
app.include_router(ws.router)
app.include_router(analytics_routes.router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC_DIR / "index.html")
