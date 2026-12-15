"""WebSocket gateway: turns every connected browser into a broker subscriber.

Protocol (JSON frames)
----------------------
Browser -> server
    {"action": "subscribe",   "pattern": "stocks.tech.*"}
    {"action": "unsubscribe", "pattern": "stocks.tech.*"}
    {"action": "ping"}

Server -> browser
    {"type": "welcome", "client_id", "subscription_id", "patterns"}
    {"type": "subscribed" | "unsubscribed", "pattern", "patterns"}
    {"type": "message", "message": {id, seq, topic, publisher, published_at, payload}}
    {"type": "error", "code", "detail"}
    {"type": "pong"}

On connect the client is subscribed to its private ``alerts.<client_id>``
topic and to ``market.status``. Price topics are chosen by the user.
"""

import asyncio
import json
import logging
import re
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.broker import InvalidTopic

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_PATTERNS = 20
_CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{4,32}$")


@router.websocket("/ws")
async def stream(websocket: WebSocket):
    services = websocket.app.state.services
    broker = services.broker

    client_id = websocket.query_params.get("client_id") or uuid.uuid4().hex[:10]
    if not _CLIENT_ID.match(client_id):
        await websocket.close(code=1008, reason="invalid client_id")
        return
    await websocket.accept()

    sub = broker.subscribe(
        f"browser-{client_id}",
        [f"alerts.{client_id}", "market.status"],
        kind="client",
        queue_size=200,
    )
    await websocket.send_json(
        {"type": "welcome", "client_id": client_id, "subscription_id": sub.id,
         "patterns": sorted(sub.patterns)}
    )

    async def reader():
        while True:
            raw = await websocket.receive_text()
            try:
                frame = json.loads(raw)
                action = frame.get("action")
            except (ValueError, AttributeError):
                await websocket.send_json(
                    {"type": "error", "code": "bad_json", "detail": "Frame must be a JSON object."}
                )
                continue
            if action == "ping":
                await websocket.send_json({"type": "pong"})
            elif action in ("subscribe", "unsubscribe"):
                await handle_pattern(action, frame.get("pattern"))
            else:
                await websocket.send_json(
                    {"type": "error", "code": "unknown_action",
                     "detail": f"Unknown action '{action}'."}
                )

    async def handle_pattern(action, pattern):
        try:
            if not isinstance(pattern, str) or not pattern:
                raise InvalidTopic("Pattern must be a non-empty string.")

            if action == "subscribe":
                if pattern not in sub.patterns and len(sub.patterns) >= MAX_PATTERNS:
                    raise InvalidTopic(f"At most {MAX_PATTERNS} subscriptions per client.")
                if isinstance(pattern, str) and pattern.startswith("alerts."):
                    raise InvalidTopic("You can only receive your own alert topic.")
                broker.add_pattern(sub.id, pattern)
            else:
                if pattern in (f"alerts.{client_id}",):
                    raise InvalidTopic("The private alert topic cannot be removed.")
                broker.remove_pattern(sub.id, pattern)
        except InvalidTopic as exc:
            await websocket.send_json({"type": "error", "code": "invalid_pattern", "detail": str(exc)})
            return
        await websocket.send_json(
            {"type": f"{action}d", "pattern": pattern, "patterns": sorted(sub.patterns)}
        )

    async def writer():
        while True:
            message = await sub.get()
            await websocket.send_json({"type": "message", "message": message.to_dict()})

    tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            exc = t.exception()
            if exc and not isinstance(exc, WebSocketDisconnect):
                logger.warning("WebSocket %s closed with %r", client_id, exc)
    finally:
        for t in tasks:
            t.cancel()
        broker.unsubscribe(sub.id)  # alert rules stay, so a page reload keeps them
