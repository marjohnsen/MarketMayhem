import curses

import pytest

from marketmayhem.terminal import Input, Row, Terminal, View, art_rows, load_art


def typed(*keys):
    field = Input("x")
    for key in keys:
        field.edit(key)
    return field


@pytest.mark.parametrize(
    ("keys", "value", "cursor"),
    [
        (("a", "b", "c"), "abc", 3),
        (("a", "b", curses.KEY_LEFT, "X"), "aXb", 2),
        (("a", "b", *[curses.KEY_LEFT] * 3, "X"), "Xab", 1),
        (("a", "b", curses.KEY_HOME, curses.KEY_RIGHT, curses.KEY_END, curses.KEY_RIGHT), "ab", 2),
        (("a", "b", curses.KEY_BACKSPACE), "a", 1),
        (("a", "b", "\x7f"), "a", 1),
        (("a", "b", curses.KEY_HOME, curses.KEY_BACKSPACE), "ab", 0),
        (("a", "b", curses.KEY_HOME, curses.KEY_DC), "b", 0),
        (("a", "b", curses.KEY_DC), "ab", 2),
        (("a", "b", "\x15"), "", 0),
        (("a", "\t", "\x01", curses.KEY_F1, "b"), "ab", 2),
    ],
)
def test_input_editing(keys, value, cursor):
    field = typed(*keys)

    assert (field.value, field.cursor) == (value, cursor)


def test_input_display_shows_the_cursor_only_when_focused():
    field = Input("Name", "bob")

    assert field.display(40, focused=False) == "Name: bob"
    assert field.display(40, focused=True) == "Name: bob|"
    field.edit(curses.KEY_HOME)
    assert field.display(40, focused=True) == "Name: |bob"


def test_masked_input_hides_the_value_everywhere():
    field = Input("Key", "hunter2", masked=True)

    assert field.display(40, focused=False) == "Key: *******"
    assert "hunter2" not in repr(field)


def test_long_input_scrolls_to_keep_the_cursor_visible():
    shown = Input("Name", "abcdefghijklmnopqrst").display(12, focused=True)

    assert len(shown) <= 12
    assert shown.endswith("t|")


def test_art_is_centered_and_cut_to_the_available_rows():
    rows = art_rows("lobby", 80, 8)

    assert len(rows) == 8
    assert all(row.artwork and row.centered for row in rows)
    assert len({len(row.text) for row in rows}) == 1


@pytest.mark.parametrize(
    ("name", "width", "available"),
    [("lobby", 80, 4), ("lobby", 10, 20), ("marketmayhem", 80, 10)],
)
def test_art_is_dropped_when_it_does_not_fit(name, width, available):
    assert art_rows(name, width, available) == ()


def test_logo_stacks_its_two_words_on_narrow_terminals():
    wide = art_rows("marketmayhem", 200, 20)
    narrow = art_rows("marketmayhem", 80, 20)

    assert len(wide) == len(load_art("marketmayhem"))
    assert len(narrow) == 11
    assert narrow[5].text.strip() == ""
    assert max(len(row.text) for row in narrow) <= 80


class Window:
    encoding = "UTF-8"

    def __init__(self, height=24, width=80):
        self.shape = (height, width)
        self.writes = []
        self.refreshes = 0

    def keypad(self, flag):
        pass

    def timeout(self, milliseconds):
        pass

    def bkgdset(self, char, attr):
        pass

    def getmaxyx(self):
        return self.shape

    def erase(self):
        self.writes.clear()

    def refresh(self):
        self.refreshes += 1

    def addnstr(self, y, x, text, n, attr):
        self.writes.append((y, x, text[:n], attr))


@pytest.fixture
def make(monkeypatch):
    def build(*, colors=True, encoding="UTF-8", height=24, width=80):
        monkeypatch.setattr(curses, "set_escdelay", lambda milliseconds: None)
        monkeypatch.setattr(curses, "curs_set", lambda visibility: None)
        monkeypatch.setattr(curses, "has_colors", lambda: colors)
        monkeypatch.setattr(curses, "COLORS", 256, raising=False)
        monkeypatch.setattr(curses, "COLOR_PAIRS", 256, raising=False)
        monkeypatch.setattr(curses, "init_pair", lambda *args: None)
        monkeypatch.setattr(curses, "color_pair", lambda pair: pair << 8)
        window = Window(height, width)
        window.encoding = encoding
        return Terminal(window)

    return build


@pytest.mark.parametrize(
    ("colors", "encoding", "phosphor", "amber", "block_art"),
    [
        (True, "UTF-8", 1 << 8, 2 << 8, True),
        (True, "latin-1", 1 << 8, 2 << 8, False),
        (False, "UTF-8", 0, 0, False),
    ],
)
def test_palette_and_block_art_depend_on_the_terminal(
    make, colors, encoding, phosphor, amber, block_art
):
    terminal = make(colors=colors, encoding=encoding)

    assert (terminal.phosphor, terminal.amber, terminal.block_art) == (phosphor, amber, block_art)


def test_rows_are_written_left_aligned_centered_and_truncated(make):
    terminal = make()
    terminal.write(0, Row("hello", curses.A_BOLD), 80)
    terminal.write(1, Row("hi", centered=True), 11)
    terminal.write(2, Row("x" * 100), 10)
    terminal.write(3, Row("é"), 80)
    terminal.write(4, Row(""), 80)

    assert terminal.window.writes == [
        (0, 0, "hello", curses.A_BOLD | terminal.phosphor),
        (1, 4, "hi", terminal.phosphor),
        (2, 0, "x" * 9, terminal.phosphor),
        (3, 0, "?", terminal.phosphor),
    ]


def test_artwork_uses_blocks_only_when_the_terminal_can_show_them(make):
    art = Row("█▒░ " * 4, artwork=True)
    fancy, plain = make(), make(encoding="latin-1")
    fancy.write(0, art, 80)
    plain.write(0, art, 80)

    assert fancy.window.writes[0][2] == art.text
    assert plain.window.writes[0][2] == "#:. " * 4


def test_draw_places_rows_notice_and_footer(make):
    terminal = make(height=10)
    terminal.draw(View((Row("a"), Row("b")), "note", "foot"))

    assert terminal.window.writes == [
        (0, 0, "a", terminal.phosphor),
        (1, 0, "b", terminal.phosphor),
        (8, 0, "note", curses.A_BOLD | terminal.amber),
        (9, 0, "foot", curses.A_DIM | terminal.phosphor),
    ]


def test_draw_skips_unchanged_frames_but_follows_resizes(make):
    terminal = make()
    view = View((Row("a"),))
    terminal.draw(view)
    terminal.draw(view)
    assert terminal.window.refreshes == 1

    terminal.window.shape = (30, 100)
    terminal.draw(view)
    assert terminal.window.refreshes == 2


@pytest.mark.parametrize(
    ("height", "width", "expected"),
    [(2, 80, [(0, 0, "Resize terminal")]), (0, 80, []), (24, 1, [])],
)
def test_draw_survives_tiny_terminals(make, height, width, expected):
    terminal = make(height=height, width=width)
    terminal.draw(View((Row("a"),), "note", "foot"))

    assert [write[:3] for write in terminal.window.writes] == expected
