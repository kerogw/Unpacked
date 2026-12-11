"""One-time ingest: stream a Discord data package into a local SQLite database.

Usage:
    py -m app.ingest [PACKAGE.zip | extracted-folder] [--force] [--if-needed] [--yes]

* The package is opened read-only and is never modified.
* Everything is written to data/discord.db.building and swapped into place only
  when the ingest has finished, so a failed or interrupted run never leaves a
  half-built database behind, and re-ingesting a newer package is clean.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .common import (ACTIVITY_SOURCES, APP_NAME, BUILD_PATH, DATA_DIR, DB_PATH, DB_SCHEMA, ROOT, db_schema,
                     load_config, parse_time_ms, ro_uri, save_config, snowflake_ms, utf8_console)
from .event_labels import describe
from .pkgreader import Package, find_packages
from .textstats import extract_urls, prune, tokens
from .tz import Clock, ZoneOffsets, build_spans, zone_rules

# Discord's README spells the opt-out folder "Modelling"; accept the US spelling too.
FOLDER_ALIASES = {"modeling": "modelling"}
BLOCK = 256           # raw event lines per compressed blob
BATCH = 50_000        # rows per executemany
FP_KEYS = ("ip", "city", "region_code", "country_code", "time_zone", "isp", "os", "os_version",
           "browser", "device", "device_model", "client_version", "release_channel")
NULLISH = {"", "null", "None", "none", "undefined"}
IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
             ".webp": "image/webp"}

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE package_files(path TEXT PRIMARY KEY, folder TEXT, size INTEGER, packed INTEGER, handled INTEGER);
CREATE TABLE docs(path TEXT PRIMARY KEY, kind TEXT, content TEXT);
CREATE TABLE media(path TEXT PRIMARY KEY, mime TEXT, data BLOB);
CREATE TABLE exports(path TEXT PRIMARY KEY, schema_name TEXT, section TEXT, description TEXT,
    schema_description TEXT, generated_at TEXT, record_count INTEGER, columns TEXT, records TEXT);
CREATE TABLE users(id TEXT PRIMARY KEY, username TEXT, global_name TEXT, display TEXT, rel_type TEXT,
    nickname TEXT, note TEXT, avatar TEXT, source TEXT);
CREATE TABLE guilds(key TEXT PRIMARY KEY, id TEXT, name TEXT, current INTEGER, owned INTEGER,
    icon TEXT, detail TEXT);
CREATE TABLE channels(id TEXT PRIMARY KEY, type TEXT, kind TEXT, name TEXT, display TEXT,
    guild_key TEXT, guild_name TEXT, recipients TEXT, other_user TEXT, index_label TEXT, icon TEXT,
    n_msgs INTEGER DEFAULT 0, n_att INTEGER DEFAULT 0, chars INTEGER DEFAULT 0,
    first_ts INTEGER, last_ts INTEGER);
CREATE TABLE messages(id INTEGER PRIMARY KEY, channel_id TEXT NOT NULL, guild_key TEXT, kind TEXT,
    ts INTEGER NOT NULL, content TEXT, attachments TEXT, n_att INTEGER, length INTEGER,
    n_words INTEGER, n_emoji INTEGER, tz INTEGER);
CREATE TABLE tz_spans(start_ts INTEGER PRIMARY KEY, off INTEGER);
CREATE TABLE message_links(message_id INTEGER, channel_id TEXT, ts INTEGER, url TEXT, domain TEXT);
CREATE TABLE word_counts(word TEXT PRIMARY KEY, n INTEGER);
CREATE TABLE phrase_counts(phrase TEXT PRIMARY KEY, words INTEGER, n INTEGER);
CREATE TABLE emoji_counts(emoji TEXT PRIMARY KEY, n INTEGER, custom INTEGER);
CREATE TABLE sources(id INTEGER PRIMARY KEY, name TEXT, label TEXT, present INTEGER, files INTEGER,
    bytes INTEGER, events INTEGER, folder_events INTEGER, unique_events INTEGER, invalid INTEGER,
    first_ts INTEGER, last_ts INTEGER);
CREATE TABLE event_types(id INTEGER PRIMARY KEY, name TEXT UNIQUE, label TEXT, category TEXT,
    description TEXT);
CREATE TABLE fingerprints(id INTEGER PRIMARY KEY, ip TEXT, city TEXT, region_code TEXT,
    country_code TEXT, time_zone TEXT, isp TEXT, os TEXT, os_version TEXT, browser TEXT, device TEXT,
    device_model TEXT, client_version TEXT, release_channel TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY, src INTEGER, type_id INTEGER, ts INTEGER, fp INTEGER,
    guild_id INTEGER, channel_id INTEGER, raw INTEGER, dup INTEGER);
CREATE TABLE event_blobs(id INTEGER PRIMARY KEY, data BLOB);
CREATE TABLE voice(event INTEGER, src INTEGER, dup INTEGER, ts INTEGER, kind TEXT, guild_id TEXT,
    channel_id TEXT, channel_type TEXT, duration_ms INTEGER, game TEXT, users INTEGER);
CREATE TABLE session_events(event INTEGER, src INTEGER, dup INTEGER, ts INTEGER, kind TEXT,
    session TEXT, fp INTEGER);
CREATE TABLE app_opens(event INTEGER, src INTEGER, dup INTEGER, ts INTEGER, opened_from TEXT,
    uri TEXT, fp INTEGER);
CREATE TABLE games(event INTEGER, src INTEGER, dup INTEGER, ts INTEGER, kind TEXT, app_id TEXT,
    name TEXT, duration_s INTEGER);
CREATE TABLE links(src INTEGER, dup INTEGER, ts INTEGER, kind TEXT, value TEXT, detail TEXT,
    n INTEGER, event INTEGER);
CREATE TABLE guild_events(event INTEGER, src INTEGER, dup INTEGER, ts INTEGER, kind TEXT,
    guild_id TEXT, guild_name TEXT, method TEXT, detail TEXT);
CREATE TABLE applications(id TEXT PRIMARY KEY, name TEXT, source TEXT);
CREATE TABLE reactions(event INTEGER, src INTEGER, dup INTEGER, ts INTEGER, emoji TEXT, custom INTEGER);
"""

INDEXES = """
CREATE INDEX msg_channel_ts ON messages(channel_id, ts);
CREATE INDEX msg_channel_id ON messages(channel_id, id);
CREATE INDEX msg_ts ON messages(ts);
CREATE INDEX msg_guild_ts ON messages(guild_key, ts);
CREATE INDEX ev_type_ts ON events(type_id, ts);
CREATE INDEX ev_src_ts ON events(src, ts);
CREATE INDEX ev_ts ON events(ts);
CREATE INDEX ev_fp ON events(fp);
CREATE INDEX ev_guild ON events(guild_id) WHERE guild_id IS NOT NULL;
CREATE INDEX ev_channel ON events(channel_id) WHERE channel_id IS NOT NULL;
CREATE INDEX voice_ts ON voice(ts);
CREATE INDEX games_name ON games(name);
CREATE INDEX links_kind ON links(kind, value);
CREATE INDEX guild_events_gid ON guild_events(guild_id);
CREATE INDEX ml_domain ON message_links(domain);
CREATE INDEX ch_guild ON channels(guild_key);
"""

