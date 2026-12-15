"""REST API and WebSocket gateway tests (end to end through the broker)."""


def test_health_and_stocks(client):
    assert client.get("/api/health").json()["status"] == "ok"
    stocks = client.get("/api/stocks").json()
    assert len(stocks) == 11 and stocks[0]["topic"].startswith("stocks.")


def test_publish_validation_errors(client):
    r = client.post("/api/publish", json={"symbol": "AAPL", "price": -1})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    r = client.post("/api/publish", json={"symbol": "NOPE", "price": 10})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_symbol"
    r = client.post("/api/publish", json={"symbol": "AAPL", "price": 999})
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_rejected"


def test_pattern_check_endpoint(client):
    r = client.get("/api/broker/match", params={"pattern": "stocks.bist.*"})
    assert set(r.json()["topics"]) == {"stocks.bist.THYAO", "stocks.bist.ASELS", "stocks.bist.GARAN"}
    r = client.get("/api/broker/match", params={"pattern": "stocks..x"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_pattern"


def test_websocket_receives_only_subscribed_topics(client):
    with client.websocket_connect("/ws?client_id=tester1") as ws:
        welcome = ws.receive_json()
        assert welcome["type"] == "welcome" and "alerts.tester1" in welcome["patterns"]

        ws.send_json({"action": "subscribe", "pattern": "stocks.*.AAPL"})
        assert ws.receive_json()["type"] == "subscribed"

        price = client.get("/api/stocks").json()[0]["price"]  # AAPL
        client.post("/api/publish", json={"symbol": "MSFT", "price": 431.5})  # not subscribed
        client.post("/api/publish", json={"symbol": "AAPL", "price": round(price * 1.01, 2)})

        frame = ws.receive_json()
        assert frame["type"] == "message"
        assert frame["message"]["topic"] == "stocks.tech.AAPL"  # MSFT was never delivered


def test_websocket_rejects_bad_frames(client):
    with client.websocket_connect("/ws?client_id=tester2") as ws:
        ws.receive_json()
        ws.send_json({"action": "subscribe", "pattern": "stocks.#.AAPL"})
        assert ws.receive_json()["code"] == "invalid_pattern"
        ws.send_json({"action": "subscribe", "pattern": "alerts.someone_else"})
        assert ws.receive_json()["code"] == "invalid_pattern"
        ws.send_text("not json")
        assert ws.receive_json()["code"] == "bad_json"
        ws.send_json({"action": "dance"})
        assert ws.receive_json()["code"] == "unknown_action"


def test_alert_flow_end_to_end(client):
    with client.websocket_connect("/ws?client_id=tester3") as ws:
        ws.receive_json()
        price = next(s for s in client.get("/api/stocks").json() if s["symbol"] == "GARAN")["price"]
        r = client.post("/api/alerts", json={"client_id": "tester3", "symbol": "GARAN",
                                             "direction": "above", "threshold": round(price * 1.05, 2)})
        assert r.status_code == 201
        client.post("/api/publish", json={"symbol": "GARAN", "price": round(price * 1.08, 2)})
        frame = ws.receive_json()
        assert frame["message"]["topic"] == "alerts.tester3"
        assert frame["message"]["publisher"] == "alert-service"


def test_websocket_rejects_invalid_subscribe_patterns(client):
    with client.websocket_connect("/ws?client_id=tester4") as ws:
        ws.receive_json()

        for pattern in [123, [], {}, None, ""]:
            ws.send_json({
                "action": "subscribe",
                "pattern": pattern
            })
            response = ws.receive_json()
            assert response["type"] == "error"
            assert response["code"] == "invalid_pattern"

        ws.send_json({"action": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_websocket_rejects_invalid_unsubscribe_patterns(client):
    with client.websocket_connect("/ws?client_id=tester5") as ws:
        ws.receive_json()

        for pattern in [123, [], {}, None, ""]:
            ws.send_json({
                "action": "unsubscribe",
                "pattern": pattern
            })
            response = ws.receive_json()
            assert response["type"] == "error"
            assert response["code"] == "invalid_pattern"

        ws.send_json({"action": "ping"})
        assert ws.receive_json()["type"] == "pong"