import curses
from ui.canvas import Canvas
from ui.palette import init_pairs
from menu.interface import MenuInterface
from menu.registry import build_menu_instance_registry, Menu
from api.registry import build_api_instance_registry


class MenuController:
    def __init__(self, stdscr: curses.window) -> None:
        self.canvas = Canvas(stdscr)
        curses.curs_set(0)
        init_pairs()
        self.api = build_api_instance_registry()
        self.menu = build_menu_instance_registry(self.api)
        self.current_key = Menu.MAIN
        self.current_menu: MenuInterface = self.menu[self.current_key]

    def run(self) -> None:
        while True:
            self.canvas.erase()
            self.current_menu.draw(self.canvas)
            curses.doupdate()
            key = self.canvas.getch()
            if key == curses.KEY_RESIZE:
                self.canvas.clear()
                self.canvas.refresh()
                self.canvas.rebuild()
                continue
            next_key = self.current_menu.route(key)
            if next_key is Menu.EXIT:
                break
            self.current_key = next_key
            self.current_menu = self.menu[self.current_key]


def main(stdscr: curses.window) -> None:
    MenuController(stdscr).run()


if __name__ == "__main__":
    curses.wrapper(main)
