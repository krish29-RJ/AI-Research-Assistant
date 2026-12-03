"""Local application-data paths shared by the backend and research tools."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIRECTORY_NAME = "AI Research Assistant"
# PyInstaller one-folder builds place bundled data in sys._MEIPASS (normally
# the bundle's _internal directory). Development keeps the repository root.
def get_project_root() -> Path:
    """Locate bundled read-only resources or the development checkout."""
    if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = get_project_root()


def restrict_private_permissions(path: Path, *, is_dir: bool = False) -> None:
    """Limit POSIX access on local user data directories and private files."""
    if os.name == "nt":
        return
    try:
        path.chmod(0o700 if is_dir else 0o600)
    except OSError:
        pass


def get_data_dir(*, create: bool = True) -> Path:
    """Resolve writable local data storage for development or packaged builds."""
    override = os.getenv("AI_RESEARCH_ASSISTANT_DATA_DIR")
    if override:
        path = Path(override).expanduser().resolve()
    elif getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        path = base / APP_DIRECTORY_NAME
    else:
        path = PROJECT_ROOT / "data"

    path = path.expanduser().resolve()
    if create:
        path.mkdir(parents=True, exist_ok=True)
        restrict_private_permissions(path, is_dir=True)
    return path


def get_data_path(*parts: str, create_parent: bool = True) -> Path:
    """Resolve a file path under the local application-data directory."""
    path = get_data_dir(create=create_parent).joinpath(*parts)
    if create_parent:
        path.parent.mkdir(parents=True, exist_ok=True)
        restrict_private_permissions(path.parent, is_dir=True)
    return path


def get_log_dir(*, create: bool = True) -> Path:
    """Resolve the per-user backend log directory."""
    path = get_data_dir(create=create) / "logs"
    if create:
        path.mkdir(parents=True, exist_ok=True)
        restrict_private_permissions(path, is_dir=True)
    return path