ROLLUPS = """
CREATE TABLE event_daily AS
  SELECT date(loc(ts), 'unixepoch') AS day, src, type_id,
         COUNT(*) AS n, SUM(dup = 0) AS nu
  FROM events WHERE (dup & 1) = 0 AND ts IS NOT NULL GROUP BY day, src, type_id;
CREATE INDEX ed_day ON event_daily(day);
CREATE INDEX ed_type ON event_daily(type_id, day);
CREATE TABLE event_how AS
  SELECT src, type_id, CAST(strftime('%w', loc(ts), 'unixepoch') AS INTEGER) AS dow,
         CAST(strftime('%H', loc(ts), 'unixepoch') AS INTEGER) AS hour,
         COUNT(*) AS n, SUM(dup = 0) AS nu
  FROM events WHERE (dup & 1) = 0 AND ts IS NOT NULL GROUP BY src, type_id, dow, hour;
CREATE TABLE fp_stats AS
  SELECT fp, src, COUNT(*) AS n, SUM(dup = 0) AS nu, MIN(ts) AS first_ts, MAX(ts) AS last_ts
  FROM events WHERE (dup & 1) = 0 AND fp IS NOT NULL GROUP BY fp, src;
CREATE INDEX fps_fp ON fp_stats(fp);
CREATE TABLE fp_monthly AS
  SELECT strftime('%Y-%m', loc(ts), 'unixepoch') AS month, fp, src,
         COUNT(*) AS n, SUM(dup = 0) AS nu
  FROM events WHERE (dup & 1) = 0 AND fp IS NOT NULL AND ts IS NOT NULL GROUP BY month, fp, src;
CREATE INDEX fpm_month ON fp_monthly(month);
CREATE TABLE app_sessions AS
  SELECT session, src, MIN(dup) AS dup,
         MIN(CASE WHEN kind = 'start' THEN ts END) AS start_ts,
         MAX(CASE WHEN kind = 'end' THEN ts END) AS end_ts,
         MAX(fp) AS fp
  FROM session_events WHERE session IS NOT NULL GROUP BY session, src;
"""


# ---------------------------------------------------------------------------
# progress bar
# ---------------------------------------------------------------------------
class Progress:
    def __init__(self, total: int):
        self.total = max(total, 1)
        self.done = 0
        self.start = time.time()
        self.last = 0.0
        self.label = ""
        self.extra = ""
        self.tty = sys.stdout.isatty()
        self.gui = os.environ.get("DDV_GUI") == "1"  # the setup page (app/setup.py) reads these lines

    def advance(self, n: int, label: str | None = None, extra: str | None = None, force=False):
        self.done += n
        if label is not None:
            self.label = label
        if extra is not None:
            self.extra = extra
        now = time.time()
        if force or now - self.last >= (0.25 if self.tty or self.gui else 5.0):
            self.last = now
            self.draw()

    def draw(self):
        frac = min(self.done / self.total, 1.0)
        width = 30
        filled = int(frac * width)
        bar = "\u2588" * filled + "\u2591" * (width - filled)
        elapsed = time.time() - self.start
        eta = ""
        if frac > 0.02:
            remaining = elapsed / frac - elapsed
            eta = f"ETA {fmt_dur(remaining)}"
        line = f"  [{bar}] {frac * 100:5.1f}%  {self.label}  {self.extra}  {eta}"
        if self.gui:
            sys.stdout.write(f"@progress\t{frac:.4f}\t{self.label}\t{self.extra}\t{eta}\n")
        elif self.tty:
            sys.stdout.write("\r" + line[:118].ljust(118))
        else:
            sys.stdout.write(line + "\n")
        sys.stdout.flush()

    def finish(self):
        self.done = self.total
        self.label, self.extra = "done", ""
        self.draw()
        if not self.gui:
            sys.stdout.write("\n")


def fmt_dur(s: float) -> str:
    s = int(max(s, 0))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {(s % 3600) // 60:02d}m"


def fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} GB"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def clean(v):
    """Normalise analytics values: strip stray quotes, map 'null'-ish strings to None."""
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
            s = s[1:-1]
        return None if s in NULLISH else s
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False) if v else None
    return str(v)


