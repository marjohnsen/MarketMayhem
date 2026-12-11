from flask import Flask, jsonify, request

from app.config import Config
from app.db import db
from app.routes.admin_routes import admin_routes
from app.routes.game_routes import game_routes
from app.validators import abort_json
from game import GameConflict


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    app.extensions["games"] = {}

    db.init_app(app)
    with app.app_context():
        db.create_all()

    app.register_blueprint(admin_routes)
    app.register_blueprint(game_routes)

    @app.before_request
    def require_single_process() -> None:
        if request.is_multiprocess:
            abort_json("Live games require a single server process.", 503)

    @app.errorhandler(GameConflict)
    def handle_game_conflict(error: GameConflict):
        return jsonify({"error": str(error)}), 409

    return app
