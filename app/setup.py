"""Setup in the browser: find a data package, import it, and manage the imported copy.

The import runs as a child process (``python -m app.ingest``), the same importer the console
uses, and the server reads its ``@progress`` lines. While an import runs, or while the
imported data is being deleted, the server opens no database connections: Windows can't
replace or delete a file that another handle still has open.

The package is only ever read. Everything written goes to the data folder.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable

from . import __version__
from .common import (APP_NAME, BUILD_PATH, CONFIG_PATH, DATA_DIR, DB_PATH, DB_SCHEMA, DEMO_NAME, REPO_URL, ROOT,
                     db_schema, load_config, ro_uri, synced_folder)
from .pkgreader import find_packages, looks_like_package

NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: the import gets no console of its own
DEMO_DIR = DATA_DIR / "demo"
KEEP = {"server.lock", "server.json"}  # files in the data folder that "delete imported data" leaves alone

on_data_changed: Callable[[], None] = lambda: None  # the server resets its caches here


class SetupError(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# finding packages
# ---------------------------------------------------------------------------------------------
def search_dirs() -> list[Path]:
    """Where people usually save the package, including OneDrive-redirected folders."""
    home = Path.home()
    dirs = [home / "Desktop", home / "Downloads", home / "Documents", ROOT.parent]
    dirs += sorted(home.glob("OneDrive*/Desktop")) + sorted(home.glob("OneDrive*/Documents"))
    out, seen = [], set()
    for d in dirs:
        try:
            key = d.resolve()
        except OSError:
            continue
        if key not in seen and d.is_dir():
            seen.add(key)
            out.append(d)
    return out


def nice_folder(p: Path) -> str:
    try:
        rel = p.relative_to(Path.home())
    except ValueError:
        return str(p)
    return "your home folder" if str(rel) == "." else str(rel)


def describe(path: Path) -> dict:
    path = path.resolve()
    st = path.stat()
    demo = DEMO_DIR.resolve() in path.parents
    return {"path": str(path), "name": path.name, "folder": "made up by Unpacked" if demo else nice_folder(path.parent),
            "is_zip": path.is_file(), "size": st.st_size if path.is_file() else None, "mtime": int(st.st_mtime * 1000),
            "demo": demo}


def _unzipped_in(d: Path) -> list[Path]:
    out = []
    try:
        subs = [s for s in d.iterdir() if s.is_dir()]
    except OSError:
        return out
    for s in subs:
        if (s / "Messages" / "index.json").exists() or (s / "Account" / "user.json").exists() \
                or (s / "messages" / "index.json").exists():
            out.append(s)
    return out


def scan_packages(extra: Path | None = None) -> list[dict]:
    """Packages on the Desktop, in Downloads etc., plus the one imported last; newest first."""
    found: dict[str, dict] = {}
    dirs = search_dirs() + ([extra] if extra else [])
    for p in find_packages(dirs) + [u for d in dirs for u in _unzipped_in(d)]:
        try:
            found.setdefault(str(p.resolve()), describe(p))
        except OSError:
            pass
    last = load_config().get("package_path")
    if last and Path(last).exists() and str(Path(last).resolve()) not in found:
        d = describe(Path(last))
        if not d["demo"]:
            found[d["path"]] = d
    return sorted(found.values(), key=lambda d: d["mtime"], reverse=True)


def clean_path(text: str) -> Path:
    """A path typed or pasted by the user ("Copy as path" adds quotes)."""
    s = (text or "").strip().strip('"').strip("'").strip()
    if not s:
        raise SetupError("Paste the path of your package first.")
    if len(s) > 1000 or "\x00" in s:
        raise SetupError("That doesn't look like a path.")
    return Path(os.path.expandvars(s)).expanduser()


def inspect(text: str) -> dict:
    """What a pasted path is: a package, a folder with packages in it, or neither."""
    p = clean_path(text)
    if not p.exists():
        raise SetupError(f"Nothing found at {p}. Check the path and try again.")
    if looks_like_package(p):
        return {"package": describe(p), "space": space_for(p)}
    if p.is_dir():
        pkgs = [describe(x) for x in find_packages([p]) + _unzipped_in(p)]
        if pkgs:
            return {"found": pkgs}
        raise SetupError("No Discord data package in that folder. A package is a ZIP named like package.zip "
                         "with folders such as Messages and Account inside.")
    raise SetupError("That file isn't a Discord data package. It should be the ZIP Discord e-mailed you "
                     "(usually package.zip), or the folder you unzipped it to.")


# ---------------------------------------------------------------------------------------------
# space and cloud folders
# ---------------------------------------------------------------------------------------------
def unpacked_size(p: Path) -> int:
    if p.is_file():
        try:
            with zipfile.ZipFile(p) as z:
                return sum(i.file_size for i in z.infolist())
        except (OSError, zipfile.BadZipFile):
            return p.stat().st_size * 8
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def space_for(p: Path) -> dict:
    """Disk space an import of `p` needs (the database is about a fifth of the unpacked package)."""
    need = int(unpacked_size(p) * 0.3) + 50 * 1024 * 1024
    target = DATA_DIR if DATA_DIR.exists() else DATA_DIR.parent
    try:
        free = shutil.disk_usage(target).free
    except OSError:
        free = None
    # the old database is replaced at the end, so its space counts as available
    old = DB_PATH.stat().st_size if DB_PATH.exists() else 0
    return {"need": need, "free": free, "ok": free is None or free + old >= need}


# ---------------------------------------------------------------------------------------------
# the imported database
# ---------------------------------------------------------------------------------------------
_db_state: dict | None = None
_state_lock = threading.Lock()


def db_state() -> dict:
    """Is there an imported database the viewer can serve? Cached until the data changes."""
    global _db_state
    with _state_lock:
        if _db_state is not None:
            return _db_state
        st = {"state": "none"}
        if DB_PATH.exists():
            try:
                con = sqlite3.connect(ro_uri(DB_PATH), uri=True)
                try:
                    meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
                finally:
                    con.close()
                pkg = json.loads(meta.get("package") or "{}")
                schema = db_schema(meta)
                demo = DEMO_DIR.resolve() in Path(pkg.get("path") or ".").resolve().parents
                st = {"state": "ready" if schema == DB_SCHEMA else "outdated", "schema": schema,
                      "package_name": meta.get("package_name") or "", "package_path": pkg.get("path"),
                      "messages": int(meta.get("messages") or 0), "events": int(meta.get("events") or 0),
                      "ingested_at": int(meta.get("ingested_at") or 0), "app_version": meta.get("app_version"),
                      "demo": demo, "bytes": DB_PATH.stat().st_size}
            except Exception as e:  # unreadable or half-written file
                st = {"state": "broken", "error": f"{type(e).__name__}: {e}"}
        _db_state = st
        return st


def data_changed():
    global _db_state
    with _state_lock:
        _db_state = None
    on_data_changed()


# ---------------------------------------------------------------------------------------------
# the import job
# ---------------------------------------------------------------------------------------------
class ImportJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.state: dict = {"running": False}
        self.log: list[str] = []
        self.maintenance = False  # deleting data: keep the database closed

    def busy(self) -> bool:
        return self.maintenance or bool(self.state.get("running"))

    def snapshot(self) -> dict:
        with self.lock:
            return {**self.state, "log": self.log[-250:]}

    def start(self, path: Path, demo: bool = False) -> dict:
        with self.lock:
            if self.state.get("running"):
                raise SetupError("An import is already running.")
            if self.maintenance:
                raise SetupError("Please wait a moment and try again.")
            if not looks_like_package(path):
                raise SetupError(f"{path.name} isn't a Discord data package.")
            space = space_for(path)
            if not space["ok"]:
                raise SetupError(f"Not enough free disk space: the import needs about {fmt_bytes(space['need'])}, "
                                 f"and only {fmt_bytes(space['free'])} is free. Free up some space and try again.")
            self.log = [f"Importing {path}"]
            self.state = {"running": True, "frac": 0.0, "label": "Starting…", "extra": "", "eta": "",
                          "package": path.name, "demo": demo, "started_at": int(time.time() * 1000), "result": None}
            self.cancelled = False
        data_changed()  # the server drops its caches and stops opening the database
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, DDV_GUI="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-X", "utf8", "-u", "-m", "app.ingest", str(path), "--force"],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                env=env, creationflags=NO_WINDOW)
        except OSError as e:
            with self.lock:
                self.state.update(running=False, result="failed", message=f"Could not start the import: {e}")
            data_changed()
            raise SetupError(f"Could not start the import: {e}")
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return self.snapshot()

    def _read(self, proc: subprocess.Popen):
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("@progress\t"):
                parts = (line.split("\t") + ["", "", "", ""])[1:5]
                try:
                    frac = float(parts[0])
                except ValueError:
                    continue
                with self.lock:
                    self.state.update(frac=frac, label=parts[1].strip(), extra=parts[2].strip(), eta=parts[3].strip())
            else:
                with self.lock:
                    for part in line.split("\r"):
                        if part.strip():
                            self.log.append(part.rstrip())
                    del self.log[:-1000]
        rc = proc.wait()
        with self.lock:
            if self.cancelled:
                result, msg = "cancelled", "Import cancelled. Your earlier import, if any, is unchanged."
            elif rc == 0:
                result, msg = "ok", "Import finished."
            elif rc == 3:
                result, msg = "failed", f"The database is in use by another program. Close other copies of {APP_NAME} and try again."
            else:
                result, msg = "failed", "The import stopped with an error. Show the details to see why."
            self.state.update(running=False, result=result, message=msg, exit_code=rc, frac=1.0 if rc == 0 else self.state.get("frac", 0),
                              finished_at=int(time.time() * 1000))
            self.proc = None
        if result != "ok":
            for p in (BUILD_PATH, Path(str(BUILD_PATH) + "-journal")):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
        data_changed()

    def cancel(self):
        proc = self.proc
        if not proc:
            return
        self.cancelled = True
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    def delete_data(self) -> dict:
        with self.lock:
            if self.state.get("running"):
                raise SetupError("An import is running. Cancel it first.")
            self.maintenance = True
        data_changed()
        removed, failed = 0, []
        try:
            time.sleep(0.3)  # let requests that already started finish
            for p in sorted(DATA_DIR.rglob("*"), key=lambda x: len(x.parts), reverse=True) if DATA_DIR.exists() else []:
                if p.name in KEEP and p.parent == DATA_DIR:
                    continue
                for attempt in range(10):
                    try:
                        if p.is_dir():
                            p.rmdir()
                        else:
                            p.unlink()
                            removed += 1
                        break
                    except FileNotFoundError:
                        break
                    except OSError:
                        if attempt == 9:
                            failed.append(p.name)
                        time.sleep(0.3)
        finally:
            with self.lock:
                self.maintenance = False
                self.state = {"running": False}
                self.log = []
            data_changed()
        if failed:
            raise SetupError("Some files could not be deleted because another program has them open: "
                             + ", ".join(sorted(set(failed))[:5]))
        return {"ok": True, "removed": removed}


JOB = ImportJob()


def fmt_bytes(n) -> str:
    if n is None:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit in ("B", "KB") else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


# ---------------------------------------------------------------------------------------------
# what the setup page asks for
# ---------------------------------------------------------------------------------------------
def status() -> dict:
    job = JOB.snapshot()
    db = {"state": "busy"} if JOB.busy() else db_state()
    cloud = synced_folder(ROOT)
    return {
        "app": {"name": APP_NAME, "version": __version__, "repo": REPO_URL},
        "db": db,
        "ready": db.get("state") == "ready" and not JOB.busy(),
        "job": job,
        "cloud": cloud,
        "program_folder": str(ROOT),
        "data_folder": str(DATA_DIR),
        "platform": sys.platform,
    }


def start_demo() -> dict:
    from .demo import write_demo
    dest = DEMO_DIR / DEMO_NAME
    if not dest.exists():
        write_demo(dest)
    return JOB.start(dest.resolve(), demo=True)


def share_zip() -> tuple[str, bytes]:
    from .share import default_name, write_share
    buf = io.BytesIO()
    write_share(buf)
    return default_name(), buf.getvalue()


def config_package() -> str | None:
    return load_config().get("package_path") if CONFIG_PATH.exists() else None
