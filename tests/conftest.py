import os

import pytest

os.environ["START_FEED"] = "0"  # tests drive the feed by hand with feed.tick()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
