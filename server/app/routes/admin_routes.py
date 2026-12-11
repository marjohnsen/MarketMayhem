from flask import Blueprint, Response, jsonify

from app.db import db
from app.game import get_games
from app.models import Lobby, Player
from app.validators import AdminValidators
from game.engine import GameEngine

admin_routes = Blueprint("admin_routes", __name__)


@admin_routes.route("/check_admin_connection", methods=["POST"])
def check_admin_connection() -> Response:
    AdminValidators().require_fields(admin_key=str).validate_admin_key()
    return Response(status=200)


@admin_routes.route("/create_game", methods=["POST"])
def create_game() -> Response:
    validators = (
        AdminValidators()
        .require_fields(admin_key=str, epochs=int, timestep=int)
        .validate_admin_key()
        .validate_epochs()
        .validate_timestep()
    )
    game = GameEngine(validators.data["epochs"], validators.data["timestep"])

    lobby: Lobby = Lobby()
    db.session.add(lobby)
    db.session.commit()

    get_games()[lobby.key] = game
    return jsonify({"game_key": lobby.key})


@admin_routes.route("/start_game", methods=["POST"])
def start_game() -> Response:
    validators = AdminValidators().require_fields(admin_key=str, game_key=str).validate_admin_key()
    game = validators.get_game()
    with game.lock:
        players = Player.query.filter_by(game_key=validators.data["game_key"]).all()
        game.start([player.key for player in players])

    return jsonify({"message": "The game has started"})


@admin_routes.route("/stop_game", methods=["POST"])
def stop_game() -> Response:
    validators = AdminValidators().require_fields(admin_key=str, game_key=str).validate_admin_key()
    validators.get_game().stop()

    return jsonify({"message": "The game has stopped"})
