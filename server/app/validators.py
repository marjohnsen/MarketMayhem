import re
from typing import Any, Never, Self

from flask import abort, current_app, jsonify, request

from app.game import get_games
from app.models import Player
from game.engine import GameEngine


def abort_json(message: str, status: int = 400) -> Never:
    response = jsonify({"error": message})
    response.status_code = status
    abort(response)


class BaseValidators:
    """Base class for route-specific validators."""

    def __init__(self) -> None:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort_json("Request body must be a JSON object.")
        self.data: dict[str, Any] = data

    def require_fields(self, **fields: type[str] | type[int]) -> Self:
        for field, expected_type in fields.items():
            value = self.data.get(field)
            if value is None or value == "":
                abort_json(f"Missing field: {field}.")
            if type(value) is not expected_type:
                description = "an integer" if expected_type is int else "a string"
                abort_json(f"{field} must be {description}.")
        return self

    def validate_admin_key(self) -> Self:
        if self.data["admin_key"] != current_app.config["ADMIN_KEY"]:
            abort_json("Invalid admin key.", 403)
        return self

    def get_game(self) -> GameEngine:
        game = get_games().get(self.data["game_key"])
        if game is None:
            abort_json("Game not found.", 404)
        return game


class AdminValidators(BaseValidators):
    def validate_epochs(self) -> Self:
        if not (60 <= self.data["epochs"] <= 600):
            abort_json("Epochs must be between 60 and 600.")
        return self

    def validate_timestep(self) -> Self:
        if not (1 <= self.data["timestep"] <= 10):
            abort_json("Timestep must be between 1 and 10.")
        return self


class GameValidators(BaseValidators):
    def validate_player_key(self) -> Self:
        player = Player.query.filter_by(
            key=self.data["player_key"], game_key=self.data["game_key"]
        ).first()
        if player is None:
            abort_json("Invalid player key for this game.", 403)
        return self

    def validate_game_access(self) -> Self:
        if self.data.get("admin_key") is not None:
            return self.require_fields(admin_key=str).validate_admin_key()
        return self.require_fields(player_key=str).validate_player_key()

    def validate_new_player_name(self) -> Self:
        player_name = self.data["player_name"]
        if not re.fullmatch(r"[a-zA-Z0-9]{3,20}", player_name):
            abort_json("Player name must contain 3 to 20 letters or numbers.")
        if Player.query.filter_by(name=player_name, game_key=self.data["game_key"]).first():
            abort_json("A player with this name already joined the game.", 409)
        return self
