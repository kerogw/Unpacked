"""Make a clean ZIP of the program: a copy for a friend, or a release download.

    py -m app.share [DEST.zip]                                   program only
    py -m app.share --release python-3.12.x-embed-amd64.zip      dist/ release for Windows, with Python inside

Only program files go in, picked from an allow-list: never data/ (your imported messages,
names and settings), .venv or caches. A copy made from a release keeps its bundled Python
(the runtime/ folder), so your friend doesn't need to install anything either.
"""
from __future__ import annotations

import hashlib
import os
import sys
import time
import zipfile
from pathlib import Path

from . import __version__
from .common import APP_NAME, ROOT

TOP_FILES = [".gitignore", ".gitattributes", "START HERE.txt", "start.bat", "start.command", "start.sh",
             "README.md", "CHANGELOG.md", "SECURITY.md", "SCHEMA.md", "LICENSE", "requirements.txt"]
TREES = {"app": {".py"}, "static": {".html", ".css", ".js", ".svg", ".png", ".ico", ".woff2"}}
NEVER = {"data", ".venv", "__pycache__", ".git", "dist"}
EXECUTABLE = {"start.command", "start.sh"}
# repository-only files: tests, screenshots and GitHub settings (not in copies for friends)
REPO_TREES = {"tests": {".py"}, "docs": {".png", ".md"}, ".github": {".md", ".yml"}}
RUNTIME = "runtime"


def default_name(suffix: str = "") -> str:
    return f"{APP_NAME}-{__version__}{suffix}.zip"


def _tree(top: str, exts: set[str] | None) -> list[Path]:
    out = []
    base = ROOT / top
    if not base.is_dir():
        return out
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(ROOT)
        if p.is_file() and (exts is None or p.suffix.lower() in exts) and not NEVER.intersection(rel.parts):
            out.append(p)
    return out


def share_files() -> list[Path]:
    """The program, as given to a friend (no data, no tests)."""
    files = [ROOT / f for f in TOP_FILES if (ROOT / f).is_file()]
    for top, exts in TREES.items():
        files += _tree(top, exts)
    for p in files:  # belt and braces
        rel = p.relative_to(ROOT)
        assert not NEVER.intersection(rel.parts), rel
    return files


def repo_files() -> list[Path]:
    """Everything that belongs in the git repository: the program plus tests, docs and GitHub settings."""
    files = share_files()
    for top, exts in REPO_TREES.items():
        files += _tree(top, exts)
    return files


def runtime_files(root: Path = ROOT) -> list[Path]:
    """A bundled Python in runtime/ (only in release downloads; never in git)."""
    return _tree(RUNTIME, None) if (root / RUNTIME / "python.exe").is_file() else []


def _info(arc: str, path: Path) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo.from_file(path, arc)
    # ZIP times are local clock times: use midnight UTC of today, so a download never hints at the time zone
    # (or working hours) of whoever built it
    zi.date_time = time.gmtime()[:3] + (0, 0, 0)
    mode = 0o755 if path.name in EXECUTABLE else 0o644
    zi.external_attr = (0o100000 | mode) << 16  # regular file; keep start scripts executable on Mac/Linux
    zi.compress_type = zipfile.ZIP_DEFLATED
    return zi


def write_share(fileobj, extra: dict[str, Path] | None = None, include_runtime: bool = True) -> int:
    """Write the program ZIP to an open binary file; returns the number of files."""
    files = share_files() + (runtime_files() if include_runtime else [])
    with zipfile.ZipFile(fileobj, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            with open(p, "rb") as f:
                z.writestr(_info(f"{APP_NAME}/{rel}", p), f.read())
        for arc, p in (extra or {}).items():
            with open(p, "rb") as f:
                z.writestr(_info(f"{APP_NAME}/{arc}", p), f.read())
    return len(files) + len(extra or {})


def build_share(dest: Path) -> dict:
    dest = Path(dest).resolve()
    if ROOT.resolve() in dest.parents and dest.parent.name in NEVER - {"dist"}:
        raise ValueError("Save the copy outside the program's data folder.")
    tmp = dest.with_name(dest.name + ".part")
    with open(tmp, "wb") as f:
        n = write_share(f)
    os.replace(tmp, dest)
    return {"files": n, "bytes": dest.stat().st_size, "path": str(dest)}


def build_release(embed_zip: Path, out_dir: Path | None = None) -> dict:
    """dist/Unpacked-x.y.z-windows.zip with the official embeddable Python in runtime/, plus a source-only
    ZIP and SHA256SUMS.txt. The embeddable ZIP comes from python.org; nothing else is added."""
    import tempfile
    out_dir = Path(out_dir or ROOT / "dist")
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(embed_zip) as z:
        names = z.namelist()
        pth = next((n for n in names if n.endswith("._pth")), None)
        if "python.exe" not in names or not pth:
            raise ValueError(f"{embed_zip} is not a Python embeddable package (python.exe and a ._pth file expected).")
        with tempfile.TemporaryDirectory() as td:
            rt = Path(td) / RUNTIME
            z.extractall(rt)
            # let the bundled Python find the program one folder up (app/), as "python -m app.server" needs
            p = rt / pth
            lines = p.read_text(encoding="utf-8").splitlines()
            if ".." not in lines:
                lines.insert(2, "..")
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            extra = {f"{RUNTIME}/{q.relative_to(rt).as_posix()}": q for q in sorted(rt.rglob("*")) if q.is_file()}
            win = out_dir / default_name("-windows")
            with open(win.with_name(win.name + ".part"), "wb") as f:
                n_win = write_share(f, extra=extra, include_runtime=False)
            os.replace(win.with_name(win.name + ".part"), win)
    src = out_dir / default_name("-source")
    with open(src.with_name(src.name + ".part"), "wb") as f:
        n_src = write_share(f, include_runtime=False)
    os.replace(src.with_name(src.name + ".part"), src)
    sums = []
    for p in (win, src):
        sums.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}")
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")  # LF, so sha256sum -c works on Mac/Linux
    return {"windows": str(win), "windows_files": n_win, "source": str(src), "source_files": n_src,
            "sha256": sums}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--release"]:
        if len(argv) < 2:
            print("  usage: py -m app.share --release python-3.x.y-embed-amd64.zip")
            return 2
        info = build_release(Path(argv[1]))
        print(f"  Windows download: {info['windows']} ({info['windows_files']} files)")
        print(f"  Source download : {info['source']} ({info['source_files']} files)")
        for line in info["sha256"]:
            print("  " + line)
        return 0
    dest = Path(argv[0]) if argv else ROOT.parent / default_name()
    info = build_share(dest)
    print(f"  Saved {info['path']} ({info['files']} files, {info['bytes'] / 1024:.0f} KB). It contains no personal data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
