"""Where OpenView Chess finds its own files and keeps the user's data.

App files (engine, assets) live next to the program and are read-only once
installed in Program Files. User data (repertoires, imported books, progress)
goes to a per-user folder so the app never needs to write to its install dir.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "OpenView Chess"


def app_dir() -> Path:
    """Folder holding the app's bundled files (works from source and frozen)."""
    if getattr(sys, "frozen", False):  # packaged with PyInstaller
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def stockfish_path() -> Path:
    path = app_dir() / "engine" / "stockfish.exe"
    if not path.is_file():
        raise FileNotFoundError(f"Stockfish not found at {path}. Run setup.bat to download it.")
    return path


def user_data_dir() -> Path:
    """Per-user writable folder: C:/Users/<you>/AppData/Local/OpenView Chess once
    installed; the project's own userdata/ folder while running from source."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        path = Path(base) / APP_NAME
    else:
        path = app_dir() / "userdata"
    path.mkdir(parents=True, exist_ok=True)
    return path
