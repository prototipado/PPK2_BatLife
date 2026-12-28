from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Base directory for bundled/read-only resources.

    - Frozen (PyInstaller): directory containing the executable.
      External resources like SOC_profiles/, LICENSE, README.md are placed here.
    - Development: project root (the battlab_ppk2 package directory).
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    # core/paths.py -> core/ -> project root
    return Path(__file__).resolve().parents[1]


def soc_profiles_dir() -> Path:
    """Directory containing SOC profile CSV files."""
    return resource_dir() / "SOC_profiles"


def app_icon_path() -> Optional[Path]:
    """Return path to the application .ico file if present."""
    candidates = []
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS))
    candidates.append(resource_dir())
    for base in candidates:
        for name in ("battlab_battery_analytics.ico", "BattLab-PPK2.ico"):
            p = base / name
            if p.is_file():
                return p
    return None


def user_data_dir() -> Path:
    """Writable per-user data directory (never inside install folder)."""
    # Windows: Documents\BattLab-PPK2 ; others: ~/Documents/BattLab-PPK2
    docs = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents"
    if not docs.exists():
        # fallback (non-Windows or unusual config)
        docs = Path.home() / "Documents"
    d = docs / "BattLab-PPK2"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_user_data_dir() -> Path:
    d = user_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d
