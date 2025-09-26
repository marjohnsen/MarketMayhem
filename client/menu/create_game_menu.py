from pathlib import Path
from typing import cast

from api.admin_api import AdminAPI
from api.registry import API
from ui.canvas import Canvas

from menu.interface import MenuInterface
from menu.registry import Menu


class CreateGameMenu(MenuInterface):
    def __init__(self, api_registry) -> None:
        super().__init__(api_registry)
        self.header_lines = (
            Path("ui/ascii_art/create_game.txt")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self._error: str | None = None
        self._share_info: list[str] | None = None

    def draw(self, canvas: Canvas) -> None:
        canvas.erase()
        canvas.draw_header_lines(self.header_lines)

        if self._error:
            canvas.draw_lines([f"E: {self._error}", "", "Press any key to continue"])
            canvas.noutrefresh()
            return

        if self._share_info:
            canvas.draw_lines(self._share_info + ["", "Press any key to continue"])
            canvas.noutrefresh()
            return

        address = canvas.draw_prompt("Enter server address: ")
        admin_key = canvas.draw_prompt("Enter admin key: ")
        epochs = canvas.draw_prompt("Enter number of epochs: ")
        timestep = canvas.draw_prompt("Enter time between each epoch: ")

        try:
            admin = cast(AdminAPI, self.api[API.ADMIN])
            admin.connect(address, admin_key)
            response = admin.create_game(int(epochs), int(timestep))
            game_key = response.get("game_key") or ""

            self._share_info = [
                "Share with players:",
                f"Server Address: {address}",
                f"Game Key: {game_key}",
            ]

            canvas.erase()
            canvas.draw_header_lines(self.header_lines)
            canvas.draw_lines(self._share_info + ["", "Press any key to continue"])
            canvas.noutrefresh()
            return

        except Exception as e:
            self._error = str(e)
            canvas.erase()
            canvas.draw_header_lines(self.header_lines)
            canvas.draw_lines([f"E: {self._error}", "", "Press any key to continue"])
            canvas.noutrefresh()
            return

    def route(self, key: int) -> Menu:
        if self._error or self._share_info:
            self._error = None
            self._share_info = None
            return Menu.HOST
        return Menu.CREATE_GAME
