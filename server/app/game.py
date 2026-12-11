from flask import current_app

from game.engine import GameEngine


def get_games() -> dict[str, GameEngine]:
    return current_app.extensions["games"]
