from typing import Any, Dict, Union

import requests
from api.interface import APIInterface


class AdminAPI(APIInterface):
    def __init__(self) -> None:
        self.server_address: Union[str, None] = None
        self.admin_key: Union[str, None] = None
        self.game_key: Union[str, None] = None

    def connect(self, server_address: str, admin_key: str) -> int:
        self.server_address = server_address
        self.admin_key = admin_key
        api_url = f"http://{self.server_address}/check_admin_connection"
        payload = {"admin_key": self.admin_key}
        response = requests.post(api_url, json=payload)
        response.raise_for_status()
        return 0

    def create_game(self, epochs: int, timestep: int) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/create_game"
        payload = {
            "admin_key": self.admin_key,
            "epochs": epochs,
            "timestep": timestep,
        }

        response = requests.post(api_url, json=payload)

        if response.status_code >= 400:
            raise requests.HTTPError(f"HTTP {response.status_code}: {response.text}")

        self.game_key = response.json().get("game_key")
        return response.json()

    def start_game(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/start_game"
        payload = {
            "admin_key": self.admin_key,
            "game_key": self.game_key,
        }

        response = requests.post(api_url, json=payload)

        if response.status_code >= 400:
            raise requests.HTTPError(f"HTTP {response.status_code}: {response.text}")

        return response.json()

    def stop_game(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/stop_game"
        payload = {
            "admin_key": self.admin_key,
            "game_key": self.game_key,
        }
        response = requests.post(api_url, json=payload)

        if response.status_code >= 400:
            raise requests.HTTPError(f"HTTP {response.status_code}: {response.text}")

        return response.json()

    def game_status(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/game_status"
        payload = {
            "game_key": self.game_key,
            "admin_key": self.admin_key,
        }
        response = requests.post(api_url, json=payload)

        if response.status_code >= 400:
            raise requests.HTTPError(f"HTTP {response.status_code}: {response.text}")

        return response.json()

    def list_players(self) -> Dict[str, Any]:
        api_url = f"http://{self.server_address}/list_players"
        payload = {
            "game_key": self.game_key,
            "admin_key": self.admin_key,
        }
        response = requests.post(api_url, json=payload)

        if response.status_code >= 400:
            raise requests.HTTPError(f"HTTP {response.status_code}: {response.text}")

        return response.json()
