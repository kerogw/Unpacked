"""Read-only access to a Discord data package, either the ZIP itself or an extracted folder.

The ZIP is only ever opened for reading. Paths are matched case-insensitively
because older packages used lowercase folder names (account/, messages/, ...),
and a package that was re-zipped inside an extra top-level folder is also handled.

Packages exported in another Discord language can have translated top-level folder
names (a French package has ``Compte/`` instead of ``Account/``). Those folders are
recognised by what they contain and exposed under the English names the rest of the
app expects; ``Package.renamed`` lists what was mapped.
"""
from __future__ import annotations

import io
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

KNOWN_TOP = {"account", "activities", "activity", "ads", "messages", "servers",
             "support_tickets", "programs", "readme.txt"}

# what each top-level folder contains, to recognise it under a translated name
# (matched against the path below the folder, lower-case)
SIGNATURES = [
    ("Messages", re.compile(r"^c?\d{5,}/(channel\.json|messages\.(json|csv))$")),
    ("Account", re.compile(r"^user\.json$")),
    ("Servers", re.compile(r"^\d{5,}/guild\.json$")),
    ("Activity", re.compile(r"^[^/]+/events-[^/]*\.json$")),
    ("Activities", re.compile(r"^activities_\d+/")),
    ("Ads", re.compile(r"^(traits|quests_user_status)\.json$")),
]


def canonical_tops(paths: list[str]) -> dict[str, str]:
    """{translated top folder: English name} for folders recognised by their contents."""
    present = {p.split("/")[0].lower() for p in paths if "/" in p}
    found: dict[str, str] = {}
    for path in paths:
        if "/" not in path:
            continue
        top, rest = path.split("/", 1)
        if top.lower() in KNOWN_TOP or top in found:
            continue
        rest = rest.lower()
        for name, rx in SIGNATURES:
            if name.lower() not in present and name not in found.values() and rx.search(rest):
                found[top] = name
                break
    return found


@dataclass
class Entry:
    path: str          # path relative to the package root, '/' separated, original case
    size: int          # uncompressed bytes
    packed: int        # compressed bytes (== size for folders on disk)


class Package:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self.is_zip = self.path.is_file()
        self._zip: zipfile.ZipFile | None = None
        entries: list[Entry] = []
        if self.is_zip:
            self._zip = zipfile.ZipFile(self.path, "r")
            raw = [(i.filename, i.file_size, i.compress_size) for i in self._zip.infolist()
                   if not i.is_dir()]
            prefix = self._detect_prefix([r[0] for r in raw])
            self.prefix = prefix
            for name, size, packed in raw:
                if prefix and not name.startswith(prefix):
                    continue
                entries.append(Entry(name[len(prefix):], size, packed))
            # keep zip-internal name lookups working
            self._real = {e.path: prefix + e.path for e in entries}
        elif self.path.is_dir():
            self.prefix = ""
            base = self.path
            files = []
            for root, _dirs, names in os.walk(base):
                for n in names:
                    full = Path(root) / n
                    files.append(full.relative_to(base).as_posix())
            prefix = self._detect_prefix(files)
            self.prefix = prefix
            for rel in files:
                if prefix and not rel.startswith(prefix):
                    continue
                size = (base / rel).stat().st_size
                entries.append(Entry(rel[len(prefix):], size, size))
            self._real = {e.path: prefix + e.path for e in entries}
        else:
            raise FileNotFoundError(f"Package not found: {self.path}")
        # translated folder names -> the English ones (zip-internal names stay in _real)
        self.renamed = canonical_tops([e.path for e in entries])
        if self.renamed:
            real = {}
            for e in entries:
                old = e.path
                top = old.split("/", 1)[0]
                if top in self.renamed and "/" in old:
                    e.path = self.renamed[top] + old[len(top):]
                real[e.path] = self._real[old]
            self._real = real
        self.entries = entries
        self._lower = {e.path.lower(): e for e in entries}

    @staticmethod
    def _detect_prefix(names: list[str]) -> str:
        """Return '' or 'Something/' if every known top folder lives one level down."""
        tops = {n.split("/")[0].lower() for n in names if n}
        if tops & KNOWN_TOP:
            return ""
        seconds = {}
        for n in names:
            parts = n.split("/")
            if len(parts) >= 3 and parts[1].lower() in KNOWN_TOP:
                seconds.setdefault(parts[0] + "/", 0)
                seconds[parts[0] + "/"] += 1
        if seconds:
            return max(seconds.items(), key=lambda kv: kv[1])[0]
        return ""

    # ---- lookup -------------------------------------------------------------
    def get(self, relpath: str) -> Entry | None:
        return self._lower.get(relpath.lower())

    def exists(self, relpath: str) -> bool:
        return relpath.lower() in self._lower

    def under(self, folder: str) -> list[Entry]:
        f = folder.lower().rstrip("/") + "/"
        return [e for e in self.entries if e.path.lower().startswith(f)]

    def top_folders(self) -> list[str]:
        tops = {}
        for e in self.entries:
            top = e.path.split("/")[0] if "/" in e.path else e.path
            tops.setdefault(top, True)
        return list(tops)

    # ---- reading ------------------------------------------------------------
    def open(self, relpath: str):
        """Binary, buffered, streaming file object."""
        e = self.get(relpath)
        if e is None:
            raise FileNotFoundError(relpath)
        real = self._real[e.path]
        if self._zip is not None:
            return io.BufferedReader(self._zip.open(real, "r"), buffer_size=1 << 22)
        return open(self.path / real, "rb", buffering=1 << 22)

    def read(self, relpath: str) -> bytes:
        with self.open(relpath) as f:
            return f.read()

    def read_text(self, relpath: str) -> str:
        data = self.read(relpath)
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            # Discord's README.txt is cp1252 (curly quotes), not UTF-8.
            return data.decode("cp1252", errors="replace")

    def close(self):
        if self._zip is not None:
            self._zip.close()

    def signature(self) -> dict:
        st = self.path.stat()
        size = st.st_size if self.is_zip else sum(e.size for e in self.entries)
        return {"path": str(self.path.resolve()), "size": size, "mtime": int(st.st_mtime),
                "is_zip": self.is_zip}


def looks_like_package(path: Path) -> bool:
    try:
        if path.is_dir():
            return (path / "Messages").exists() or (path / "messages").exists() or (path / "Account").exists()
        with zipfile.ZipFile(path) as z:
            names = [n.lower() for n in z.namelist()[:20000]]
        return any(n.endswith("messages/index.json") or n.endswith("account/user.json") for n in names) or \
            any(n.endswith("/channel.json") for n in names) and any(re.fullmatch(r"([^/]+/)?[^/]+/user\.json", n) for n in names)
    except Exception:
        return False


def find_packages(search_dirs: list[Path]) -> list[Path]:
    found = []
    for d in search_dirs:
        if not d.is_dir():
            continue
        for p in d.glob("*.zip"):
            if looks_like_package(p):
                found.append(p)
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found
