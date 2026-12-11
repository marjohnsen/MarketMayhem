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

Trades are signed integer changes to a player's position. Accepted orders
are applied together on the next tick. Trades outside a running game or
above the leverage limit of 10 in either direction are rejected.
