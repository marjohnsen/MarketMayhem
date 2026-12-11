import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("ADMIN_KEY", "test-admin-key")


@pytest.fixture
def app(monkeypatch):
    from app import create_app
    from app.config import Config
    from game.engine import GameEngine

    monkeypatch.setattr(Config, "SQLALCHEMY_DATABASE_URI", "sqlite://")
    monkeypatch.setattr(GameEngine, "run", lambda self: None)
    return create_app()


@pytest.fixture
def admin_key(app):
    return app.config["ADMIN_KEY"]


@pytest.fixture
def call(app):
    client = app.test_client()

    def post(endpoint, status=200, **payload):
        response = client.post(f"/{endpoint}", json=payload)
        assert response.status_code == status, response.get_data(as_text=True)
        return response.get_json()

    return post


@pytest.fixture
def lobby(app, call, admin_key):
    key = call("create_game", admin_key=admin_key, epochs=60, timestep=1)["game_key"]
    players = {
        name: call("join_game", game_key=key, player_name=name)["player_key"]
        for name in ("alice", "bob")
    }
    return SimpleNamespace(key=key, players=players, engine=app.extensions["games"][key])


@pytest.fixture
def running(lobby, call, admin_key):
    call("start_game", admin_key=admin_key, game_key=lobby.key)
    return lobby
