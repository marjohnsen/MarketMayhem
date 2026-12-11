#!/bin/bash

set -euo pipefail

post() {
  curl --silent --show-error --fail-with-body "http://127.0.0.1:5000/$1" \
    -H "Content-Type: application/json" --data "$2"
}

case "${1:-}" in
  start)
    : "${ADMIN_KEY:?Set ADMIN_KEY to match the server}"
    payload=$(jq -nc --arg admin_key "$ADMIN_KEY" '{$admin_key, epochs: 60, timestep: 1}')
    game_key=$(post create_game "$payload" | jq -er '.game_key')
    payload=$(jq -nc --arg game_key "$game_key" '{$game_key, player_name: "testing"}')
    player_key=$(post join_game "$payload" | jq -er '.player_key')
    payload=$(jq -nc --arg admin_key "$ADMIN_KEY" --arg game_key "$game_key" \
      '{$admin_key, $game_key}')
    post start_game "$payload"
    printf 'Game key: %s\nPlayer key: %s\n' "$game_key" "$player_key"
    ;;
  price)
    payload=$(jq -nc --arg game_key "${2:?Game key required}" \
      --arg player_key "${3:?Player key required}" '{$game_key, $player_key}')
    post get_latest_price "$payload"
    ;;
  trade)
    payload=$(jq -nc --arg game_key "${2:?Game key required}" \
      --arg player_key "${3:?Player key required}" --argjson position "${4:?Position required}" \
      '{$game_key, $player_key, $position}')
    post trade "$payload"
    ;;
  score)
    payload=$(jq -nc --arg game_key "${2:?Game key required}" '{$game_key}')
    post get_scoreboard "$payload"
    ;;
  *)
    printf 'Usage: %s {start|price GAME_KEY PLAYER_KEY|trade GAME_KEY PLAYER_KEY POSITION|score GAME_KEY}\n' "$0" >&2
    exit 2
    ;;
esac
