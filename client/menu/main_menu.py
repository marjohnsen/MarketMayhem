from pathlib import Path
from ui.canvas import Canvas
from ui.navigate import Navigation
from menu.interface import MenuInterface
from menu.registry import Menu


class MainMenu(MenuInterface):
    def __init__(self, api_registry) -> None:
        self.options = ["Join Game", "Host Menu", "Exit"]
        self.nav = Navigation(len(self.options))
        self.header_lines = (
            Path("ui/ascii_art/marketmayhem.txt")
            .read_text(encoding="utf-8")
            .splitlines()
        )

    def draw(self, canvas: Canvas) -> None:
        canvas.erase()
        canvas.draw_header_lines(self.header_lines)
        canvas.draw_menu(self.options, idx=self.nav.pos)
        canvas.noutrefresh()

    def route(self, key: int) -> Menu:
        if self.nav(key) == Navigation.SELECT:
            if self.nav.pos == 0:
                return Menu.MAIN
            elif self.nav.pos == 1:
                return Menu.HOST
            elif self.nav.pos == 2:
                return Menu.EXIT
        return Menu.MAIN
