"""Make a clean ZIP of the program to give to someone else.

Run with:  py -m app.share [DEST.zip]        (the launcher's "Make a copy to share" does this)

Only program files go in, picked from an allow-list: never data/ (your imported messages,
names and settings), .venv or caches.
"""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

from . import __version__
from .common import ROOT

TOP_FILES = [".gitignore", ".gitattributes", "START HERE.txt", "start.bat", "reingest.bat", "README.md", "SCHEMA.md", "LICENSE", "requirements.txt"]
TREES = {"app": {".py"}, "static": {".html", ".css", ".js", ".svg", ".png", ".ico", ".woff2"}}
NEVER = {"data", ".venv", "__pycache__", ".git"}


def default_name() -> str:
    return f"DiscordDataViewer-{__version__}.zip"


def share_files() -> list[Path]:
    files = [ROOT / f for f in TOP_FILES if (ROOT / f).is_file()]
    for top, exts in TREES.items():
        for p in sorted((ROOT / top).rglob("*")):
            rel = p.relative_to(ROOT)
            if p.is_file() and p.suffix.lower() in exts and not NEVER.intersection(rel.parts):
                files.append(p)
    for p in files:  # belt and braces
        rel = p.relative_to(ROOT)
        assert not NEVER.intersection(rel.parts), rel
    return files


def build_share(dest: Path) -> dict:
    dest = Path(dest).resolve()
    if ROOT.resolve() in dest.parents and dest.parent.name in NEVER:
        raise ValueError("Save the copy outside the program's data folder.")
    files = share_files()
    tmp = dest.with_name(dest.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(p, "DiscordDataViewer/" + p.relative_to(ROOT).as_posix())
    os.replace(tmp, dest)
    return {"files": len(files), "bytes": dest.stat().st_size, "path": str(dest)}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    dest = Path(argv[0]) if argv else ROOT.parent / default_name()
    info = build_share(dest)
    print(f"  Saved {info['path']} ({info['files']} files, {info['bytes'] / 1024:.0f} KB). It contains no personal data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
