"""Shared fixtures: one demo package and one imported database per test run."""
import contextlib
import io
import os
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

from tests import TMP

from app.common import DB_PATH, ROOT, ro_uri

_demo: Path | None = None
_lock = threading.Lock()


def demo_zip() -> Path:
    global _demo
    with _lock:
        if _demo is None:
            from app.demo import write_demo
            _demo = Path(TMP) / "demo" / "demo-package.zip"
            write_demo(_demo)
        return _demo


def demo_db() -> Path:
    """Import the demo package once (in this process, like the console importer would)."""
    if not DB_PATH.exists():
        from app import ingest
        with contextlib.redirect_stdout(io.StringIO()):
            ingest.build(demo_zip())
    return DB_PATH


def query(sql, args=()):
    con = sqlite3.connect(ro_uri(demo_db()), uri=True)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def run_ingest(package: Path, data_dir: Path) -> subprocess.CompletedProcess:
    """The importer in a child process with its own data folder."""
    env = dict(os.environ, DDV_DATA_DIR=str(data_dir), PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "app.ingest", str(package), "--force"], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=600)
