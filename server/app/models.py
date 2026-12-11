import uuid

from app.db import db


def new_key() -> str:
    return uuid.uuid4().hex[:8]


class Lobby(db.Model):
    __tablename__ = "lobbies"

    key = db.Column(db.String(8), primary_key=True, default=new_key)


class Player(db.Model):
    __tablename__ = "players"

    key = db.Column(db.String(8), primary_key=True, default=new_key)
    name = db.Column(db.String(20), nullable=False)
    game_key = db.Column(db.String(8), db.ForeignKey("lobbies.key"), nullable=False, index=True)

    __table_args__ = (db.UniqueConstraint("name", "game_key", name="uq_player_name_gameplay"),)
