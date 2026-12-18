"""Parse the subcommand and call the matching command."""

import sys

from steam_game_watcher.commands import (
    cmd_config,
    cmd_detect,
    cmd_doctor,
    cmd_games,
    cmd_list,
    cmd_set_defaults,
    cmd_sync,
)
from steam_game_watcher.watcher import cmd_watch

USAGE = """\
Usage: steam-game-watcher <command>

Commands:
  sync          Run a single sync and exit
  watch         Start the watcher (default)
  list          List tracked games
  set-defaults  Apply default launch options (requires Steam closed)
  games         Manage per-game overrides
  config        View or edit configuration
  detect        Re-detect launch options from installed tools
  doctor        Run diagnostics
  help          Show this help
"""


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "watch"

    if cmd in ("watch", ""):
        cmd_watch()
    elif cmd == "sync":
        cmd_sync()
    elif cmd == "list":
        cmd_list()
    elif cmd == "set-defaults":
        cmd_set_defaults()
    elif cmd == "games":
        cmd_games()
    elif cmd == "config":
        cmd_config()
    elif cmd == "detect":
        cmd_detect()
    elif cmd == "doctor":
        cmd_doctor()
    elif cmd in ("help", "-h", "--help"):
        print(USAGE)
    else:
        print(f"Unknown command: {cmd}\n", file=sys.stderr)
        print(USAGE, file=sys.stderr)
        sys.exit(1)