def as_int(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None


def as_id_int(v):
    """Snowflake string -> int for compact storage (None if not numeric)."""
    if v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.isdigit() and len(v) < 20:
        return int(v)
    return None


class Report:
    """Collects everything that could not be parsed, shown in the UI and printed at the end."""

    def __init__(self):
        self.items: dict[tuple[str, str], dict] = {}
        self.notes: list[str] = []

    def add(self, area: str, problem: str, example: str = "", n: int = 1):
        key = (area, problem)
        it = self.items.setdefault(key, {"area": area, "problem": problem, "count": 0, "examples": []})
        it["count"] += n
        if example and len(it["examples"]) < 3 and example not in it["examples"]:
            it["examples"].append(example)

    def note(self, text: str):
        self.notes.append(text)

    def as_json(self):
        return {"problems": list(self.items.values()), "notes": self.notes}


# ---------------------------------------------------------------------------
# ingest
# ---------------------------------------------------------------------------
class Ingest:
    def __init__(self, pkg: Package, con: sqlite3.Connection):
        self.pkg = pkg
        self.con = con
        self.report = Report()
        self.handled: set[str] = set()
        self.me: str | None = None
        self.users: dict[str, dict] = {}
        self.server_names: dict[str, str] = {}
        self.app_names: dict[str, tuple[str, str]] = {}
        self.guild_names_from_events: dict[str, str] = {}
        msg_bytes = sum(e.size for e in pkg.entries if e.path.lower().startswith("messages/"))
        act_bytes = sum(e.size for e in pkg.entries if self._is_activity_file(e.path))
        other = sum(e.size for e in pkg.entries) - msg_bytes - act_bytes
        # weights: other files are quick, so they count for less wall time
        work = msg_bytes * 3 + act_bytes + other // 4
        self.finalize_share = int(work * 0.08)  # indexes & summaries at the end
        self.progress = Progress(work + self.finalize_share)

    @staticmethod
    def _is_activity_file(path: str) -> bool:
        p = path.lower()
        return p.startswith("activity/") and p.endswith(".json")

    def mark(self, path: str):
        self.handled.add(path)

    # ---- package files & docs -------------------------------------------------
    def package_files(self):
        rows = []
        for e in self.pkg.entries:
            folder = e.path.split("/")[0] if "/" in e.path else "(root)"
            rows.append((e.path, folder, e.size, e.packed, 0))
        self.con.executemany("INSERT INTO package_files VALUES(?,?,?,?,?)", rows)
        if self.pkg.renamed:
            self.report.note("Folders with translated names were read as: " + ", ".join(
                f"{k}/ \u2192 {v}/" for k, v in self.pkg.renamed.items()) + ".")
        tops = {e.path.split("/")[0].lower() for e in self.pkg.entries if "/" in e.path}
        for expected in ("Account", "Activities", "Activity", "Ads", "Messages", "Servers", "Support_Tickets"):
            if expected.lower() not in tops:
                self.report.note(f"Folder {expected}/ is not in this package (or is empty).")
        present = {e.path.split("/")[1].lower() for e in self.pkg.entries
                   if e.path.lower().startswith("activity/") and e.path.count("/") >= 2}
        for _sid, name, label in ACTIVITY_SOURCES:
            if name not in present:
                self.report.note(f"Activity/{name}/ ({label}) is not in this package"
                                 + (" (you opted out of this data use)." if name in ("analytics", "modelling") else "."))

    def put_doc(self, path: str, kind: str | None = None):
        e = self.pkg.get(path)
        if e is None:
            return None
        text = self.pkg.read_text(e.path)
        kind = kind or ("json" if e.path.lower().endswith(".json") else "text")
        if kind == "json":
            try:
                json.loads(text)
            except Exception as ex:
                self.report.add("Files", "Invalid JSON", f"{e.path}: {ex}")
                kind = "text"
        self.con.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?)", (e.path, kind, text))
        self.mark(e.path)
        self.progress.advance(e.size // 4)
        return text

    def put_media(self, path: str):
        e = self.pkg.get(path)
        if e is None or e.size > 20 * 1024 * 1024:
            return None
        mime = IMAGE_EXT.get(os.path.splitext(e.path)[1].lower())
        if not mime:
            return None
        self.con.execute("INSERT OR REPLACE INTO media VALUES(?,?,?)", (e.path, mime, self.pkg.read(e.path)))
        self.mark(e.path)
        self.progress.advance(e.size // 4)
        return e.path

    def load_json(self, path: str, area: str):
        try:
            text = self.pkg.read_text(path)
            return json.loads(text)
        except Exception as ex:
            self.report.add(area, "Could not parse JSON file", f"{path}: {ex}")
            return None

    # ---- account --------------------------------------------------------------
    def account(self):
        p = "Account/user.json"
        text = self.put_doc(p) if self.pkg.exists(p) else None
        user = None
        if text:
            try:
                user = json.loads(text)
            except Exception:
                user = None
        if user:
            self.me = str(user.get("id")) if user.get("id") else None
            notes = user.get("notes") or {}
            for r in user.get("relationships") or []:
                u = r.get("user") or {}
                uid = str(r.get("id") or u.get("id") or "")
                if not uid:
                    continue
                username = u.get("username")
                gname = u.get("global_name")
                disc = u.get("discriminator")
                if username and disc and disc not in ("0", "0000"):
                    username = f"{username}#{disc}"
                display = r.get("nickname") or gname or username or uid
                self.users[uid] = dict(id=uid, username=username, global_name=gname, display=display,
                                       rel_type=r.get("type"), nickname=r.get("nickname"),
                                       note=notes.get(uid), avatar=u.get("avatar"), source="relationships")
            for uid, note in notes.items():
                if uid not in self.users:
                    self.users[uid] = dict(id=uid, username=None, global_name=None, display=uid,
                                           rel_type=None, nickname=None, note=note, avatar=None, source="notes")
        for e in self.pkg.under("Account"):
            low = e.path.lower()
            if low.endswith(tuple(IMAGE_EXT)):
                self.put_media(e.path)
            elif "/user_data_exports/" in low and low.endswith(".json"):
                self.export_table(e.path)
            elif low != p.lower() and low.endswith((".json", ".txt")):
                self.put_doc(e.path)

    def export_table(self, path: str):
        d = self.load_json(path, "Account exports")
        self.mark(path)
        if not isinstance(d, dict):
            if d is not None:
                self.con.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?)",
                                 (path, "json", json.dumps(d, ensure_ascii=False)))
            return
        md = d.get("metadata") or {}
        records = d.get("records")
        if records is None:
            records = [v for v in d.values() if isinstance(v, list)][:1]
            records = records[0] if records else []
        schema = md.get("schema_name") or path.split("/")[-2]
        self.con.execute("INSERT OR REPLACE INTO exports VALUES(?,?,?,?,?,?,?,?,?)", (
            path, schema, d.get("section") or md.get("name") or path.split("/")[-1],
            md.get("description"), md.get("schema_description"), d.get("generated_at"),
            d.get("record_count", len(records)), json.dumps(md.get("columns") or []),
            json.dumps(records, ensure_ascii=False)))

    # ---- simple folders -------------------------------------------------------
    def simple_folders(self):
        for e in self.pkg.entries:
            low = e.path.lower()
            if low.startswith(("activities/", "ads/", "support_tickets/", "programs/")) or "/" not in e.path:
                if low.endswith(tuple(IMAGE_EXT)):
                    self.put_media(e.path)
                elif low.endswith((".json", ".txt", ".csv", ".md")):
                    self.put_doc(e.path)

    # ---- servers --------------------------------------------------------------
    def servers(self):
        idx = {}
        if self.pkg.exists("Servers/index.json"):
            idx = self.load_json("Servers/index.json", "Servers") or {}
            self.mark(self.pkg.get("Servers/index.json").path)
        folders: dict[str, list] = defaultdict(list)
        for e in self.pkg.under("Servers"):
            parts = e.path.split("/")
            if len(parts) >= 3:
                folders[parts[1]].append(e)
        ids = set(idx) | set(folders)
        for gid in sorted(ids):
            files = {e.path.split("/", 2)[2].lower(): e for e in folders.get(gid, [])}
            detail = {}
            guild = None
            if "guild.json" in files:
                guild = self.load_json(files["guild.json"].path, "Servers")
                self.mark(files["guild.json"].path)
            if isinstance(guild, dict):
                detail["guild"] = guild
            for name in ("channels.json", "emoji.json", "audit-log.json", "webhooks.json"):
                if name in files:
                    val = self.load_json(files[name].path, "Servers")
                    self.mark(files[name].path)
                    detail[name[:-5].replace("-", "_")] = val
            icon = None
            for fname, e in files.items():
                if fname.startswith("icon."):
                    icon = self.put_media(e.path)
                elif fname.startswith("emoji/"):
                    self.put_media(e.path)
                elif e.path not in self.handled and fname.endswith(".json"):
                    detail[fname] = self.load_json(e.path, "Servers")
                    self.mark(e.path)
            name = (guild or {}).get("name") if isinstance(guild, dict) else None
            name = name or idx.get(gid) or gid
            self.server_names[gid] = name
            owned = 1 if isinstance(guild, dict) and self.me and str(guild.get("owner_id")) == self.me else 0
            self.con.execute("INSERT OR REPLACE INTO guilds VALUES(?,?,?,?,?,?,?)",
                             (gid, gid, name, 1, owned, icon, json.dumps(detail, ensure_ascii=False)))
            self.progress.advance(sum(e.size for e in folders.get(gid, [])) // 4)

    # ---- messages -------------------------------------------------------------
    def messages(self):
        idx_path = None
        for e in self.pkg.under("Messages"):
            if e.path.lower() == "messages/index.json":
                idx_path = e.path
        index = {}
        if idx_path:
            index = self.load_json(idx_path, "Messages") or {}
            self.mark(idx_path)
        elif self.pkg.under("Messages"):
            self.report.add("Messages", "Messages/index.json missing; using channel.json names only")
        chan_rx = re.compile(r"^messages/(c?\d+)/(.+)$", re.I)
        folders: dict[str, dict[str, object]] = defaultdict(dict)
        for e in self.pkg.under("Messages"):
            m = chan_rx.match(e.path)
            if not m:
                continue
            folders[m.group(1)][m.group(2).lower()] = e
        known_server_by_name = {}
        for gid, nm in self.server_names.items():
            known_server_by_name.setdefault(nm, gid)

        words, emoji, phrases = Counter(), Counter(), Counter()
        msg_rows, link_rows = [], []
        insert_msg = "INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"
        insert_link = "INSERT INTO message_links VALUES(?,?,?,?,?)"
        extra_guilds: dict[str, tuple[str, str, int]] = {}
        processed = 0
        for folder, files in sorted(folders.items()):
            cid = folder[1:] if folder[:1] in "cC" else folder
            chan = {}
            if "channel.json" in files:
                c = self.load_json(files["channel.json"].path, "Messages")
                self.mark(files["channel.json"].path)
                if isinstance(c, dict):
                    chan = c
            else:
                self.report.add("Messages", "Channel folder without channel.json", folder)
            cid = str(chan.get("id") or cid)
            label = index.get(cid) if isinstance(index, dict) else None
            ctype = str(chan.get("type") or "UNKNOWN")
            info = self.resolve_channel(cid, ctype, chan, label, known_server_by_name)
            if info["guild_key"] and info["guild_key"] not in self.server_names:
                extra_guilds[info["guild_key"]] = (info["guild_id"], info["guild_name"],
                                                   0 if info["guild_key"].startswith("former:") else 0)
            icon = None
            for fname, e in files.items():
                if fname.startswith("icon."):
                    icon = self.put_media(e.path)

            # messages.json (current) or messages.csv (older packages)
            n = att = chars = 0
            first = last = None
            records = []
            if "messages.json" in files:
                e = files["messages.json"]
                data = self.load_json(e.path, "Messages")
                self.mark(e.path)
                if isinstance(data, list):
                    records = data
                elif data is not None:
                    self.report.add("Messages", "messages.json is not a list", e.path)
                self.progress.advance(e.size * 3, "Messages", f"{processed:,} channels")
            elif "messages.csv" in files:
                e = files["messages.csv"]
                records = self.read_csv(e.path)
                self.mark(e.path)
                self.progress.advance(e.size * 3, "Messages", f"{processed:,} channels")
            else:
                self.report.add("Messages", "Channel folder without messages.json/csv", folder)

            kind = info["kind"]
            gkey = info["guild_key"]
            for m in records:
                if not isinstance(m, dict):
                    self.report.add("Messages", "Message record is not an object", folder)
                    continue
                mid = m.get("ID", m.get("id"))
                try:
                    mid = int(mid)
                except (TypeError, ValueError):
                    self.report.add("Messages", "Message without a numeric ID", f"{folder}: {str(mid)[:40]}")
                    continue
                ts = parse_time_ms(m.get("Timestamp", m.get("timestamp")))
                if ts is None:
                    ts = snowflake_ms(mid)
                    self.report.add("Messages", "Unparseable Timestamp (used the ID's embedded time)",
                                    f"{folder}: {str(m.get('Timestamp'))[:40]}")
                content = m.get("Contents", m.get("contents", ""))
                if content is None:
                    content = ""
                elif not isinstance(content, str):
                    content = str(content)
                atts = m.get("Attachments", m.get("attachments", ""))
                if isinstance(atts, list):
                    atts = " ".join(str(a.get("url", a)) if isinstance(a, dict) else str(a) for a in atts)
                atts = (atts or "").strip()
                n_att = len(atts.split()) if atts else 0
                nw, ne = tokens(content, words, emoji, phrases)
                msg_rows.append((mid, cid, gkey, kind, ts, content, atts, n_att, len(content), nw, ne, None))
                if "http" in content:
                    for u in extract_urls(content):
                        try:
                            dom = urlsplit(u).hostname or ""
                        except ValueError:
                            dom = ""
                        if dom.startswith("www."):
                            dom = dom[4:]
                        link_rows.append((mid, cid, ts, u, dom))
                n += 1
                att += n_att
                chars += len(content)
                first = ts if first is None or ts < first else first
                last = ts if last is None or ts > last else last
                if len(msg_rows) >= BATCH:
                    self.con.executemany(insert_msg, msg_rows)
                    msg_rows.clear()
                    prune(phrases)
            self.con.execute("INSERT OR REPLACE INTO channels VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                cid, ctype, kind, info["name"], info["display"], gkey, info["guild_name"],
                json.dumps(info["recipients"]) if info["recipients"] else None, info["other_user"],
                label, icon, n, att, chars, first, last))
            processed += 1
        if msg_rows:
            self.con.executemany(insert_msg, msg_rows)
        if link_rows:
            self.con.executemany(insert_link, link_rows)
        for key, (gid, gname, _cur) in extra_guilds.items():
            self.con.execute("INSERT OR IGNORE INTO guilds VALUES(?,?,?,?,?,?,?)",
                             (key, gid, gname, 0, 0, None, None))
        self.con.executemany("INSERT INTO word_counts VALUES(?,?)", words.most_common(20000))
        for n in (2, 3):
            top = Counter({k: v for k, v in phrases.items() if k.count(" ") == n - 1 and v > 1})
            self.con.executemany("INSERT INTO phrase_counts VALUES(?,?,?)", [(k, n, v) for k, v in top.most_common(5000)])
        phrases.clear()
        self.con.executemany("INSERT INTO emoji_counts VALUES(?,?,?)",
                             [(k, v, 1 if k.startswith(":") else 0) for k, v in emoji.most_common(5000)])
        for uid, u in self.users.items():
            self.con.execute("INSERT OR REPLACE INTO users VALUES(?,?,?,?,?,?,?,?,?)",
                             (uid, u["username"], u["global_name"], u["display"], u["rel_type"],
                              u["nickname"], u["note"], u["avatar"], u["source"]))
        self.progress.advance(0, "Messages", "building full-text index", force=True)
        self.con.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")

    def read_csv(self, path: str) -> list[dict]:
        out = []
        try:
            with self.pkg.open(path) as fb:
                text = io.TextIOWrapper(fb, encoding="utf-8-sig", errors="replace", newline="")
                rd = csv.reader(text)
                header = next(rd, None)
                if header is None:
                    return out
                cols = [h.strip().lower() for h in header]
                if "id" not in cols:  # no header row: assume the classic column order
                    cols = ["id", "timestamp", "contents", "attachments"][:len(header)]
                    rows = [header]
                else:
                    rows = []
                for row in rows + list(rd):
                    rec = dict(zip(cols, row))
                    out.append({"ID": rec.get("id"), "Timestamp": rec.get("timestamp"),
                                "Contents": rec.get("contents", ""), "Attachments": rec.get("attachments", "")})
        except Exception as ex:
            self.report.add("Messages", "Could not read messages.csv", f"{path}: {ex}")
        return out

    def resolve_channel(self, cid, ctype, chan, label, known_server_by_name):
        """Work out the best display name and grouping for a channel (see SCHEMA.md §4)."""
        label = label if isinstance(label, str) else None
        recipients = [str(r) for r in (chan.get("recipients") or []) if r is not None]
        guild = chan.get("guild") if isinstance(chan.get("guild"), dict) else None
        name = chan.get("name")
        if name in (None, "None", ""):
            name = None
        info = dict(name=name, display=None, kind="other", guild_key=None, guild_id=None, guild_name=None,
                    recipients=recipients, other_user=None)
        t = ctype.upper()
        if t == "DM" or (not guild and len(recipients) == 2 and t not in ("GROUP_DM",)):
            info["kind"] = "dm"
            others = [r for r in recipients if r != self.me] or recipients[:1]
            other = others[0] if others else None
            placeholder = None
            if other and not other.isdigit():
                # deleted accounts are listed as "Deleted User" instead of an id
                placeholder, other = other, None
            info["other_user"] = other
            u = self.users.get(other) if other else None
            from_label = None
            if label and label.startswith("Direct Message with "):
                from_label = label[len("Direct Message with "):]
                if from_label.strip() in ("Unknown Participant", ""):
                    from_label = None
            if u and (u.get("global_name") or u.get("username")):
                disp = u.get("nickname") or u.get("global_name") or u.get("username")
                if u.get("username") and disp != u.get("username"):
                    disp = f"{disp} ({u['username']})"
            elif from_label:
                disp = from_label
                if other and other not in self.users:
                    self.users[other] = dict(id=other, username=from_label, global_name=None, display=from_label,
                                             rel_type=None, nickname=None, note=None, avatar=None,
                                             source="dm_index")
            else:
                disp = (f"Unknown user \u00b7 {other}" if other else
                        f"{placeholder} \u00b7 \u2026{cid[-4:]}" if placeholder else f"Unknown DM \u00b7 {cid}")
            info["display"] = disp
            return info
        if t == "GROUP_DM":
            info["kind"] = "group_dm"
            if name:
                disp = name
            elif label and label not in ("Unknown channel", "None"):
                disp = label
            elif recipients:
                names = [self.users[r]["display"] for r in recipients if r != self.me and r in self.users]
                unknown = len([r for r in recipients if r != self.me]) - len(names)
                disp = ", ".join(names[:3]) if names else "Group DM"
                if unknown > 0 or len(names) > 3:
                    disp += f" +{unknown + max(len(names) - 3, 0)}"
            else:
                disp = f"Group DM \u00b7 {cid[-6:]}"
            info["display"] = disp
            return info
        # guild channel / thread / voice text
        info["kind"] = "guild"
        if guild:
            gid = str(guild.get("id"))
            info.update(guild_key=gid, guild_id=gid, guild_name=guild.get("name") or self.server_names.get(gid))
            info["display"] = name or (label.split(", ")[0] if label else cid)
            return info
        server = None
        if label:
            if label.startswith("Unknown channel, "):
                server = label[len("Unknown channel, "):]
            elif label == "Unknown channel":
                server = None
            else:
                # "<channel>, <server>": prefer a split whose server part is a known server name
                parts = label.split(", ")
                for i in range(1, len(parts)):
                    cand = ", ".join(parts[i:])
                    if cand in known_server_by_name:
                        server = cand
                        name = name or ", ".join(parts[:i])
                        break
                else:
                    if len(parts) > 1:
                        server = parts[-1]
                        name = name or ", ".join(parts[:-1])
        if server and server in known_server_by_name:
            gid = known_server_by_name[server]
            info.update(guild_key=gid, guild_id=gid, guild_name=server)
        elif server:
            info.update(guild_key=f"former:{server}", guild_id=None, guild_name=server)
        else:
            info.update(guild_key="former:(unknown server)", guild_id=None, guild_name="(unknown server)")
        info["display"] = name or f"unknown-channel-{cid[-4:]}"
        return info

    # ---- activity -------------------------------------------------------------
    def activity(self):
        con = self.con
        files_by_src: dict[str, list] = defaultdict(list)
        for e in self.pkg.entries:
            if not self._is_activity_file(e.path):
                continue
            parts = e.path.split("/")
            folder = parts[1].lower() if len(parts) >= 3 else "activity"
            folder = FOLDER_ALIASES.get(folder, folder)
            files_by_src[folder].append(e)
        src_ids = {name: sid for sid, name, _ in ACTIVITY_SOURCES}
        labels = {name: label for _, name, label in ACTIVITY_SOURCES}
        next_sid = max(src_ids.values()) + 1
        order = [n for _, n, _ in ACTIVITY_SOURCES] + sorted(k for k in files_by_src if k not in src_ids)
        for name in order:
            if name not in src_ids:
                src_ids[name] = next_sid
                labels[name] = name.replace("_", " ").title()
                next_sid += 1

        type_ids: dict[str, int] = {}
        fp_raw: dict[tuple, int] = {}
        fp_norm: dict[tuple, int] = {}
        seen: dict[int, int] = {}
        ev_rows: list[tuple] = []
        blob_rows: list[tuple] = []
        voice_rows, sess_rows, open_rows, game_rows, link_rows, gev_rows = [], [], [], [], [], []
        react_rows = []
        ref_agg: dict[tuple, list] = {}
        ev_id = 0
        blob_id = 0
        block: list[bytes] = []
        loads = json.loads
        insert_ev = "INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?)"
        app_names = self.app_names
        guild_names = self.guild_names_from_events

        def flush(final=False):
            nonlocal blob_id
            if block and (final or len(block) >= BLOCK):
                blob_rows.append((blob_id, zlib.compress(b"\n".join(block), 1)))
                blob_id += 1
                block.clear()
            if final or len(ev_rows) >= BATCH:
                con.executemany(insert_ev, ev_rows)
                ev_rows.clear()
                con.executemany("INSERT INTO event_blobs VALUES(?,?)", blob_rows)
                blob_rows.clear()
                for table, rows, ncols in (("voice", voice_rows, 11), ("session_events", sess_rows, 7),
                                           ("app_opens", open_rows, 7), ("games", game_rows, 8),
                                           ("links", link_rows, 8), ("guild_events", gev_rows, 9),
                                           ("reactions", react_rows, 6)):
                    if rows:
                        con.executemany(f"INSERT INTO {table} VALUES({','.join('?' * ncols)})", rows)
                        rows.clear()

        def harvest(app_id, name, source):
            if app_id and name:
                app_id = str(app_id)
                if app_id not in app_names:
                    app_names[app_id] = (name, source)

        for name in order:
            sid = src_ids[name]
            files = sorted(files_by_src.get(name, []), key=lambda e: e.path)
            stats = dict(files=len(files), bytes=sum(e.size for e in files), events=0, folder=0,
                         unique=0, invalid=0, first=None, last=None)
            bit = 1 << (sid - 1)
            for fe in files:
                self.mark(fe.path)
                label = f"Activity \u00b7 {labels[name]}"
                nbytes = 0
                with self.pkg.open(fe.path) as f:
                    for raw in f:
                        nbytes += len(raw)
                        line = raw.rstrip(b"\r\n")
                        if not line or line.isspace():
                            continue
                        stats["events"] += 1
                        try:
                            e = loads(line)
                            if not isinstance(e, dict):
                                raise ValueError("not an object")
                        except ValueError:
                            e = None
                        if e is None:
                            et = "(invalid JSON)"
                            stats["invalid"] += 1
                            self.report.add("Activity", "Line is not valid JSON (kept as raw text)",
                                            f"{fe.path}: {line[:80]!r}")
                            e = {}
                        else:
                            et = e.get("event_type") or "(no event_type)"
                        tid = type_ids.get(et)
                        if tid is None:
                            tid = type_ids[et] = len(type_ids) + 1
                        ts = parse_time_ms(e.get("timestamp"))
                        if ts is None and e:
                            for k in ("client_track_timestamp", "client_send_timestamp", "_ingest_ts",
                                      "_hour_utc", "_day_utc"):
                                ts = parse_time_ms(e.get(k))
                                if ts is not None:
                                    break
                            if ts is None:
                                self.report.add("Activity", "Event without any parseable timestamp",
                                                f"{name}: {et}")
                        # de-duplicate by event_id (bit0: repeat inside this folder, bit1: seen before)
                        eid = e.get("event_id")
                        dup = 0
                        if eid:
                            h = hash(eid)
                            mask = seen.get(h)
                            if mask is None:
                                seen[h] = bit
                            else:
                                dup = (1 if mask & bit else 0) | 2
                                seen[h] = mask | bit
                        if dup & 1:
                            # exact repeat within the same folder: keep raw line, hide from all counts
                            pass
                        else:
                            stats["folder"] += 1
                            if dup == 0:
                                stats["unique"] += 1
                            if ts is not None:
                                if stats["first"] is None or ts < stats["first"]:
                                    stats["first"] = ts
                                if stats["last"] is None or ts > stats["last"]:
                                    stats["last"] = ts
                        # device / network fingerprint
                        key = tuple(e.get(k) for k in FP_KEYS)
                        fp = fp_raw.get(key)
                        if fp is None:
                            nkey = tuple(clean(v) for v in key)
                            if any(v is not None for v in nkey):
                                fp = fp_norm.get(nkey)
                                if fp is None:
                                    fp = fp_norm[nkey] = len(fp_norm) + 1
                            fp_raw[key] = fp
                        gid = e.get("guild_id") or e.get("guild")
                        cid = e.get("channel_id") or e.get("channel")
                        raw_ref = blob_id * BLOCK + len(block)
                        block.append(line)
                        ev_id += 1
                        ev_rows.append((ev_id, sid, tid, ts, fp, as_id_int(gid), as_id_int(cid), raw_ref, dup))

                        if not (dup & 1) and e:
                            # ---- specialised tables ----------------------------------
                            if et == "join_voice_channel" or et == "leave_voice_channel":
                                game = clean(e.get("game_name"))
                                voice_rows.append((ev_id, sid, dup, ts, "join" if et[0] == "j" else "leave",
                                                   clean(gid), clean(cid), clean(e.get("channel_type")),
                                                   as_int(e.get("duration")), game,
                                                   as_int(e.get("voice_state_count") or e.get("max_voice_state_count"))))
                                harvest(e.get("game_id"), game, "voice")
                                if game and et[0] == "j":
                                    game_rows.append((ev_id, sid, dup, ts, "voice", clean(e.get("game_id")), game, None))
                            elif et == "session_start" or et == "session_end":
                                sess_rows.append((ev_id, sid, dup, ts, "start" if et.endswith("start") else "end",
                                                  clean(e.get("session")), fp))
                            elif et == "app_opened":
                                host = clean(e.get("uri_host"))
                                uri = None
                                if host:
                                    uri = f"{clean(e.get('uri_scheme')) or 'link'}://{host}"
                                    link_rows.append((sid, dup, ts, "Opened app via link", uri,
                                                      clean(e.get("opened_from")), 1, ev_id))
                                open_rows.append((ev_id, sid, dup, ts, clean(e.get("opened_from")), uri, fp))
                            elif et == "application_opened":
                                nm = clean(e.get("application_name"))
                                harvest(e.get("application_id"), nm, "application_opened")
                                game_rows.append((ev_id, sid, dup, ts, "launch", clean(e.get("application_id")), nm, None))
                            elif et == "application_closed":
                                nm = clean(e.get("application_name"))
                                harvest(e.get("application_id"), nm, "application_closed")
                                game_rows.append((ev_id, sid, dup, ts, "session", clean(e.get("application_id")), nm,
                                                  as_int(e.get("activity_duration_s"))))
                            elif et == "client_heartbeat":
                                nm = clean(e.get("client_heartbeat_current_game_name"))
                                if nm:
                                    gidv = clean(e.get("client_heartbeat_current_game_id"))
                                    harvest(gidv, nm, "client_heartbeat")
                                    game_rows.append((ev_id, sid, dup, ts, "heartbeat", gidv, nm, None))
                            elif et == "video_stream_started":
                                nm = clean(e.get("share_game_name") or e.get("share_application_name"))
                                if nm and clean(e.get("participant_type")) != "receiver":
                                    harvest(e.get("share_game_id"), nm, "video_stream_started")
                                    game_rows.append((ev_id, sid, dup, ts, "stream", clean(e.get("share_game_id")), nm, None))
                            elif et in ("guild_joined", "guild_joined_pending", "leave_guild", "create_guild",
                                        "delete_guild", "accepted_instant_invite", "guild_lurk_started",
                                        "guild_join_request_created"):
                                gname = clean(e.get("guild_name"))
                                g = clean(gid)
                                if g and gname:
                                    guild_names.setdefault(g, gname)
                                method = clean(e.get("join_method") or e.get("join_type") or e.get("invite_type"))
                                detail = {k: clean(e.get(k)) for k in ("join_type", "invite_code", "invite",
                                                                     "guild_size", "location", "source")
                                          if clean(e.get(k))}
                                gev_rows.append((ev_id, sid, dup, ts, et, g, gname, method,
                                                 json.dumps(detail) if detail else None))
                                if et == "accepted_instant_invite" and clean(e.get("invite")):
                                    link_rows.append((sid, dup, ts, "Invite accepted", "discord.gg/" + clean(e.get("invite")),
                                                      g, 1, ev_id))
                            elif et == "external_dynamic_link_received":
                                v = clean(e.get("invite_code"))
                                lt = clean(e.get("link_type")) or "link"
                                link_rows.append((sid, dup, ts, "Deep link received",
                                                  f"{lt}: {v}" if v else lt, clean(e.get("deeplink_source")), 1, ev_id))
                            elif et == "add_reaction":
                                nm = clean(e.get("emoji_name"))
                                if nm:
                                    custom = 1 if clean(e.get("emoji_id")) else 0
                                    react_rows.append((ev_id, sid, dup, ts, f":{nm}:" if custom else nm, custom))
                            elif et == "message_deleted":
                                urls = e.get("urls")
                                if isinstance(urls, list):
                                    for u in urls:
                                        link_rows.append((sid, dup, ts, "URL in a deleted message", str(u), None, 1, ev_id))
                            elif et == "promotion_viewed":
                                u = clean(e.get("promotion_url"))
                                if u:
                                    link_rows.append((sid, dup, ts, "Promotion link shown", u, None, 1, ev_id))
                            elif et == "external_share_opened":
                                what = "attachment" if e.get("has_attachment") else ("text" if e.get("has_content") else "share")
                                link_rows.append((sid, dup, ts, "Shared into Discord from another app", what, None, 1, ev_id))
                            elif et in ("open_modal", "open_popout", "gift_code_resolved", "sku_entitlement_created"):
                                harvest(e.get("application_id"), clean(e.get("application_name")), et)
                                harvest(e.get("game_id"), clean(e.get("game_name")), et)
                            # referrers (web sessions) - aggregated per day to keep the table small
                            rd = e.get("referring_domain") or e.get("referring_domain_current")
                            if rd:
                                rd = clean(rd)
                                if rd and ts is not None:
                                    k = (sid, rd, ts // 86400000)
                                    agg = ref_agg.get(k)
                                    if agg is None:
                                        ref_agg[k] = [ts, 1, dup, ev_id, clean(e.get("referrer") or e.get("referrer_current"))]
                                    else:
                                        agg[1] += 1
                                        agg[2] = min(agg[2], dup)

                        if len(block) >= BLOCK:
                            flush()
                        elif len(ev_rows) >= BATCH:
                            flush()
                        if stats["events"] % 20000 == 0:
                            self.progress.advance(nbytes, label,
                                                  f"{fmt_bytes(self.progress_file_done(fe, nbytes))} / {fmt_bytes(fe.size)}"
                                                  f"  {stats['events']:,} events")
                            nbytes = 0
                self.progress.advance(nbytes, label, f"{stats['events']:,} events")
            flush(final=True)
            present = 1 if files else 0
            con.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
                sid, name, labels[name], present, stats["files"], stats["bytes"], stats["events"],
                stats["folder"], stats["unique"], stats["invalid"], stats["first"], stats["last"]))
        flush(final=True)
        for (sid, rd, _day), (ts, n, dup, evid, referrer) in ref_agg.items():
            link_rows.append((sid, dup, ts, "Referring website", rd, referrer, n, evid))
        flush(final=True)

        con.executemany("INSERT INTO event_types VALUES(?,?,?,?,?)",
                        [(tid, et, *describe(et)) for et, tid in type_ids.items()])
        con.executemany("INSERT INTO fingerprints VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        [(fid, *nkey) for nkey, fid in fp_norm.items()])
        con.executemany("INSERT OR REPLACE INTO applications VALUES(?,?,?)",
                        [(k, v[0], v[1]) for k, v in app_names.items()])
        # names learned from events help label servers you left
        for gid, gname in guild_names.items():
            con.execute("UPDATE guilds SET name = ? WHERE key = ? AND (name IS NULL OR name = key)", (gname, gid))
        self.dedupe_seen = len(seen)

    # ---- time zones -----------------------------------------------------------
    def timezones(self):
        """Offset timeline from the zones Discord logged, and the exact offset of each message."""
        con = self.con
        rules = zone_rules()
        offsets = ZoneOffsets(rules)
        zone_of = {fid: z for fid, z in con.execute(
            "SELECT id, time_zone FROM fingerprints WHERE time_zone IS NOT NULL")}
        spans = []
        if rules and zone_of:
            pts = ((ts, zone_of.get(fp)) for ts, fp in con.execute(
                "SELECT ts, fp FROM events WHERE fp IS NOT NULL AND ts IS NOT NULL AND (dup & 1) = 0 ORDER BY ts"))
            spans = build_spans(((ts, z) for ts, z in pts if z), offsets)
        con.executemany("INSERT INTO tz_spans VALUES(?,?)", spans)
        clock = Clock(spans)
        clock.install(con)
        # each message's own zone: the send_message event logged within 1.5 s of it
        send = con.execute("SELECT id FROM event_types WHERE name = 'send_message'").fetchone()
        sent: dict[int, str] = {}
        if send:
            for ts, fp in con.execute("SELECT ts, fp FROM events WHERE type_id = ? AND fp IS NOT NULL AND ts IS NOT NULL",
                                      (send[0],)):
                z = zone_of.get(fp)
                if z:
                    sent[ts // 1000] = z
        matched = 0
        updates = []
        for mid, ts in con.execute("SELECT id, ts FROM messages").fetchall():
            sec = ts // 1000
            z = sent.get(sec) or sent.get(sec - 1) or sent.get(sec + 1)
            off = offsets(z, ts) if z else None
            if off is None:
                off = clock.offset(ts)
            else:
                matched += 1
            updates.append((off, mid))
            if len(updates) >= BATCH:
                con.executemany("UPDATE messages SET tz = ? WHERE id = ?", updates)
                updates.clear()
        con.executemany("UPDATE messages SET tz = ? WHERE id = ?", updates)
        zones = sorted({z for z in zone_of.values() if offsets.ok(z)})
        self.tz_meta = {"tz_mode": "sender" if spans else "pc", "tz_rules": rules.name if rules else "",
                        "tz_zones": str(len(zones)), "tz_matched": str(matched)}
        if not spans:
            self.report.note("Times use this PC's time zone: " + (
                "the package has no time zones in its activity logs." if rules else
                "no time-zone rules were found on this PC (Windows 10 version 1903 or newer has them)."))

    tz_meta: dict = {}
    _file_progress: dict[str, int] = {}

    def progress_file_done(self, fe, nbytes):
        done = self._file_progress.get(fe.path, 0) + nbytes
        self._file_progress[fe.path] = done
        return done

    # ---- leftovers & finish ---------------------------------------------------
    def unhandled(self):
        pattern = defaultdict(list)
        for e in self.pkg.entries:
            if e.path in self.handled:
                continue
            p = re.sub(r"\d{6,}", "<id>", e.path)
            pattern[p].append(e.path)
        for p, paths in sorted(pattern.items()):
            self.report.add("Files", "File type not shown in any view (left as-is in the package)",
                            f"{p} ({len(paths)} file{'s' if len(paths) != 1 else ''})", len(paths))
        if self.handled:
            self.con.executemany("UPDATE package_files SET handled = 1 WHERE path = ?",
                                 [(p,) for p in self.handled])


def build(pkg_path: Path) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for p in (BUILD_PATH, Path(str(BUILD_PATH) + "-journal")):
        if p.exists():
            p.unlink()
    pkg = Package(pkg_path)
    sig = pkg.signature()
    print(f"\n  {APP_NAME} \u00b7 import")
    print(f"  Package : {sig['path']}  ({fmt_bytes(sig['size'])}, read-only)")
    print(f"  Output  : {DB_PATH}\n")
    t0 = time.time()
    con = sqlite3.connect(BUILD_PATH)
    con.execute("PRAGMA page_size = 8192")
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")
    con.execute("PRAGMA temp_store = MEMORY")
    con.execute("PRAGMA cache_size = -262144")
    con.executescript(SCHEMA)
    con.execute("CREATE VIRTUAL TABLE messages_fts USING fts5(content, content='messages', "
                "content_rowid='id', tokenize=\"unicode61 remove_diacritics 2\")")
    ing = Ingest(pkg, con)
    try:
        ing.progress.advance(0, "Reading package", "", force=True)
        ing.package_files()
        ing.account()
        ing.simple_folders()
        ing.servers()
        ing.messages()
        con.commit()
        ing.activity()
        con.commit()
        ing.progress.advance(0, "Building indexes & summaries", "", force=True)
        con.executescript(INDEXES)
        ing.progress.advance(0, "Working out your time zones", "", force=True)
        ing.timezones()
        con.commit()
        ing.progress.advance(ing.finalize_share // 2, "Building indexes & summaries", "", force=True)
        con.executescript(ROLLUPS)
        ing.progress.advance(ing.finalize_share // 2, force=True)
        ing.unhandled()
        n_msgs = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        n_events = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        meta = {
            "app_version": __version__,
            "db_schema": str(DB_SCHEMA),
            "package": json.dumps(sig),
            "package_name": Path(sig["path"]).name,
            "ingested_at": str(int(time.time() * 1000)),
            "ingest_seconds": str(round(time.time() - t0, 1)),
            "user_id": ing.me or "",
            "report": json.dumps(ing.report.as_json(), ensure_ascii=False),
            "messages": str(n_msgs),
            "events": str(n_events),
            "timezone": time.strftime("%Z"),
            "utc_offset_min": str(int(-time.timezone / 60 if not time.daylight else -time.altzone / 60)),
            **ing.tz_meta,
        }
        con.executemany("INSERT OR REPLACE INTO meta VALUES(?,?)", list(meta.items()))
        con.commit()
        con.execute("ANALYZE")
        con.commit()
        ing.progress.finish()
    except BaseException:
        con.close()
        pkg.close()
        try:
            BUILD_PATH.unlink()
        except OSError:
            pass
        raise
    con.close()
    pkg.close()
    # swap the finished database into place
    # (a viewer that is still closing its last read can hold the old file for a moment: retry briefly)
    for attempt in range(20):
        try:
            for suffix in ("-wal", "-shm"):
                old = Path(str(DB_PATH) + suffix)
                if old.exists():
                    old.unlink()
            os.replace(BUILD_PATH, DB_PATH)
            break
        except PermissionError:
            if attempt == 19:
                print("\n  ERROR: data\\discord.db is in use by another program. Close other copies of "
                      f"{APP_NAME} and import again.")
                BUILD_PATH.unlink(missing_ok=True)
                sys.exit(3)
            time.sleep(0.5)
    cfg = load_config()
    cfg["package_path"] = sig["path"]
    save_config(cfg)
    elapsed = time.time() - t0
    print(f"\n  Finished in {fmt_dur(elapsed)}: {n_msgs:,} messages, {n_events:,} activity events, "
          f"database {fmt_bytes(DB_PATH.stat().st_size)}.")
    rep = ing.report.as_json()
    if rep["problems"]:
        print("\n  Things that could not be parsed or are not shown:")
        for p in rep["problems"]:
            ex = f"  e.g. {p['examples'][0]}" if p["examples"] else ""
            print(f"   - [{p['area']}] {p['problem']}: {p['count']:,}{ex}")
    for note in rep["notes"]:
        print(f"   * {note}")
    print()


def current_signature() -> dict | None:
    if not DB_PATH.exists():
        return None
    try:
        con = sqlite3.connect(ro_uri(DB_PATH), uri=True)
        meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
        con.close()
        if not meta.get("package"):
            return None
        sig = json.loads(meta["package"])
        sig["db_schema"] = db_schema(meta)
        return sig
    except Exception:
        return None


def choose_package(arg: str | None) -> Path | None:
    if arg:
        p = Path(arg).expanduser()
        return p if p.exists() else None
    cfg = load_config()
    if cfg.get("package_path") and Path(cfg["package_path"]).exists():
        candidates = [Path(cfg["package_path"])]
    else:
        candidates = []
    home = Path.home()
    found = find_packages([ROOT.parent, home / "Desktop", home / "Downloads", ROOT])
    # prefer a newer package than the configured one
    if found and (not candidates or found[0].stat().st_mtime > candidates[0].stat().st_mtime):
        return found[0]
    return candidates[0] if candidates else None


def main(argv=None):
    utf8_console()
    ap = argparse.ArgumentParser(description="Ingest a Discord data package into data/discord.db")
    ap.add_argument("package", nargs="?", help="path to package.zip or an extracted package folder")
    ap.add_argument("--force", action="store_true", help="re-ingest even if the database is up to date")
    ap.add_argument("--if-needed", action="store_true", help="only ingest if no database exists or the package changed")
    ap.add_argument("--yes", action="store_true", help="don't ask before re-ingesting a changed package")
    args = ap.parse_args(argv)

    pkg = choose_package(args.package)
    if pkg is None:
        if args.package:
            print(f"  Package not found: {args.package}")
        else:
            print("  No Discord data package found. Put package.zip on your Desktop or in Downloads,\n"
                  "  or give its path: py -m app.ingest \"D:\\path\\to\\package.zip\"")
        return 2 if not DB_PATH.exists() else 0
    if args.if_needed and not args.force:
        cur = current_signature()
        if cur is not None:
            new = Package(pkg).signature()
            same = (cur.get("path") == new["path"] and cur.get("size") == new["size"]
                    and cur.get("mtime") == new["mtime"] and cur.get("db_schema") == DB_SCHEMA)
            if same:
                print("  Database is up to date.")
                return 0
            if cur.get("db_schema") != DB_SCHEMA:
                reason = "this version stores your data differently"
            else:
                reason = f"a different/newer package was found:\n     {new['path']}"
            print(f"  The database needs rebuilding because {reason}")
            if not args.yes:
                try:
                    ans = input("  Re-ingest now? [Y/n] ").strip().lower()
                except EOFError:
                    ans = "y"
                if ans not in ("", "y", "yes"):
                    print("  Keeping the existing database.")
                    return 0
    build(pkg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
