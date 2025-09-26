from menu.interface import MenuInterface
from menu.registry import Menu


class ExitMenu(MenuInterface):
    def draw(self, canvas) -> None:
        pass

    def route(self, key: int) -> Menu:
        return Menu.EXIT
