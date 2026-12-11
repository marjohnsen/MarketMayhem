import curses
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

type Key = str | int

ENTER = ("\n", "\r", curses.KEY_ENTER)
UP = (curses.KEY_UP, "k")
DOWN = (curses.KEY_DOWN, "j")
ESCAPE = "\x1b"
BLOCK_TO_ASCII = str.maketrans(
    "\u2580\u2584\u2588\u258c\u2590\u2591\u2592\u2593", "=_#||.:+"
)


@dataclass
class Input:
    label: str
    value: str = field(default="", repr=False)
    masked: bool = False
    cursor: int = field(init=False)

    def __post_init__(self) -> None:
        self.cursor = len(self.value)

    def edit(self, key: Key) -> None:
        if key == curses.KEY_LEFT:
            self.cursor = max(0, self.cursor - 1)
        elif key == curses.KEY_RIGHT:
            self.cursor = min(len(self.value), self.cursor + 1)
        elif key == curses.KEY_HOME:
            self.cursor = 0
        elif key == curses.KEY_END:
            self.cursor = len(self.value)
        elif key == "\x15":
            self.value = ""
            self.cursor = 0
        elif key in ("\b", "\x7f", curses.KEY_BACKSPACE) and self.cursor:
            self.value = self.value[: self.cursor - 1] + self.value[self.cursor :]
            self.cursor -= 1
        elif key == curses.KEY_DC:
            self.value = self.value[: self.cursor] + self.value[self.cursor + 1 :]
        elif isinstance(key, str) and key.isprintable():
            self.value = self.value[: self.cursor] + key + self.value[self.cursor :]
            self.cursor += len(key)

    def display(self, width: int, focused: bool) -> str:
        value = "*" * len(self.value) if self.masked else self.value
        label = f"{self.label}: "
        if not focused:
            return label + value
        value = value[: self.cursor] + "|" + value[self.cursor :]
        start = max(0, self.cursor - max(0, width - len(label) - 2))
        return label + value[start:]


@dataclass(frozen=True)
class Row:
    text: str
    style: int = 0
    centered: bool = False
    artwork: bool = False


@dataclass(frozen=True)
class View:
    rows: tuple[Row, ...]
    notice: str = ""
    footer: str = ""


def printable(text: str) -> str:
    return "".join(char if " " <= char <= "~" else "?" for char in text)


@cache
def load_art(name: str) -> tuple[str, ...]:
    path = Path(__file__).with_name("art") / f"{name}.txt"
    return tuple(
        line.rstrip() for line in path.read_text(encoding="utf-8").splitlines()
    )


def art_rows(name: str, width: int, available: int) -> tuple[Row, ...]:
    if available < 5:
        return ()
    lines = load_art(name)
    if name == "marketmayhem" and width < max(map(len, lines)):
        if available < 11:
            return ()
        # Stack the original two words when they won't fit side by side.
        face = lines[:5]
        lines = (
            *(line[:49].rstrip() for line in face),
            "",
            *(line[50:] for line in face),
        )
    else:
        lines = lines[:available]
    span = max(map(len, lines))
    if span > width:
        return ()
    return tuple(
        Row(line.ljust(span), curses.A_BOLD, centered=True, artwork=True)
        for line in lines
    )


class Terminal:
    def __init__(self, window: curses.window) -> None:
        self.window = window
        self.window.keypad(True)
        self.window.timeout(100)
        curses.set_escdelay(150)
        try:
            curses.curs_set(0)
        except curses.error:
            # Not all terminals can change cursor visibility.
            pass
        self.phosphor = 0
        self.amber = 0
        if (
            curses.has_colors()
            and curses.COLORS > curses.COLOR_GREEN
            and curses.COLOR_PAIRS > 1
        ):
            curses.init_pair(1, curses.COLOR_GREEN, curses.COLOR_BLACK)
            self.phosphor = self.amber = curses.color_pair(1)
            self.window.bkgdset(" ", self.phosphor)
            if curses.COLORS > curses.COLOR_YELLOW and curses.COLOR_PAIRS > 2:
                curses.init_pair(2, curses.COLOR_YELLOW, curses.COLOR_BLACK)
                self.amber = curses.color_pair(2)
        self.block_art = bool(self.phosphor) and (
            self.window.encoding.lower().replace("-", "") == "utf8"
        )
        self.last_frame: tuple[int, int, View] | None = None

    def read(self) -> Key | None:
        try:
            return self.window.get_wch()
        except curses.error:
            return None

    def size(self) -> tuple[int, int]:
        return self.window.getmaxyx()

    def draw(self, view: View) -> None:
        height, width = self.size()
        frame = height, width, view
        if frame == self.last_frame:
            return
        self.window.erase()
        if width > 1:
            if height >= 3:
                for y, row in enumerate(view.rows[: height - 2]):
                    self.write(y, row, width)
                self.write(
                    height - 2, Row(view.notice, curses.A_BOLD), width, self.amber
                )
                self.write(height - 1, Row(view.footer, curses.A_DIM), width)
            elif height:
                self.write(0, Row("Resize terminal"), width)
        self.window.refresh()
        self.last_frame = frame

    def write(self, y: int, row: Row, width: int, color: int | None = None) -> None:
        if row.text:
            if row.artwork:
                text = (
                    row.text
                    if self.block_art
                    else printable(row.text.translate(BLOCK_TO_ASCII))
                )
                limit = width
            else:
                text = printable(row.text)
                limit = width - 1
            column = max(0, (limit - len(text)) // 2) if row.centered else 0
            style = row.style | (self.phosphor if color is None else color)
            self.window.addnstr(y, column, text, limit - column, style)
