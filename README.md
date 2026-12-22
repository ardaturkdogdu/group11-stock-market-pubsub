# Group 11 – Stock Market Updates (Publish-Subscribe)

SENG 315 Software Architectures · Homework III · Section 1

Stock prices are **published** to topics such as `stocks.tech.AAPL`. Users **subscribe** to the
topics they care about (`stocks.tech.*`, `stocks.*.THYAO`, `stocks.#`) and receive only those
updates, live, in the browser. A **broker** sits between the two sides and routes every message
by topic. Publishers and subscribers never reference each other.

- **Live app:** https://group11-stock-pubsub.onrender.com
- **API docs (Swagger):** `/docs` · **Broker statistics:** `/api/broker/stats`

![Architecture](docs/architecture.png)

## Components

| Role | Component | File | Owner |
|---|---|---|---|
| Broker | Topic router, subscription registry, per-subscriber queues, stats | `app/broker/` | Arda Türkdoğdu |
| App wiring + deployment | Lifespan that starts every component, Render blueprint | `app/main.py`, `render.yaml` | Arda Türkdoğdu |
| Publisher | Market feed (simulated exchange) | `app/publishers/market_feed.py` | Moqbel |
| Publisher | Analyst desk (manual price, circuit breaker) | `app/publishers/market_feed.py` | Moqbel |
| Subscriber | History store (`stocks.#`) | `app/subscribers/history.py` | Moqbel |
| Subscriber + publisher | Alert service (`stocks.#` → `alerts.<client_id>`) | `app/subscribers/alerts.py` | Moqbel |
| Subscriber gateway | WebSocket gateway: one broker subscription per browser | `app/api/ws.py` | Mariya Selin Yazıcı |
| API | REST endpoints, validation, error format | `app/api/routes.py` | Mariya Selin Yazıcı |
| UI | Market board, alerts, publisher desk, broker monitor | `static/` | Mariya Selin Yazıcı |
| Subscriber + publisher | Market analytics: SMA crossover signals (`stocks.#` → `signals.<sector>.<SYMBOL>`) | `app/analytics/`, `static/signals.js` | Emir Hakkı Alıcı |

## Topics

| Topic | Published by | Example subscribers |
|---|---|---|
| `stocks.<sector>.<SYMBOL>` | market feed, analyst desk | browsers, history store, alert service |
| `alerts.<client_id>` | alert service | that one browser only |
| `signals.<sector>.<SYMBOL>` | analytics service | browsers that subscribe (`signals.#`, `signals.tech.*`) |
| `market.status` | market feed (pause / resume) | every browser |

Subscription patterns support `*` (exactly one level) and `#` (zero or more levels, last position only).

## How one update flows

1. The market feed changes the AAPL price and calls `broker.publish("stocks.tech.AAPL", quote, "market-feed")`.
2. The broker checks every subscription's patterns. Matching subscriptions get the message in their own queue.
3. The WebSocket gateway task of each matching browser takes the message from its queue and sends it as a JSON frame.
4. The history store and the alert service (both `stocks.#`) also receive it. If a user's rule
   "AAPL above 200" is crossed, the alert service publishes a new message to `alerts.<client_id>`,
   and only that user's browser receives it.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload        # http://127.0.0.1:8000
pytest                               # 41 tests
```

Environment variables: `FEED_INTERVAL` (seconds between ticks, default 1.5), `START_FEED` (`0` disables the feed), `SMA_SHORT` / `SMA_LONG` (analytics windows, default 3 and 8).

## Deploy (Render)

`render.yaml` describes one free web service. The broker lives in memory, so the service runs with
**one worker** – every publisher and subscriber must be in the same process. On Render:
New → Blueprint → select this repository → Apply.

## Error handling

| Case | Result |
|---|---|
| Invalid pattern (`stocks.#.AAPL`, `stocks..x`) | WebSocket `error` frame `invalid_pattern` / HTTP 400 |
| Subscribing to someone else's `alerts.*` topic | `invalid_pattern` |
| Price ≤ 0 or missing field | HTTP 422 `validation_error` |
| Unknown symbol | HTTP 404 `unknown_symbol` |
| Price more than 20 % from last price | HTTP 409 `price_rejected` (circuit breaker) |
| Slow subscriber | oldest queued message dropped, counted in `dropped` |
| Subscriber handler raises | error counted, other subscribers keep receiving |
| WebSocket drops | browser reconnects every 2 s and re-subscribes |
