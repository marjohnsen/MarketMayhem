# MarketMayhem
Submitted as a final project for CS50X: https://cs50.harvard.edu/x/2025/project/

## Run the server locally

From `server/`, use Python 3.13:

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export ADMIN_KEY='<choose a private admin key>'
python run.py
```

In another shell, set the same `ADMIN_KEY` and run `bash queries.sh start` from
`server/` to create a game, join, and start it. The script requires `curl` and
`jq` and prints the game and player keys for its `price`, `trade`, and `score`
commands. Keep both the admin key and player key private.

Run one server process (threads are fine), not multiple workers or replicas.
Live games are in memory: restarting the server ends them, and old game keys
no longer work even though SQLite retains the lobby records.

The scoreboard returns a `players` object keyed by public aliases and a
separate `price` object. Its price and portfolio series start at tick zero
and include only completed ticks. Private player keys are never included.
The `price` object also carries a `volume` series, aligned with `series`: the
total units bought and sold by all players at each tick (zero at tick zero).

Trades are signed integer changes to a player's position. Accepted orders
are applied together on the next tick. Trades outside a running game or
above the leverage limit of 10 in either direction are rejected.

## Play in the terminal

With the server running, use Python 3.13 on macOS or Linux. From the repository
root, in a separate terminal:

```sh
python3.13 -m venv client/.venv
source client/.venv/bin/activate
python -m pip install -r client/requirements.txt
python client/main.py
```

Choose **Host Game** and enter the server address, the server's `ADMIN_KEY`,
and the game settings. Share the server address and game key, not the admin
key. Players choose **Join Game** and enter that address, game key, and a
public alias. Start the game from the host lobby once a player has joined.
To trade as well as host, join as a player in another terminal.

`http://127.0.0.1:5000` is the default for terminals on the server machine.
Players on other machines need the reachable address of a server listening
on their network; they cannot use the host's loopback address.

| Key | Action |
| --- | --- |
| Arrows or `j` / `k` | Move through menus and form fields |
| Enter | Select a menu item or submit a form; on a form field, start editing |
| `i`, Esc, Ctrl-U | On a form field: start editing, stop editing, or clear it |
| Enter, `X` | Start from the host lobby; `X` opens the stop confirmation |
| `B` / `S`, `E` | Buy or sell, or change the order size |
| Tab during the match | Open or close live standings |
| F1, Esc | Show controls or go back |
| Ctrl-C | Exit the client without stopping a game |

The client uses a green-on-black CRT palette and the original block-art
headers. Small terminals fall back to text headings. The final standings open
automatically when the game ends or the host stops it.

During a match two charts are stacked and update even when no key is pressed:

- **Latest 30 ticks:** a continuous price chart that slides forward every tick.
  It never restarts.
- **30-tick OHLCV:** one candle for each finished 30-tick interval, added when
  the tick count reaches a multiple of 30 (ticks 1-30, 31-60, and so on). A
  candle opens at the previous candle's close. `#` is a candle that closed up,
  `:` one that closed down, and `|` the high-low range. A bar underneath shows
  the total volume traded by all players in that interval, and the line above
  the chart gives the latest candle's open, high, low, close and volume.

On a short terminal the candle chart shrinks to that one-line readout, and when
there is no room to plot at all the client switches to a compact price display.
If the server predates trading volume, the candles are drawn without volume.

Run the client tests from `client/` with `python -m unittest discover tests`.
