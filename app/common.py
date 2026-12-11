"""Shared paths and small helpers used by both the ingest and the server."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "Unpacked"
REPO_URL = "https://github.com/kerogw/unpacked"
# Bump only when the database layout changes in a way older databases can't serve. An app update
# that keeps the layout doesn't force a re-import.
DB_SCHEMA = 1

ROOT = Path(__file__).resolve().parent.parent
# DDV_DATA_DIR lets tests use another folder; normally everything lives in data/ next to the program.
DATA_DIR = Path(os.environ["DDV_DATA_DIR"]) if os.environ.get("DDV_DATA_DIR") else ROOT / "data"
DB_PATH = DATA_DIR / "discord.db"
BUILD_PATH = DATA_DIR / "discord.db.building"
CONFIG_PATH = DATA_DIR / "config.json"
STATIC_DIR = ROOT / "static"

DISCORD_EPOCH_MS = 1420070400000
DEMO_NAME = "unpacked-demo-package.zip"


def ro_uri(path: Path) -> str:
    """Read-only SQLite URI. as_uri() escapes '#', '%' and spaces, which a plain 'file:' string would not."""
    return path.resolve().as_uri() + "?mode=ro"


def db_schema(meta: dict) -> int:
    """Layout version of a database from its meta table. 1.1.x databases predate the key and are layout 1."""
    try:
        return int(meta["db_schema"])
    except (KeyError, TypeError, ValueError):
        return 1 if str(meta.get("app_version") or "").startswith("1.1.") else 0


def synced_folder(path: Path) -> str | None:
    """Name of the cloud-sync service whose folder holds `path` (OneDrive, Dropbox, ...), else None.

    The imported database is a full copy of your messages; inside a synced folder it would be uploaded.
    """
    try:
        p = path.resolve()
    except OSError:
        p = path
    roots = []
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(var):
            roots.append(("OneDrive", Path(os.environ[var])))
    for root_name, root in roots:
        try:
            if p == root.resolve() or root.resolve() in p.parents:
                return root_name
        except OSError:
            pass
    # folder names on Windows, plus macOS's ~/Library/CloudStorage/<Service>-<account> and iCloud's Mobile Documents
    for part in p.parts:
        low = part.lower()
        if low.startswith("onedrive"):
            return "OneDrive"
        if low.startswith("dropbox"):
            return "Dropbox"
        if low.startswith("googledrive") or low in ("google drive", "my drive"):
            return "Google Drive"
        if low in ("icloud drive", "iclouddrive", "mobile documents", "com~apple~clouddocs"):
            return "iCloud Drive"
    return None

# Activity folders in a fixed order, with stable ids used in the database.
ACTIVITY_SOURCES = [
    (1, "analytics", "Analytics"),
    (2, "modelling", "Modelling"),
    (3, "reporting", "Reporting"),
    (4, "tns", "Trust & Safety"),
]


def utf8_console() -> None:
    """Make print() safe for emoji/server names on the Windows console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def snowflake_ms(value) -> int | None:
    try:
        return (int(value) >> 22) + DISCORD_EPOCH_MS
    except (TypeError, ValueError):
        return None


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


_fromiso = datetime.fromisoformat


def parse_time_ms(value) -> int | None:
    """Parse the many timestamp spellings found in Discord packages to UTC epoch ms.

    Handles: '2021-01-02T03:04:05Z', '"2021-01-02T03:04:05.123Z"' (double-encoded),
    '2021-01-02 03:04:05' (assumed UTC), '2020-05-01 12:34:56.789000+00:00',
    '2021-01-02 03:04:06.789 UTC', 'null', numbers (epoch s or ms).
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return int(v if v > 1e11 else v * 1000)
    if not isinstance(value, str):
        return None
    s = value.strip().strip('"').strip()
    if not s or s == "null" or s == "None":
        return None
    if s.endswith(" UTC"):
        s = s[:-4]
    if s[-1:] in ("Z", "z"):
        s = s[:-1] + "+00:00"  # fromisoformat reads "Z" only from Python 3.11 on
    try:
        d = _fromiso(s)
    except ValueError:
        # fromisoformat rejects some fraction widths on older Pythons; trim them.
        try:
            if "." in s:
                head, _, tail = s.partition(".")
                digits = "".join(ch for ch in tail if ch.isdigit())
                rest = tail[len(digits):]
                d = _fromiso(f"{head}.{(digits + '000000')[:6]}{rest}")
            else:
                return None
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)
