from typing import Any, Dict, Union

import requests
from api.interface import APIInterface


class GameAPI(APIInterface):
    def __init__(self) -> None:
        self.server_address: Union[str, None] = None
        self.game_key: Union[str, None] = None
        self.player_key: Union[str, None] = None

    def connect(self, server_address: str, game_key: str) -> int:
        self.server_address = server_address
        self.game_key = game_key
        api_url = f"http://{self.server_address}/check_game_connection"
        payload = {"game_key": self.game_key}
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        return 0

    def join_game(self, player_name: str) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/join_game"
        payload = {
            "game_key": self.game_key,
            "player_name": player_name,
        }
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        result = response.json()
        self.player_key = result.get("player_key")
        return result

    def game_status(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/game_status"
        payload = {
            "game_key": self.game_key,
            "player_key": self.player_key,
        }
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        return response.json()

    def get_latest_price(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/get_latest_price"
        payload = {
            "game_key": self.game_key,
            "player_key": self.player_key,
        }
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        return response.json()

    def trade(self, position: int) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/trade"
        payload = {
            "game_key": self.game_key,
            "player_key": self.player_key,
            "position": position,
        }
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        return response.json()

    def get_scoreboard(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/get_scoreboard"
        payload = {"game_key": self.game_key}
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        return response.json()
