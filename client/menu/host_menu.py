from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, cast

from ui.canvas import Canvas
from ui.navigate import Navigation
from menu.interface import MenuInterface
from menu.registry import Menu
from api.registry import API
from api.admin_api import AdminAPI
from api.game_api import GameAPI


class HostMenu(MenuInterface):
    def __new__(cls, api_registry):
        game = cast(GameAPI, api_registry[API.GAME])
        if game.server_address and game.game_key:
            return ConnectedHostMenu(api_registry)
        return DisconnectedHostMenu(api_registry)


class DisconnectedHostMenu(MenuInterface):
    def __init__(self, api_registry) -> None:
        super().__init__(api_registry)
        self.header_lines = (
            Path("ui/ascii_art/marketmayhem.txt")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.options = ["Create Game", "Back"]
        self.nav = Navigation(len(self.options))

    def draw(self, canvas: Canvas) -> None:
        canvas.erase()
        canvas.draw_header_lines(self.header_lines)
        canvas.draw_menu(self.options, idx=self.nav.pos)
        canvas.noutrefresh()

    def route(self, key: int) -> Menu:
        action = self.nav(key)
        if action == Navigation.SELECT:
            if self.nav.pos == 0:
                return Menu.CREATE_GAME if hasattr(Menu, "CREATE_GAME") else Menu.HOST
            if self.nav.pos == 1:
                return Menu.MAIN
        return Menu.HOST


class ConnectedHostMenu(MenuInterface):
    def __init__(self, api_registry) -> None:
        super().__init__(api_registry)
        self.header_lines = (
            Path("ui/ascii_art/marketmayhem.txt")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.options = ["Update Status", "Start Game", "End Game", "Abort", "Back"]
        self.nav = Navigation(len(self.options))
        self.error: Optional[str] = None

    def draw(self, canvas: Canvas) -> None:
        canvas.erase()
        canvas.draw_header_lines(self.header_lines)
        canvas.draw_menu(self.options, idx=self.nav.pos)
        if self.error:
            canvas.draw_centered_text("E: " + self.error, y_offset=2)
        canvas.noutrefresh()

    def route(self, key: int) -> Menu:
        if not self._is_connected():
            return Menu.HOST

        action = self.nav(key)
        if action == Navigation.SELECT:
            if self.nav.pos == 0:
                self._safe(lambda: cast(AdminAPI, self.api[API.ADMIN]).game_status())
            elif self.nav.pos == 1:
                self._safe(lambda: cast(AdminAPI, self.api[API.ADMIN]).start_game())
            elif self.nav.pos == 2:
                self._safe(lambda: cast(AdminAPI, self.api[API.ADMIN]).stop_game())
            elif self.nav.pos == 3:
                self._abort()
                return Menu.HOST
            elif self.nav.pos == 4:
                return Menu.MAIN
        return Menu.HOST

    def _is_connected(self) -> bool:
        game = cast(GameAPI, self.api[API.GAME])
        return bool(game.server_address and game.game_key)

    def _abort(self) -> None:
        game = cast(GameAPI, self.api[API.GAME])
        admin = cast(AdminAPI, self.api[API.ADMIN])
        game.server_address = None
        game.game_key = None
        game.player_key = None
        admin.game_key = None

    def _safe(self, fn: Callable[[], object]) -> None:
        try:
            fn()
            self.error = None
        except Exception as e:
            self.error = str(e)
