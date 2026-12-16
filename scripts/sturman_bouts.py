"""Backward-compatible launcher. Prefer `uv run maze-sturman-bouts`."""

from maze.cli.sturman_bouts import main

if __name__ == "__main__":
    raise SystemExit(main())
