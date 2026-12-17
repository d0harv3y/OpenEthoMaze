"""Backward-compatible launcher. Prefer `uv run maze-kpms-per-trial`."""

from maze.cli.kpms_per_trial import main

if __name__ == "__main__":
    raise SystemExit(main())
