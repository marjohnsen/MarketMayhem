import curses
import sys

from marketmayhem.api import HTTPWorker
from marketmayhem.app import Application
from marketmayhem.terminal import Terminal


def run(stdscr: curses.window) -> None:
    terminal = Terminal(stdscr)
    Application(HTTPWorker()).run(terminal)


def main() -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("MarketMayhem needs an interactive terminal.", file=sys.stderr)
        return 1
    try:
        curses.wrapper(run)
    except KeyboardInterrupt:
        return 0
    except curses.error as error:
        print(f"Terminal error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
