import numpy as np
from flask import Blueprint, Response, jsonify

from app.db import db
from app.models import Player
from app.validators import GameValidators

game_routes = Blueprint("game_routes", __name__)


@game_routes.route("/check_game_connection", methods=["POST"])
def check_game_connection() -> Response:
    GameValidators().require_fields(game_key=str).get_game()
    return Response(status=200)


@game_routes.route("/join_game", methods=["POST"])
def join_game() -> Response:
    validators = GameValidators().require_fields(game_key=str, player_name=str)
    game = validators.get_game()
    data = validators.data
    with game.lock:
        game.require_status("waiting")
        validators.validate_new_player_name()
        new_player = Player(name=data["player_name"], game_key=data["game_key"])  # type: ignore
        db.session.add(new_player)
        db.session.commit()

    return jsonify(
        {
            "message": f"Player {data['player_name']} has successfully joined the game.",
            "player_key": new_player.key,
        }
    )


@game_routes.route("/game_status", methods=["POST"])
def game_status() -> Response:
    validators = GameValidators().require_fields(game_key=str)
    game = validators.get_game()
    validators.validate_game_access()
    with game.lock:
        return jsonify({"status": game.status})


@game_routes.route("/list_players", methods=["POST"])
def list_players() -> Response:
    validators = GameValidators().require_fields(game_key=str)
    validators.get_game()
    validators.validate_game_access()
    players = Player.query.filter_by(game_key=validators.data["game_key"]).all()
    player_names = [player.name for player in players]

    return jsonify({"players": player_names})


@game_routes.route("/get_latest_price", methods=["POST"])
def get_latest_price() -> Response:
    validators = GameValidators().require_fields(game_key=str, player_key=str)
    game = validators.get_game()
    validators.validate_player_key()
    epoch, latest_price = game.exchange.get_latest_price()

    return jsonify({"epoch": epoch, "price": latest_price})


@game_routes.route("/trade", methods=["POST"])
def trade() -> Response:
    validators = GameValidators().require_fields(game_key=str, player_key=str, position=int)
    game = validators.get_game()
    validators.validate_player_key()
    epoch, leverage = game.trade(validators.data["player_key"], validators.data["position"])

    return jsonify({"epoch": epoch, "leverage": leverage})


@game_routes.route("/get_scoreboard", methods=["POST"])
def get_scoreboard() -> Response:
    validators = GameValidators().require_fields(game_key=str)
    exchange = validators.get_game().exchange
    log_returns, position_changes, trading_volume = exchange.get_history()
    start_price = exchange.start_price
    price_series = np.exp(np.cumsum(log_returns)) * start_price

    scores = {}
    players = Player.query.filter_by(game_key=validators.data["game_key"]).all()
    for player in players:
        changes = position_changes.get(player.key)
        if changes is None:
            continue
        positions = np.cumsum(changes)
        portfolio = start_price * np.exp(np.cumsum(positions * log_returns))

        scores[player.name] = {
            "positions": positions.tolist(),
            "portfolio": portfolio.tolist(),
            "score": float(portfolio[-1]),
            "name": player.name,
        }

    return jsonify(
        {
            "players": scores,
            "price": {
                "series": price_series.tolist(),
                "volume": trading_volume.tolist(),
                "start_price": start_price,
            },
        }
    )
