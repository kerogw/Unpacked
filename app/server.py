"""Unpacked's local web server (127.0.0.1 only, read-only database).

Run with:  py -m app.server [--port 8765] [--no-browser]

Without an imported database it serves the setup page, which finds a data package and imports it.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import mimetypes
import os
import re
import socket
import sqlite3
import statistics
import sys
import threading
import time
import traceback
import webbrowser
import zlib
from collections import Counter, OrderedDict
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import __version__, setup
from .common import APP_NAME, DATA_DIR, DB_PATH, REPO_URL, ROOT, STATIC_DIR, ro_uri, snowflake_ms, synced_folder, utf8_console
from .event_labels import CATEGORIES
from .textstats import prune, tokens
from .tz import Clock

BLOCK = 256
CSV_EVENT_CAP = 200_000

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")

# Fields that appear on (almost) every analytics event; summaries show the others.
COMMON_KEYS = set("""
_day_pt _day_utc _governance_meta _hour_pt _hour_utc _ingest_ts _processor_source _source_job_id
accepted_languages accepted_languages_weighted accessibility_features accessibility_support_enabled
app_arch browser browser_user_agent browser_version cfduid cfduid_signed chosen_locale city
client_app_state client_build_number client_heartbeat_session_id client_launch_id client_performance_cpu
client_performance_memory client_rtc_state client_send_timestamp client_track_timestamp client_uuid
client_version client_viewport_height client_viewport_width country_code cpu_core_count day design_id
detected_locale device device_model_name device_vendor_id domain event_id event_sequence_number
event_source event_type freight_hostname freight_id has_client_mods install_source installation_id_v3
ip isp launch_signature native_build_number os os_arch os_build_revision os_sdk_version os_version
os_version_is_release primary_accepted_language region_code release_channel rendered_locale
system_locale time_zone timestamp uptime_app uptime_process_renderer user_id user_is_authenticated
user_is_bot device_model device_brand device_product device_manufacturer smallest_screen_width
smallest_screen_width_dp device_performance_class soc_name ram_size max_cpu_freq load_id theme
variant location_stack dma_code
""".split())

SUMMARY_FIELDS = {
    "send_message": ["channel_type", "length", "word_count", "num_attachments", "num_urls"],
    "message_edited": ["length", "word_count"],
    "message_deleted": ["length", "word_count", "num_attachments", "urls"],
    "add_reaction": ["emoji_name", "message_id"],
    "join_voice_channel": ["voice_state_count", "video_enabled", "game_name"],
    "leave_voice_channel": ["duration", "max_voice_state_count", "game_name"],
    "voice_disconnect": ["duration", "reason", "ping_average", "hostname"],
    "app_opened": ["opened_from", "uri_host", "theme"],
    "session_start": ["session", "referring_domain"],
    "session_end": ["session"],
    "application_opened": ["application_name", "application_id", "location"],
    "application_closed": ["application_name", "application_id", "activity_duration_s", "total_duration_s"],
    "client_heartbeat": ["client_heartbeat_current_game_name", "is_idle", "is_afk"],
    "guild_joined": ["guild_name", "join_method", "join_type", "guild_size"],
    "leave_guild": ["guild_name", "guild_size"],
    "accepted_instant_invite": ["invite", "guild_size_total"],
    "open_popout": ["type", "application_name"],
    "open_modal": ["type", "application_name"],
    "experiment_user_triggered": ["name", "bucket", "revision"],
    "experiment_guild_triggered": ["name", "bucket", "revision"],
    "ad_decision_stage_decision_v2": ["decision_stage", "result", "stage_reason"],
    "ad_decision_pipeline_decision_v2": ["result", "stage_reason"],
    "hide_suspended_user_content": ["classifications", "hidden", "message_timestamp"],
    "notification_sent": ["notif_type", "channel_type"],
    "update_relationship": ["type", "is_initiator", "mutual_guilds"],
}

CHANNEL_TYPES = {"0": "text", "1": "DM", "2": "voice", "3": "group DM", "4": "category", "5": "announcement",
                 "10": "thread", "11": "thread", "12": "private thread", "13": "stage", "15": "forum",
                 "16": "media"}

PRIVACY_DIMS = {
    "ip": "IP address", "city": "City", "country_code": "Country", "region_code": "Region code",
    "time_zone": "Time zone", "isp": "Internet provider", "os": "Operating system",
    "os_version": "OS version", "browser": "Client / browser", "device": "Device",
    "device_model": "Device model", "client_version": "Client version", "release_channel": "Release channel",
}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# database access
# ---------------------------------------------------------------------------
_local = threading.local()


def db() -> sqlite3.Connection:
    con = getattr(_local, "con", None)
    if con is None:
        if setup.JOB.busy():
            raise ApiError(503, "An import is running. The viewer opens again when it is done.")
        con = sqlite3.connect(ro_uri(DB_PATH), uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = 1")
        con.execute("PRAGMA cache_size = -131072")
        con.execute("PRAGMA mmap_size = 1073741824")
        con.execute("PRAGMA temp_store = MEMORY")
        clock().install(con)
        _local.con = con
    return con


def close_db():
    """Close this thread's connection (after every request, so no handle outlives it)."""
    con = _local.__dict__.pop("con", None)
    if con is not None:
        con.close()


_clock: Clock | None = None
_msg_tz: bool | None = None


def clock() -> Clock:
    """Offsets of the time zones you sent from (see app/tz.py); this PC's zone if unknown."""
    global _clock, _msg_tz
    if _clock is None:
        con = sqlite3.connect(ro_uri(DB_PATH), uri=True)
        try:
            spans = con.execute("SELECT start_ts, off FROM tz_spans").fetchall()
        except sqlite3.Error:
            spans = []
        try:
            _msg_tz = any(r[1] == "tz" for r in con.execute("PRAGMA table_info(messages)"))
        except sqlite3.Error:
            _msg_tz = False
        con.close()
        _clock = Clock(spans)
    return _clock


def msec(alias: str = "") -> str:
    """SQL: local wall-clock seconds of a message, from its own time zone."""
    clock()
    return f"({alias}ts/1000 + {alias}tz*60)" if _msg_tz else f"loc({alias}ts)"


def mt(alias: str = "") -> str:
    """SQL select fragment for a message's own UTC offset (empty for databases built before 1.1)."""
    clock()
    return f"{alias}tz, " if _msg_tz else ""


def lsec(col: str = "ts") -> str:
    """SQL: local wall-clock seconds of any ms column, from the time-zone timeline."""
    return f"loc({col})"


def wall_str(ms, fmt="%Y-%m-%d %H:%M", tz=None) -> str:
    if ms is None:
        return ""
    if tz is not None:
        return (datetime(1970, 1, 1) + timedelta(milliseconds=ms + tz * 60000)).strftime(fmt)
    return clock().wall(ms).strftime(fmt)


DAY_S = 86400
SLACK_MS = 15 * 3600 * 1000  # widest UTC offset, so an index range never cuts off a local day


def day_s(s: str) -> int:
    """'YYYY-MM-DD' -> wall-clock seconds of its midnight."""
    try:
        d = datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        raise ApiError(400, f"bad date '{s}', expected YYYY-MM-DD")
    return int((d - datetime(1970, 1, 1)).total_seconds())


def msg_day_range(alias, frm=None, to=None):
    """WHERE parts selecting messages by their own local date (inclusive days)."""
    w, a = [], []
    if frm:
        lo = day_s(frm)
        w.append(f"{alias}ts >= ? AND {msec(alias)} >= ?")
        a += [lo * 1000 - SLACK_MS, lo]
    if to:
        hi = day_s(to) + DAY_S
        w.append(f"{alias}ts < ? AND {msec(alias)} < ?")
        a += [hi * 1000 + SLACK_MS, hi]
    return w, a


def rows(sql, args=()):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = db().execute(sql, args).fetchone()
    return dict(r) if r else None


def scalar(sql, args=(), default=None):
    r = db().execute(sql, args).fetchone()
    return r[0] if r and r[0] is not None else default


class LRU:
    def __init__(self, size):
        self.size = size
        self.data = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            if key in self.data:
                self.data.move_to_end(key)
                return self.data[key]
        return None

    def put(self, key, value):
        with self.lock:
            self.data[key] = value
            self.data.move_to_end(key)
            while len(self.data) > self.size:
                self.data.popitem(last=False)

    def clear(self):
        with self.lock:
            self.data.clear()


_blobs = LRU(512)
_cache = LRU(256)


def reset_caches():
    """The imported data changed (new import, or deleted): forget everything read from the old database."""
    global _clock, _msg_tz
    _cache.clear()
    _blobs.clear()
    _clock, _msg_tz = None, None
    Ctx.loaded = False
    close_db()


setup.on_data_changed = lambda: reset_caches()


def blob_lines(blob_id: int) -> list[bytes]:
    v = _blobs.get(blob_id)
    if v is None:
        r = db().execute("SELECT data FROM event_blobs WHERE id = ?", (blob_id,)).fetchone()
        v = zlib.decompress(r[0]).split(b"\n") if r else []
        _blobs.put(blob_id, v)
    return v


def raw_event(raw_ref: int) -> bytes | None:
    lines = blob_lines(raw_ref // BLOCK)
    i = raw_ref % BLOCK
    return lines[i] if i < len(lines) else None


def parse_raw(raw_ref):
    line = raw_event(raw_ref)
    if line is None:
        return None, None
    try:
        return json.loads(line), line
    except ValueError:
        return None, line


def cached(key, fn):
    v = _cache.get(key)
    if v is None:
        v = fn()
        _cache.put(key, v)
    return v


# ---------------------------------------------------------------------------
# lookups loaded once
# ---------------------------------------------------------------------------
class Ctx:
    loaded = False

    @classmethod
    def load(cls):
        if cls.loaded:
            return
        cls.meta = {r["key"]: r["value"] for r in rows("SELECT key, value FROM meta")}
        cls.sources = {r["id"]: r for r in rows("SELECT * FROM sources ORDER BY id")}
        cls.types = {r["id"]: r for r in rows("SELECT * FROM event_types")}
        cls.type_by_name = {r["name"]: r["id"] for r in cls.types.values()}
        cls.channels = {r["id"]: r for r in rows(
            "SELECT id, type, kind, display, guild_key, guild_name, other_user FROM channels")}
        cls.guilds = {r["key"]: r for r in rows("SELECT key, id, name, current, owned, icon FROM guilds")}
        cls.guild_name = {k: g["name"] for k, g in cls.guilds.items()}
        for r in rows("SELECT guild_id, guild_name FROM guild_events WHERE guild_name IS NOT NULL AND guild_id IS NOT NULL"):
            cls.guild_name.setdefault(r["guild_id"], r["guild_name"])
        for c in cls.channels.values():
            if c["guild_key"] and c["guild_name"]:
                cls.guild_name.setdefault(c["guild_key"], c["guild_name"])
        cls.apps = {r["id"]: r["name"] for r in rows("SELECT id, name FROM applications")}
        cls.users = {r["id"]: r for r in rows("SELECT * FROM users")}
        # voice/other channel names from exported channels.json of servers you own
        cls.server_channels = {}
        for g in rows("SELECT key, detail FROM guilds WHERE detail IS NOT NULL"):
            try:
                d = json.loads(g["detail"])
            except ValueError:
                continue
            for ch in d.get("channels") or []:
                if isinstance(ch, dict) and ch.get("id"):
                    cls.server_channels[str(ch["id"])] = {"name": ch.get("name"), "guild": g["key"],
                                                          "type": ch.get("type")}
        cls.me = cls.meta.get("user_id")
        # names you gave people and group DMs yourself (data/names.json, never in the database)
        cls.names = load_names()
        for uid, nm in cls.names["users"].items():
            base = cls.users.get(uid) or {"id": uid, "username": None, "global_name": None, "rel_type": None,
                                          "nickname": None, "note": None, "avatar": None, "source": "your names"}
            cls.users[uid] = {**base, "display": nm}
        for c in cls.channels.values():
            if c["kind"] == "dm" and c.get("other_user") in cls.names["users"]:
                c["display"] = cls.names["users"][c["other_user"]]
            if c["id"] in cls.names["channels"]:
                c["display"] = cls.names["channels"][c["id"]]
        cls.loaded = True

    @classmethod
    def renamed(cls, rows_):
        """Apply your own names to channel rows read straight from the database."""
        for r in rows_:
            c = cls.channels.get(str(r.get("id")))
            if c and "display" in r:
                r["display"] = c["display"]
        return rows_

    @classmethod
    def channel_label(cls, cid):
        if not cid:
            return None
        cid = str(cid)
        c = cls.channels.get(cid)
        if c:
            if c["kind"] == "guild":
                return f"#{c['display']}"
            return c["display"]
        sc = cls.server_channels.get(cid)
        if sc and sc.get("name"):
            return f"#{sc['name']}"
        return None

    @classmethod
    def guild_label(cls, gid):
        if not gid:
            return None
        return cls.guild_name.get(str(gid))

    @classmethod
    def src_label(cls, sid):
        s = cls.sources.get(sid)
        return s["label"] if s else str(sid)


NAMES_PATH = DATA_DIR / "names.json"


def load_names() -> dict:
    try:
        d = json.loads(NAMES_PATH.read_text(encoding="utf-8"))
        return {"users": dict(d.get("users") or {}), "channels": dict(d.get("channels") or {})}
    except (OSError, ValueError, AttributeError):
        return {"users": {}, "channels": {}}


def api_names_set(body: dict):
    """POST /api/names {kind: user|channel, id, name}: name someone yourself; an empty name removes it."""
    kind, ident, name = body.get("kind"), str(body.get("id") or ""), (body.get("name") or "").strip()
    if kind not in ("user", "channel") or not re.fullmatch(r"\d{5,25}", ident):
        raise ApiError(400, "kind must be user or channel, id a Discord id")
    if len(name) > 100:
        raise ApiError(400, "name is too long")
    names = load_names()
    bucket = names["users" if kind == "user" else "channels"]
    if name:
        bucket[ident] = name
    else:
        bucket.pop(ident, None)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = NAMES_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(NAMES_PATH)
    Ctx.loaded = False
    _cache.clear()
    return {"ok": True, "names": names}


def _setup_call(fn, *args):
    try:
        return fn(*args)
    except setup.SetupError as e:
        raise ApiError(400, str(e))


def api_setup_status(q):
    return setup.status()


def api_setup_packages(q):
    return {"packages": setup.scan_packages()}


def api_setup_share(q):
    name, body = setup.share_zip()
    return FileResponse(name, body, "application/zip")


def api_setup_inspect(body: dict):
    return _setup_call(setup.inspect, str(body.get("path") or ""))


def api_setup_import(body: dict):
    path = _setup_call(setup.clean_path, str(body.get("path") or ""))
    return _setup_call(setup.JOB.start, path)


def api_setup_demo(body: dict):
    return _setup_call(setup.start_demo)


def api_setup_cancel(body: dict):
    setup.JOB.cancel()
    return {"ok": True}


def api_setup_delete(body: dict):
    if body.get("confirm") != "delete":
        raise ApiError(400, "confirmation missing")
    return _setup_call(setup.JOB.delete_data)


def api_setup_stop(body: dict):
    """Stop the program (the Stop button on the setup page)."""
    setup.JOB.cancel()
    httpd = Handler.httpd
    if httpd is not None:
        threading.Timer(0.3, httpd.shutdown).start()
    return {"ok": True}


POST_ROUTES = {"/api/names": api_names_set, "/api/setup/inspect": api_setup_inspect,
               "/api/setup/import": api_setup_import, "/api/setup/demo": api_setup_demo,
               "/api/setup/cancel": api_setup_cancel, "/api/setup/delete": api_setup_delete,
               "/api/setup/stop": api_setup_stop}
SETUP_ROUTES = {"/api/setup/status": api_setup_status, "/api/setup/packages": api_setup_packages,
                "/api/setup/share": api_setup_share}


# ---------------------------------------------------------------------------
# parameter helpers
# ---------------------------------------------------------------------------
def qp(q, name, default=None):
    v = q.get(name)
    if not v:
        return default
    v = v[0].strip()
    return v if v != "" else default


def qint(q, name, default=None, lo=None, hi=None):
    v = qp(q, name)
    if v is None:
        return default
    try:
        n = int(v)
    except ValueError:
        raise ApiError(400, f"'{name}' must be a number")
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def day_to_ms(s: str, end=False) -> int:
    """UTC ms of a local midnight (the next one with end=True)."""
    secs = day_s(s) + (DAY_S if end else 0)
    return clock().from_wall(datetime(1970, 1, 1) + timedelta(seconds=secs))


def ms_to_day(ms):
    return wall_str(ms, "%Y-%m-%d") if ms is not None else None


def period_expr(sec: str, bucket: str) -> str:
    """Bucket SQL for a local-seconds expression (see msec / lsec)."""
    base = f"{sec}, 'unixepoch'"
    if bucket == "day":
        return f"date({base})"
    if bucket == "week":
        return f"date({base}, '-6 days', 'weekday 1')"
    if bucket == "year":
        return f"strftime('%Y', {base})"
    return f"strftime('%Y-%m', {base})"


def day_period_expr(daycol: str, bucket: str) -> str:
    """Same buckets, starting from a 'YYYY-MM-DD' text column."""
    if bucket == "day":
        return daycol
    if bucket == "week":
        return f"date({daycol}, '-6 days', 'weekday 1')"
    if bucket == "year":
        return f"substr({daycol}, 1, 4)"
    return f"substr({daycol}, 1, 7)"


def fill_periods(data: dict, bucket: str, keys=None):
    """Zero-fill a {period: value} dict between its min and max period."""
    if not data:
        return []
    ks = sorted(data)
    start, end = ks[0], ks[-1]
    out = []
    if bucket == "month":
        y, m = int(start[:4]), int(start[5:7])
        ey, em = int(end[:4]), int(end[5:7])
        while (y, m) <= (ey, em):
            k = f"{y:04d}-{m:02d}"
            out.append(k)
            m += 1
            if m == 13:
                y, m = y + 1, 1
    elif bucket == "year":
        out = [str(y) for y in range(int(start), int(end) + 1)]
    else:
        step = 7 if bucket == "week" else 1
        d = datetime.strptime(start, "%Y-%m-%d")
        e = datetime.strptime(end, "%Y-%m-%d")
        while d <= e:
            out.append(d.strftime("%Y-%m-%d"))
            d += timedelta(days=step)
    zero = 0 if keys is None else {k: 0 for k in keys}
    return [{"period": k, "value": data.get(k, zero)} for k in out]


def bucket_param(q, default="month"):
    b = qp(q, "bucket", default)
    if b not in ("day", "week", "month", "year"):
        raise ApiError(400, "bucket must be day, week, month or year")
    return b


def table(columns, data, **extra):
    """Table payload: columns = [(key, label, kind)], data = list of dicts."""
    out = {"columns": [{"key": c[0], "label": c[1], "kind": c[2] if len(c) > 2 else "text"} for c in columns],
           "rows": data}
    out.update(extra)
    return out


# ---------------------------------------------------------------------------
# meta / overview
# ---------------------------------------------------------------------------
def api_meta(q):
    Ctx.load()
    m = Ctx.meta
    pkg = json.loads(m.get("package", "{}"))
    return {
        "app_version": __version__,
        "app": {"name": APP_NAME, "version": __version__, "repo": REPO_URL},
        "demo": bool(setup.db_state().get("demo")),
        "missing_logs": missing_logs(),
        "package": pkg,
        "package_name": m.get("package_name"),
        "ingested_at": int(m.get("ingested_at", 0)),
        "ingest_seconds": float(m.get("ingest_seconds", 0)),
        "user_id": m.get("user_id"),
        "messages": int(m.get("messages", 0)),
        "events": int(m.get("events", 0)),
        "sources": [{"id": s["id"], "name": s["name"], "label": s["label"], "present": bool(s["present"]),
                     "files": s["files"], "bytes": s["bytes"], "events": s["events"],
                     "folder_events": s["folder_events"], "unique_events": s["unique_events"],
                     "first_ts": s["first_ts"], "last_ts": s["last_ts"]} for s in Ctx.sources.values()],
        "categories": CATEGORIES,
        "report": json.loads(m.get("report", "{}")),
        "timezone": time.strftime("%Z"),
        # time zones you sent from: [[start_ms, utc_offset_min], ...]; empty = this PC's zone
        "tz": {"mode": "sender" if clock().sender else "pc", "zones": int(m.get("tz_zones") or 0),
               "matched": int(m.get("tz_matched") or 0),
               "spans": [[s, o] for s, o in zip(clock().starts, clock().offs)]},
    }


def missing_logs() -> list[str]:
    """Opt-out Activity folders (analytics, modelling) that this package doesn't have."""
    Ctx.load()
    return [s["name"] for s in Ctx.sources.values() if s["name"] in ("analytics", "modelling") and not s["present"]]


def load_doc(path, default=None):
    r = one("SELECT kind, content FROM docs WHERE lower(path) = lower(?)", (path,))
    if not r:
        return default
    if r["kind"] == "json":
        try:
            return json.loads(r["content"])
        except ValueError:
            return default
    return r["content"]


def user_json():
    return cached("user.json", lambda: load_doc("Account/user.json", {}) or {})


# Account flags that Discord shows as public badges on anyone's profile. Only these reach the
# profile cards, which people screenshot and share. Everything else in user.json `flags` is
# internal or security state (MFA_SMS says the account can be recovered by text message, a
# SIM-swap target) and appears only on the blurred "What Discord knows" page.
PROFILE_BADGES = {
    "STAFF": "Discord Staff", "PARTNER": "Partnered Server Owner", "HYPESQUAD": "HypeSquad Events",
    "HYPESQUAD_ONLINE_HOUSE_1": "HypeSquad Bravery", "HYPESQUAD_ONLINE_HOUSE_2": "HypeSquad Brilliance",
    "HYPESQUAD_ONLINE_HOUSE_3": "HypeSquad Balance", "BUG_HUNTER_LEVEL_1": "Bug Hunter",
    "BUG_HUNTER_LEVEL_2": "Bug Hunter (gold)", "PREMIUM_EARLY_SUPPORTER": "Early Supporter",
    "VERIFIED_DEVELOPER": "Early Verified Bot Developer", "CERTIFIED_MODERATOR": "Moderator Programs Alumni",
    "ACTIVE_DEVELOPER": "Active Developer",
}


def profile_badges(flags) -> list[dict]:
    return [{"flag": f, "label": PROFILE_BADGES[f]} for f in flags or [] if f in PROFILE_BADGES]


def api_overview(q):
    Ctx.load()
    u = user_json()
    uid = u.get("id") or Ctx.me
    created = snowflake_ms(uid) if uid else None
    avatar = scalar("SELECT path FROM media WHERE lower(path) = 'account/avatar.png'") or \
        scalar("SELECT path FROM media WHERE lower(path) LIKE 'account/avatar.%'")
    msg = one("""SELECT COUNT(*) n, MIN(ts) first_ts, MAX(ts) last_ts, SUM(n_att > 0) with_att,
                 SUM(n_att) atts, AVG(length) avg_len, SUM(length) chars FROM messages""") or {}
    ch = one("""SELECT SUM(kind='dm' AND n_msgs>0) dms, SUM(kind='group_dm' AND n_msgs>0) groups,
                SUM(kind='guild' AND n_msgs>0) guild_channels, COUNT(*) folders FROM channels""") or {}
    servers = one("""SELECT SUM(current=1) current, SUM(current=0) former,
                     SUM(owned=1) owned FROM guilds""") or {}
    servers_with_msgs = scalar("SELECT COUNT(DISTINCT guild_key) FROM channels WHERE kind='guild' AND n_msgs>0", default=0)
    sizes = rows("""SELECT folder, SUM(size) size, SUM(packed) packed, COUNT(*) files FROM package_files
                    GROUP BY folder ORDER BY size DESC""")
    unique_events = scalar("SELECT SUM(unique_events) FROM sources", default=0)
    sent_events = scalar("""SELECT SUM(nu) FROM event_daily WHERE type_id = ?""",
                         (Ctx.type_by_name.get("send_message", -1),), default=0)
    months = rows(f"SELECT {period_expr(msec(), 'month')} period, COUNT(*) value FROM messages GROUP BY period")
    timeline = fill_periods({r["period"]: r["value"] for r in months}, "month")
    top = Ctx.renamed(rows("""SELECT id, kind, display, guild_name, n_msgs FROM channels WHERE n_msgs > 0
                  ORDER BY n_msgs DESC LIMIT 8"""))
    ips = scalar("SELECT COUNT(DISTINCT ip) FROM fingerprints WHERE ip IS NOT NULL", default=0)
    cities = scalar("SELECT COUNT(DISTINCT city) FROM fingerprints WHERE city IS NOT NULL", default=0)
    devices = scalar("SELECT COUNT(DISTINCT coalesce(device_model, device)) FROM fingerprints WHERE coalesce(device_model, device) IS NOT NULL", default=0)
    rel = Counter(r.get("type") for r in u.get("relationships") or [])
    return {
        "user": {"id": uid, "username": u.get("username"), "global_name": u.get("global_name"),
                 "avatar": avatar, "created_ms": created, "premium_until": u.get("premium_until"),
                 "badges": profile_badges(u.get("flags")), "legacy_username": (u.get("user_profile_metadata") or {}).get("legacy_username")},
        "messages": msg, "channels": ch, "servers": {**servers, "with_messages": servers_with_msgs},
        "sizes": sizes, "timeline": timeline, "top_channels": top,
        "activity": {"unique_events": unique_events, "send_message_events": sent_events,
                     "ips": ips, "cities": cities, "devices": devices,
                     "sources": [{"label": s["label"], "present": bool(s["present"]), "events": s["folder_events"],
                                  "bytes": s["bytes"]} for s in Ctx.sources.values()]},
        "relationships": dict(rel),
    }


def api_report(q):
    Ctx.load()
    rep = json.loads(Ctx.meta.get("report", "{}"))
    unhandled = rows("SELECT path, size FROM package_files WHERE handled = 0 ORDER BY size DESC LIMIT 200")
    return {**rep, "unhandled_files": unhandled}


# ---------------------------------------------------------------------------
# messages
# ---------------------------------------------------------------------------
def msg_where(q, alias="m"):
    w, a = [], []
    if qp(q, "channel"):
        w.append(f"{alias}.channel_id = ?")
        a.append(qp(q, "channel"))
    if qp(q, "guild"):
        w.append(f"{alias}.guild_key = ?")
        a.append(qp(q, "guild"))
    kind = qp(q, "kind")
    if kind in ("dm", "group_dm", "guild"):
        w.append(f"{alias}.kind = ?")
        a.append(kind)
    dw, da = msg_day_range(alias + ".", qp(q, "from"), qp(q, "to"))
    w += dw
    a += da
    att = qp(q, "has_att")
    if att == "1":
        w.append(f"{alias}.n_att > 0")
    elif att == "0":
        w.append(f"{alias}.n_att = 0")
    return w, a


def where_sql(w):
    return (" WHERE " + " AND ".join(w)) if w else ""


def has_msg_filter(q):
    return any(qp(q, k) for k in ("channel", "guild", "kind", "from", "to", "has_att"))


def api_messages_tree(q):
    Ctx.load()
    chans = Ctx.renamed(rows("""SELECT id, type, kind, display, guild_key, guild_name, other_user, icon,
                    n_msgs, n_att, first_ts, last_ts FROM channels ORDER BY last_ts DESC"""))
    guilds = {g["key"]: g for g in rows("SELECT key, id, name, current, owned, icon FROM guilds")}
    servers: dict[str, dict] = {}
    dms, groups = [], []
    for c in chans:
        c["id"] = str(c["id"])
        if c["kind"] == "dm":
            dms.append(c)
        elif c["kind"] == "group_dm":
            groups.append(c)
        else:
            key = c["guild_key"] or "former:(unknown server)"
            g = guilds.get(key) or {"key": key, "name": c["guild_name"] or key, "current": 0, "owned": 0, "icon": None}
            s = servers.setdefault(key, {"key": key, "name": g.get("name") or c["guild_name"], "current": g.get("current", 0),
                                         "owned": g.get("owned", 0), "icon": g.get("icon"), "n_msgs": 0,
                                         "last_ts": None, "channels": []})
            s["channels"].append(c)
            s["n_msgs"] += c["n_msgs"] or 0
            if c["last_ts"] and (s["last_ts"] is None or c["last_ts"] > s["last_ts"]):
                s["last_ts"] = c["last_ts"]
    for s in servers.values():
        s["channels"].sort(key=lambda c: -(c["n_msgs"] or 0))
    order = sorted(servers.values(), key=lambda s: (-(s["current"] or 0), -(s["last_ts"] or 0)))
    return {"servers": order, "dms": dms, "groups": groups}


def msg_out(r):
    return {"id": str(r["id"]), "channel_id": r["channel_id"], "ts": r["ts"], "tz": r.get("tz"), "content": r["content"],
            "attachments": r["attachments"].split() if r["attachments"] else []}


def api_messages_list(q):
    Ctx.load()
    cid = qp(q, "channel")
    if not cid:
        raise ApiError(400, "channel is required")
    limit = qint(q, "limit", 80, 1, 500)
    cols = f"id, channel_id, ts, {mt()}content, attachments"
    if qp(q, "around"):
        mid = int(qp(q, "around"))
        before = rows(f"SELECT {cols} FROM messages WHERE channel_id=? AND id<? ORDER BY id DESC LIMIT ?",
                      (cid, mid, limit // 2))
        after = rows(f"SELECT {cols} FROM messages WHERE channel_id=? AND id>=? ORDER BY id ASC LIMIT ?",
                     (cid, mid, limit // 2))
        data = list(reversed(before)) + after
    elif qp(q, "date"):
        ts = day_to_ms(qp(q, "date"))
        before = rows(f"SELECT {cols} FROM messages WHERE channel_id=? AND ts<? ORDER BY ts DESC, id DESC LIMIT ?",
                      (cid, ts, 10))
        after = rows(f"SELECT {cols} FROM messages WHERE channel_id=? AND ts>=? ORDER BY ts ASC, id ASC LIMIT ?",
                     (cid, ts, limit))
        data = list(reversed(before)) + after
    elif qp(q, "after"):
        data = rows(f"SELECT {cols} FROM messages WHERE channel_id=? AND id>? ORDER BY id ASC LIMIT ?",
                    (cid, int(qp(q, "after")), limit))
    else:
        if qp(q, "before"):
            data = rows(f"SELECT {cols} FROM messages WHERE channel_id=? AND id<? ORDER BY id DESC LIMIT ?",
                        (cid, int(qp(q, "before")), limit))
        else:
            data = rows(f"SELECT {cols} FROM messages WHERE channel_id=? ORDER BY id DESC LIMIT ?", (cid, limit))
        data.reverse()
    chan = one("SELECT * FROM channels WHERE id = ?", (cid,))
    if chan:
        Ctx.renamed([chan])
        chan["named_by_you"] = bool(Ctx.names["channels"].get(cid) or Ctx.names["users"].get(chan.get("other_user") or ""))
        chan["guild_label"] = Ctx.guild_label(chan["guild_key"])
        chan["recipients"] = json.loads(chan["recipients"]) if chan["recipients"] else []
        chan["recipient_names"] = [Ctx.users[r]["display"] if r in Ctx.users else r for r in chan["recipients"]
                                   if r != Ctx.me]
    oldest = scalar("SELECT MIN(id) FROM messages WHERE channel_id = ?", (cid,))
    newest = scalar("SELECT MAX(id) FROM messages WHERE channel_id = ?", (cid,))
    out = [msg_out(r) for r in data]
    return {"channel": chan, "messages": out,
            "has_older": bool(out) and oldest is not None and int(out[0]["id"]) > oldest,
            "has_newer": bool(out) and newest is not None and int(out[-1]["id"]) < newest}


def api_mentions(q):
    """Resolve <@id>, <#id> mentions for the chat reader."""
    Ctx.load()
    ids = (qp(q, "ids") or "").split(",")[:200]
    out = {}
    for i in ids:
        if i in Ctx.users:
            out[i] = {"type": "user", "name": Ctx.users[i]["display"]}
        elif i == Ctx.me:
            out[i] = {"type": "user", "name": "you"}
        elif Ctx.channel_label(i):
            out[i] = {"type": "channel", "name": Ctx.channel_label(i)}
    return out


FTS_SPECIAL = re.compile(r'["*()]|\b(AND|OR|NOT|NEAR)\b')


def fts_query(text: str) -> str:
    text = text.strip()
    if FTS_SPECIAL.search(text):
        return text  # advanced syntax, used as-is
    parts = re.findall(r"\w+", text, re.UNICODE)
    if not parts:
        raise ApiError(400, "search needs at least one word")
    return " ".join(f'"{p}"' for p in parts)


# ---- Discord-style search operators -------------------------------------------------
OP_KEYS = ("in", "server", "has", "before", "after", "during", "on", "mentions", "is")
OP_RX = re.compile(r'(?<![^\s(])(' + "|".join(OP_KEYS) + r')\s*:\s*(?:"([^"]*)"|(\S+))', re.I)
HAS_VALUES = {
    "image": ("png", "jpg", "jpeg", "gif", "webp", "bmp", "heic", "avif"),
    "video": ("mp4", "mov", "webm", "mkv", "avi", "m4v"),
    "audio": ("mp3", "ogg", "wav", "m4a", "flac", "opus", "aac"),
    "file": None, "attachment": None, "link": None, "mention": None, "emoji": None,
}
IS_VALUES = {"dm": "dm", "group": "group_dm", "groupdm": "group_dm", "group_dm": "group_dm", "server": "guild", "guild": "guild"}


def _norm(v: str) -> str:
    return re.sub(r"\s+", " ", (v or "").strip().lower().lstrip("#@"))


def parse_ops(text: str):
    """Split 'word in:general has:image' into the plain search text and [(key, value), ...]."""
    ops = [(m.group(1).lower(), m.group(2) if m.group(2) is not None else m.group(3)) for m in OP_RX.finditer(text or "")]
    rest = OP_RX.sub(" ", text or "").strip()
    return re.sub(r"\s{2,}", " ", rest), ops


def _day_ok(v):
    return bool(re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", v))


def _span(v):
    """'2024' / '2024-05' / '2024-05-03' -> first and last day."""
    if len(v) == 4:
        return f"{v}-01-01", f"{v}-12-31"
    if len(v) == 7:
        y, m = map(int, v.split("-"))
        nxt = datetime(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        return f"{v}-01", nxt.strftime("%Y-%m-%d")
    return v, v


def ops_where(ops, alias="m."):
    """WHERE parts for the operators; unknown names give a notice instead of an error."""
    w, a, notes = [], [], []

    def ids_in(col, ids):
        w.append(f"{alias}{col} IN ({','.join('?' * len(ids))})")
        a.extend(ids)

    for key, raw in ops:
        v = _norm(raw)
        if key == "in":
            exact = [cid for cid, c in Ctx.channels.items() if _norm(Ctx.channel_label(cid) or c.get("display") or "") == v]
            ids = exact or [cid for cid, c in Ctx.channels.items() if v and v in _norm(Ctx.channel_label(cid) or c.get("display") or "")]
            if ids:
                ids_in("channel_id", ids[:500])
            else:
                w.append("0"); notes.append(f"No conversation is called \u201c{raw}\u201d.")
        elif key == "server":
            gs = rows("SELECT key, name FROM guilds")
            exact = [g["key"] for g in gs if _norm(g["name"] or "") == v]
            keys = exact or [g["key"] for g in gs if v and v in _norm(g["name"] or "")]
            if keys:
                ids_in("guild_key", keys)
            else:
                w.append("0"); notes.append(f"No server is called \u201c{raw}\u201d.")
        elif key == "has":
            if v not in HAS_VALUES:
                notes.append(f"has:{raw} is not known; use one of " + ", ".join(HAS_VALUES) + ".")
                continue
            exts = HAS_VALUES[v]
            if exts:
                w.append("(" + " OR ".join(f"lower({alias}attachments) LIKE ?" for _ in exts) + ")")
                a.extend(f"%.{e}%" for e in exts)
            elif v in ("file", "attachment"):
                w.append(f"{alias}n_att > 0")
            elif v == "link":
                w.append(f"instr({alias}content, 'http') > 0")
            elif v == "mention":
                w.append(f"instr({alias}content, '<@') > 0")
            elif v == "emoji":
                w.append(f"{alias}n_emoji > 0")
        elif key in ("before", "after", "during", "on"):
            if not _day_ok(v):
                notes.append(f"{key}:{raw} needs a date like 2024, 2024-05 or 2024-05-03.")
                continue
            first, last = _span(v)
            if key == "before":
                dw, da = msg_day_range(alias, None, (datetime.strptime(first, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d"))
            elif key == "after":
                dw, da = msg_day_range(alias, (datetime.strptime(last, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d"), None)
            else:
                dw, da = msg_day_range(alias, first, last)
            w += dw; a += da
        elif key == "mentions":
            uids = [uid for uid, u in Ctx.users.items()
                    if v in {_norm(u.get(k) or "") for k in ("display", "username", "global_name", "nickname")}]
            if not uids and re.fullmatch(r"\d{15,25}", v):
                uids = [v]
            if uids:
                parts = []
                for uid in uids[:50]:
                    parts += [f"instr({alias}content, ?) > 0", f"instr({alias}content, ?) > 0"]
                    a += [f"<@{uid}>", f"<@!{uid}>"]
                w.append("(" + " OR ".join(parts) + ")")
            else:
                w.append("0"); notes.append(f"Nobody called \u201c{raw}\u201d is in your friends, notes or DMs.")
        elif key == "is":
            kind = IS_VALUES.get(v)
            if kind:
                w.append(f"{alias}kind = ?"); a.append(kind)
            else:
                notes.append(f"is:{raw} is not known; use is:dm, is:group or is:server.")
    return w, a, notes


def search_query(q, alias="m"):
    """Shared by search and its timeline: (plain text, where, args, notices)."""
    text, ops = parse_ops(qp(q, "q") or "")
    w, a = msg_where(q, alias)
    ow, oa, notes = ops_where(ops, alias + ".")
    return text, w + ow, a + oa, notes


def api_messages_suggest(q):
    """Autocomplete values for one operator (in:, server:, mentions:, has:, is:)."""
    Ctx.load()
    key = (qp(q, "key") or "").lower()
    pre = _norm(qp(q, "prefix") or "")
    out = []
    if key == "in":
        seen = set()
        for r in rows("SELECT id, kind, guild_key, n_msgs FROM channels WHERE n_msgs > 0 ORDER BY n_msgs DESC"):
            label = Ctx.channel_label(r["id"]) or r["id"]
            if label in seen or (pre and pre not in _norm(label)):
                continue
            seen.add(label)
            where = {"dm": "DM", "group_dm": "Group DM"}.get(r["kind"], Ctx.guild_label(r["guild_key"]) or "Server")
            out.append({"value": label, "sub": f"{where} · {r['n_msgs']:,} messages", "rank": (not _norm(label).startswith(pre),)})
        out.sort(key=lambda o: o["rank"])  # stable: keeps the busiest first
    elif key == "server":
        for g in rows("SELECT g.key, g.name, SUM(c.n_msgs) n FROM guilds g JOIN channels c ON c.guild_key = g.key GROUP BY g.key ORDER BY n DESC"):
            if g["n"] and (not pre or pre in _norm(g["name"] or "")):
                out.append({"value": g["name"], "sub": f"{g['n']:,} messages", "rank": (not _norm(g["name"] or "").startswith(pre),)})
        out.sort(key=lambda o: o["rank"])
    elif key == "mentions":
        for uid, u in Ctx.users.items():
            name = u.get("display") or u.get("username")
            if name and name != uid and (not pre or pre in _norm(name) or pre in _norm(u.get("username") or "")):
                out.append({"value": name, "sub": u.get("username") or "", "rank": (not _norm(name).startswith(pre), name.lower())})
        out.sort(key=lambda o: o["rank"])
    elif key == "has":
        out = [{"value": k, "sub": "attachment type" if HAS_VALUES[k] else ""} for k in HAS_VALUES if k.startswith(pre)]
    elif key == "is":
        out = [{"value": k, "sub": d} for k, d in (("dm", "direct messages"), ("group", "group DMs"), ("server", "server channels")) if k.startswith(pre)]
    for o in out:
        o.pop("rank", None)
    return {"key": key, "values": out[:12]}


def api_messages_search_timeline(q):
    """How often the search matched: per month (or other bucket) and per conversation."""
    Ctx.load()
    text, w, a, notes = search_query(q)
    bucket = bucket_param(q)
    if text:
        base = f"FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid WHERE messages_fts MATCH ?{' AND ' + ' AND '.join(w) if w else ''}"
        args = [fts_query(text)] + a
    else:
        base = "FROM messages m" + where_sql(w)
        args = a
    try:
        tl = rows(f"SELECT {period_expr(msec('m.'), bucket)} period, COUNT(*) value {base} GROUP BY period", args)
        by = rows(f"SELECT m.channel_id, COUNT(*) n {base} GROUP BY m.channel_id ORDER BY n DESC LIMIT 15", args)
    except sqlite3.OperationalError:
        return {"timeline": table([("period", "Period"), ("value", "Matches", "num")], [], bucket=bucket), "by_channel": []}
    for r in by:
        c = Ctx.channels.get(r["channel_id"]) or {}
        r["name"] = Ctx.channel_label(r["channel_id"]) or r["channel_id"]
        r["where"] = {"dm": "DM", "group_dm": "Group DM"}.get(c.get("kind"), Ctx.guild_label(c.get("guild_key")) or "Server")
    return {"timeline": table([("period", "Period"), ("value", "Matches", "num")],
                              fill_periods({r["period"]: r["value"] for r in tl if r["period"]}, bucket), bucket=bucket),
            "by_channel": by}


SEARCH_COLUMNS = [("time", "Time", "time"), ("server", "Where"), ("channel", "Channel"),
                  ("content", "Message", "message"), ("attachments", "Attachments", "links")]


def api_messages_search(q):
    Ctx.load()
    text, w, a, op_notes = search_query(q)
    page = qint(q, "page", 1, 1)
    size = qint(q, "size", 50, 1, 200)
    sort = qp(q, "sort", "relevance" if text else "newest")
    export = qp(q, "format") == "csv"
    if export:
        size, page = 1_000_000, 1
    order = {"newest": "m.ts DESC", "oldest": "m.ts ASC", "relevance": "rank"}.get(sort, "m.ts DESC")
    if text and not re.search(r"\w", text, re.UNICODE):
        return table(SEARCH_COLUMNS, [], total=0, page=1, size=size, notice="Type at least one word to search for.")
    if not text and not w:
        return table(SEARCH_COLUMNS, [], total=0, page=1, size=size, notice=" ".join(op_notes) or None)
    MT = mt("m.")
    if text:
        match = fts_query(text)
        base = f"""FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid
                   WHERE messages_fts MATCH ?{' AND ' + ' AND '.join(w) if w else ''}"""
        args = [match] + a
        sel = (f"SELECT m.id, m.channel_id, m.ts, {MT}m.content, m.attachments, m.n_att, "
               "snippet(messages_fts, 0, char(2), char(3), '…', 40) AS snip ")
        if order == "rank":
            order = "rank"
    else:
        base = "FROM messages m" + where_sql(w)
        args = a
        sel = f"SELECT m.id, m.channel_id, m.ts, {MT}m.content, m.attachments, m.n_att, NULL AS snip "
        if order == "rank":
            order = "m.ts DESC"
    note = " ".join(op_notes) or None
    try:
        total = scalar(f"SELECT COUNT(*) {base}", args, 0)
        data = rows(f"{sel} {base} ORDER BY {order} LIMIT ? OFFSET ?", args + [size, (page - 1) * size])
    except sqlite3.OperationalError as ex:
        words = re.findall(r"\w+", text or "", re.UNICODE)
        if not text or not words:
            raise ApiError(400, f"Search syntax not understood: {ex}")
        # advanced syntax that SQLite could not parse: retry as plain words
        args[0] = " ".join(f'"{w}"' for w in words)
        note = "Your search used operators SQLite could not parse, so it was run as plain words: " + " ".join(words)
        total = scalar(f"SELECT COUNT(*) {base}", args, 0)
        data = rows(f"{sel} {base} ORDER BY {order} LIMIT ? OFFSET ?", args + [size, (page - 1) * size])
    out = []
    for r in data:
        c = Ctx.channels.get(r["channel_id"]) or {}
        out.append({"id": str(r["id"]), "channel_id": r["channel_id"], "ts": r["ts"],
                    "time": wall_str(r["ts"], "%Y-%m-%d %H:%M:%S", r.get("tz")), "tz": r.get("tz"),
                    "channel": Ctx.channel_label(r["channel_id"]) or r["channel_id"],
                    "server": Ctx.guild_label(c.get("guild_key")) if c.get("kind") == "guild" else
                    ("Direct message" if c.get("kind") == "dm" else "Group DM"),
                    "content": r["content"], "snippet": r["snip"],
                    "attachments": r["attachments"] or "", "n_att": r["n_att"]})
    return table(SEARCH_COLUMNS, out, total=total, page=page, size=size, notice=note)


def api_messages_timeline(q):
    bucket = bucket_param(q)
    w, a = msg_where(q, "m")
    data = rows(f"SELECT {period_expr(msec('m.'), bucket)} period, COUNT(*) value FROM messages m{where_sql(w)} GROUP BY period", a)
    series = fill_periods({r["period"]: r["value"] for r in data}, bucket)
    return table([("period", "Period"), ("value", "Messages", "num")], series, bucket=bucket)


def api_messages_heatmap(q):
    w, a = msg_where(q, "m")
    data = rows(f"""SELECT CAST(strftime('%w', {msec('m.')}, 'unixepoch') AS INTEGER) dow,
                    CAST(strftime('%H', {msec('m.')}, 'unixepoch') AS INTEGER) hour, COUNT(*) n
                    FROM messages m{where_sql(w)} GROUP BY dow, hour""", a)
    return heatmap_payload(data, "Messages")


def heatmap_payload(data, label):
    grid = [[0] * 24 for _ in range(7)]
    for r in data:
        if r["dow"] is not None and r["hour"] is not None:  # rows without a time can't be placed
            grid[r["dow"]][r["hour"]] += r["n"]
    # Monday-first rows
    order = [1, 2, 3, 4, 5, 6, 0]
    names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    out_rows = [{"day": names[d], **{f"h{h:02d}": grid[d][h] for h in range(24)}} for d in order]
    return {"grid": [grid[d] for d in order], "days": [names[d][:3] for d in order], "label": label,
            "columns": [{"key": "day", "label": "Day", "kind": "text"}] +
                       [{"key": f"h{h:02d}", "label": f"{h:02d}:00", "kind": "num"} for h in range(24)],
            "rows": out_rows}


def api_messages_top(q):
    Ctx.load()
    by = qp(q, "by", "channel")
    limit = qint(q, "limit", 25, 1, 5000)
    w, a = msg_where(q, "m")
    if by == "server":
        w2 = w + ["m.kind = 'guild'"]
        data = rows(f"""SELECT m.guild_key key, COUNT(*) n, SUM(m.length) chars, MIN(m.ts) first_ts, MAX(m.ts) last_ts
                        FROM messages m{where_sql(w2)} GROUP BY m.guild_key ORDER BY n DESC LIMIT ?""", a + [limit])
        for r in data:
            r["name"] = Ctx.guild_label(r["key"]) or r["key"]
            r["where"] = "Server" if not str(r["key"]).startswith("former:") else "Former server"
    else:
        if by in ("dm", "group_dm", "guild"):
            w = w + ["m.kind = ?"]
            a = a + [by]
        data = rows(f"""SELECT m.channel_id key, COUNT(*) n, SUM(m.length) chars, MIN(m.ts) first_ts, MAX(m.ts) last_ts
                        FROM messages m{where_sql(w)} GROUP BY m.channel_id ORDER BY n DESC LIMIT ?""", a + [limit])
        for r in data:
            c = Ctx.channels.get(r["key"]) or {}
            r["name"] = Ctx.channel_label(r["key"]) or r["key"]
            r["where"] = {"dm": "DM", "group_dm": "Group DM"}.get(c.get("kind"), Ctx.guild_label(c.get("guild_key")) or "Server")
    for r in data:
        r["first"] = ms_to_day(r.pop("first_ts"))
        r["last"] = ms_to_day(r.pop("last_ts"))
        r["avg_len"] = round((r["chars"] or 0) / r["n"], 1) if r["n"] else 0
    return table([("name", "Name"), ("where", "Where"), ("n", "Messages", "num"), ("avg_len", "Avg. length", "num"),
                  ("first", "First"), ("last", "Last")], data)


def message_texts(q):
    w, a = msg_where(q, "m")
    return db().execute(f"SELECT content FROM messages m{where_sql(w)}", a)


def word_emoji_counts(q):
    key = ("wordsemoji", tuple(sorted((k, v[0]) for k, v in q.items() if k in ("channel", "guild", "kind", "from", "to", "has_att"))))

    def compute():
        words, emoji = Counter(), Counter()
        for (content,) in message_texts(q):
            tokens(content, words, emoji)
        return words, emoji
    return cached(key, compute)


def phrase_counts(q):
    key = ("phrases", tuple(sorted((k, v[0]) for k, v in q.items() if k in ("channel", "guild", "kind", "from", "to", "has_att"))))

    def compute():
        phrases = Counter()
        for (content,) in message_texts(q):
            tokens(content, None, None, phrases)
            prune(phrases)
        return phrases
    return cached(key, compute)


def api_messages_phrases(q):
    """Your most-used 2- or 3-word phrases (uncensored; only all-filler phrases are left out)."""
    limit = qint(q, "limit", 30, 1, 2000)
    n = qint(q, "words", 2, 2, 3)
    if has_msg_filter(q) or not has_table("phrase_counts"):
        ph = phrase_counts(q)
        data = [{"phrase": k, "n": v} for k, v in ph.most_common() if k.count(" ") == n - 1 and v > 1][:limit]
    else:
        data = rows("SELECT phrase, n FROM phrase_counts WHERE words = ? ORDER BY n DESC LIMIT ?", (n, limit))
    return table([("phrase", "Phrase"), ("n", "Uses", "num")], data)


def api_messages_words(q):
    limit = qint(q, "limit", 50, 1, 5000)
    if has_msg_filter(q):
        words, _ = word_emoji_counts(q)
        data = [{"word": k, "n": v} for k, v in words.most_common(limit)]
    else:
        data = rows("SELECT word, n FROM word_counts ORDER BY n DESC LIMIT ?", (limit,))
    return table([("word", "Word"), ("n", "Uses", "num")], data)


def api_messages_emoji(q):
    limit = qint(q, "limit", 40, 1, 5000)
    if has_msg_filter(q):
        _, emoji = word_emoji_counts(q)
        data = [{"emoji": k, "n": v, "custom": 1 if k.startswith(":") else 0} for k, v in emoji.most_common(limit)]
    else:
        data = rows("SELECT emoji, n, custom FROM emoji_counts ORDER BY n DESC LIMIT ?", (limit,))
    for r in data:
        r["kind"] = "custom" if r["custom"] else "unicode"
    return table([("emoji", "Emoji"), ("kind", "Type"), ("n", "Uses", "num")], data)


def streaks(days: list[str]):
    best = (0, None, None)
    cur_len, cur_start, prev = 0, None, None
    for d in days:
        dt = datetime.strptime(d, "%Y-%m-%d").date()
        if prev is not None and (dt - prev).days == 1:
            cur_len += 1
        else:
            cur_len, cur_start = 1, dt
        if cur_len > best[0]:
            best = (cur_len, cur_start, dt)
        prev = dt
    current = 0
    if days:
        last = datetime.strptime(days[-1], "%Y-%m-%d").date()
        current = cur_len if (datetime.now().date() - last).days <= 1 else 0
    return best, current


def api_messages_summary(q):
    w, a = msg_where(q, "m")
    s = one(f"""SELECT COUNT(*) n, SUM(length) chars, AVG(length) avg_len, SUM(n_att > 0) with_att,
                SUM(n_att) atts, SUM(n_words) words, SUM(length = 0) empty, MIN(ts) first_ts, MAX(ts) last_ts,
                COUNT(DISTINCT channel_id) channels
                FROM messages m{where_sql(w)}""", a) or {}
    days = rows(f"""SELECT date({msec('m.')}, 'unixepoch') d, COUNT(*) n FROM messages m{where_sql(w)}
                    GROUP BY d ORDER BY d""", a)
    (best_len, best_start, best_end), current = streaks([r["d"] for r in days])
    busiest = max(days, key=lambda r: r["n"]) if days else None
    links = scalar(f"""SELECT COUNT(*) FROM message_links l JOIN messages m ON m.id = l.message_id{where_sql(w)}""", a, 0)
    lengths = [r[0] for r in db().execute(f"SELECT length FROM messages m{where_sql(w + ['length > 0'])} ORDER BY length", a)]
    median = lengths[len(lengths) // 2] if lengths else 0
    return {**s, "median_len": median, "active_days": len(days), "links": links,
            "longest_streak": {"days": best_len, "start": str(best_start) if best_start else None,
                               "end": str(best_end) if best_end else None},
            "current_streak": current,
            "busiest_day": busiest, "per_active_day": round(s["n"] / len(days), 1) if days else 0}


def api_messages_links(q):
    w, a = msg_where(q, "m")
    limit = qint(q, "limit", 30, 1, 5000)
    data = rows(f"""SELECT l.domain, COUNT(*) n, MIN(l.ts) first_ts, MAX(l.ts) last_ts FROM message_links l
                    JOIN messages m ON m.id = l.message_id{where_sql(w)} GROUP BY l.domain ORDER BY n DESC LIMIT ?""",
                a + [limit])
    for r in data:
        r["first"], r["last"] = ms_to_day(r.pop("first_ts")), ms_to_day(r.pop("last_ts"))
    return table([("domain", "Domain"), ("n", "Links", "num"), ("first", "First"), ("last", "Last")], data)


# ---------------------------------------------------------------------------
# activity
# ---------------------------------------------------------------------------
def src_param(q):
    s = qint(q, "src", 0, 0)
    Ctx.load()
    if s and s not in Ctx.sources:
        raise ApiError(400, "unknown source")
    return s


def type_ids_param(q):
    Ctx.load()
    ids = []
    for t in (qp(q, "types") or qp(q, "type") or "").split(","):
        t = t.strip()
        if not t:
            continue
        if t.isdigit() and int(t) in Ctx.types:
            ids.append(int(t))
        elif t in Ctx.type_by_name:
            ids.append(Ctx.type_by_name[t])
    cat = qp(q, "category")
    if cat:
        cat_ids = [i for i, t in Ctx.types.items() if t["category"] == cat]
        ids = [i for i in ids if i in cat_ids] if ids else cat_ids
        if not ids:
            ids = [-1]
    return ids


def daily_where(q, src):
    w, a = [], []
    if src:
        w.append("src = ?")
        a.append(src)
    ids = type_ids_param(q)
    if ids:
        w.append(f"type_id IN ({','.join('?' * len(ids))})")
        a += ids
    if qp(q, "from"):
        w.append("day >= ?")
        a.append(qp(q, "from"))
    if qp(q, "to"):
        w.append("day <= ?")
        a.append(qp(q, "to"))
    return w, a


def cnt(src):
    return "n" if src else "nu"


def spec_where(q, src, alias=""):
    """WHERE for the specialised tables (voice, games, ...)."""
    p = f"{alias}." if alias else ""
    w, a = [], []
    if src:
        w.append(f"{p}src = ?")
        a.append(src)
    else:
        w.append(f"{p}dup = 0")
    if qp(q, "from"):
        w.append(f"{p}ts >= ?")
        a.append(day_to_ms(qp(q, "from")))
    if qp(q, "to"):
        w.append(f"{p}ts < ?")
        a.append(day_to_ms(qp(q, "to"), end=True))
    return w, a


def api_activity_overview(q):
    src = src_param(q)
    w, a = daily_where(q, src)
    c = cnt(src)
    tot = one(f"SELECT SUM({c}) n, MIN(day) first, MAX(day) last, COUNT(DISTINCT day) days FROM event_daily{where_sql(w)}", a) or {}
    by_type = rows(f"SELECT type_id, SUM({c}) n FROM event_daily{where_sql(w)} GROUP BY type_id", a)
    cats = Counter()
    for r in by_type:
        cats[Ctx.types[r["type_id"]]["category"]] += r["n"] or 0
    cat_rows = [{"category": k, "n": v} for k, v in cats.most_common()]
    return {"total": tot, "types": len([r for r in by_type if r["n"]]), "categories": cat_rows,
            "sources": api_meta(q)["sources"]}


def api_activity_types(q):
    src = src_param(q)
    w, a = daily_where(q, src)
    c = cnt(src)
    data = rows(f"""SELECT type_id, SUM({c}) n, MIN(day) first, MAX(day) last, COUNT(DISTINCT day) days
                    FROM event_daily{where_sql(w)} GROUP BY type_id HAVING n > 0 ORDER BY n DESC""", a)
    text = (qp(q, "q") or "").lower()
    out = []
    for r in data:
        t = Ctx.types[r["type_id"]]
        if text and text not in t["name"].lower() and text not in (t["label"] or "").lower():
            continue
        out.append({"type": t["name"], "label": t["label"], "category": t["category"], "n": r["n"],
                    "first": r["first"], "last": r["last"], "days": r["days"], "description": t["description"]})
    return table([("label", "Event"), ("type", "event_type", "code"), ("category", "Category"),
                  ("n", "Count", "num"), ("days", "Active days", "num"), ("first", "First"), ("last", "Last")], out)


def api_activity_timeline(q):
    src = src_param(q)
    bucket = bucket_param(q)
    w, a = daily_where(q, src)
    data = rows(f"SELECT {day_period_expr('day', bucket)} period, SUM({cnt(src)}) value FROM event_daily{where_sql(w)} GROUP BY period", a)
    series = fill_periods({r["period"]: r["value"] for r in data if r["period"]}, bucket)
    return table([("period", "Period"), ("value", "Events", "num")], series, bucket=bucket)


def api_activity_heatmap(q):
    src = src_param(q)
    w, a = [], []
    if src:
        w.append("src = ?")
        a.append(src)
    ids = type_ids_param(q)
    if ids:
        w.append(f"type_id IN ({','.join('?' * len(ids))})")
        a += ids
    data = rows(f"SELECT dow, hour, SUM({cnt(src)}) n FROM event_how{where_sql(w)} GROUP BY dow, hour", a)
    return heatmap_payload(data, "Events")


def event_summary(e: dict, et: str) -> str:
    if not e:
        return ""
    keys = SUMMARY_FIELDS.get(et)
    parts = []
    if keys is None:
        keys = [k for k in e if k not in COMMON_KEYS and not k.startswith("_")]
    for k in keys:
        v = e.get(k)
        if v in (None, "", [], {}, "null"):
            continue
        if isinstance(v, (list, dict)):
            v = json.dumps(v, ensure_ascii=False)
        v = str(v).strip('"')
        if k in ("duration",) and v.isdigit():
            v = fmt_ms(int(v))
        elif k.endswith("_duration_s") and v.isdigit():
            v = fmt_ms(int(v) * 1000)
        if k == "channel_type":
            v = CHANNEL_TYPES.get(v, v)
        parts.append(f"{k}={v[:60]}")
        if len(parts) >= 6:
            break
    return " · ".join(parts)


def fmt_ms(ms: int) -> str:
    s = ms // 1000
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60}s"
    return f"{s // 3600}h {(s % 3600) // 60}m"


def api_activity_events(q):
    Ctx.load()
    src = src_param(q)
    export = qp(q, "format") == "csv"
    limit = CSV_EVENT_CAP if export else qint(q, "limit", 100, 1, 500)
    w, a = [], []
    if src:
        w += ["e.src = ?", "(e.dup & 1) = 0"]
        a.append(src)
    else:
        w.append("e.dup = 0")
    ids = type_ids_param(q)
    if ids:
        w.append(f"e.type_id IN ({','.join('?' * len(ids))})")
        a += ids
    if qp(q, "from"):
        w.append("e.ts >= ?")
        a.append(day_to_ms(qp(q, "from")))
    if qp(q, "to"):
        w.append("e.ts < ?")
        a.append(day_to_ms(qp(q, "to"), end=True))
    if qp(q, "guild"):
        w.append("e.guild_id = ?")
        a.append(int(qp(q, "guild")) if qp(q, "guild").isdigit() else -1)
    if qp(q, "channel"):
        w.append("e.channel_id = ?")
        a.append(int(qp(q, "channel")) if qp(q, "channel").isdigit() else -1)
    if qp(q, "fp_dim") and qp(q, "fp_value") is not None:
        dim = qp(q, "fp_dim")
        if dim not in PRIVACY_DIMS:
            raise ApiError(400, "bad fp_dim")
        w.append(f"e.fp IN (SELECT id FROM fingerprints WHERE {dim} = ?)")
        a.append(qp(q, "fp_value"))
    order = "ASC" if qp(q, "order") == "asc" else "DESC"
    # keyset pagination
    if qp(q, "cursor"):
        cts, cid = qp(q, "cursor").split(":")
        op = ">" if order == "ASC" else "<"
        w.append(f"(e.ts, e.id) {op} (?, ?)")
        a += [int(cts), int(cid)]
    total = None
    if not export and not qp(q, "cursor"):
        total = scalar(f"SELECT COUNT(*) FROM events e{where_sql([x for x in w if not x.startswith('(e.ts')])}", a, 0) \
            if (qp(q, "guild") or qp(q, "channel") or qp(q, "fp_dim")) else None
        if total is None:
            dw, da = daily_where(q, src)
            total = scalar(f"SELECT SUM({cnt(src)}) FROM event_daily{where_sql(dw)}", da, 0)
    data = rows(f"""SELECT e.id, e.src, e.type_id, e.ts, e.fp, e.guild_id, e.channel_id, e.raw
                    FROM events e{where_sql(w)} ORDER BY e.ts {order}, e.id {order} LIMIT ?""", a + [limit + 1])
    more = len(data) > limit
    data = data[:limit]
    fps = {}
    fp_ids = {r["fp"] for r in data if r["fp"]}
    if fp_ids:
        for f in rows(f"SELECT * FROM fingerprints WHERE id IN ({','.join('?' * len(fp_ids))})", list(fp_ids)):
            fps[f["id"]] = f
    out = []
    for r in data:
        t = Ctx.types.get(r["type_id"], {})
        e, _line = parse_raw(r["raw"])
        f = fps.get(r["fp"]) or {}
        place = ", ".join(x for x in (f.get("city"), f.get("country_code")) if x)
        dev = " / ".join(x for x in (f.get("browser") or f.get("os"), f.get("device_model") or f.get("device")) if x)
        gid = str(r["guild_id"]) if r["guild_id"] else None
        cid = str(r["channel_id"]) if r["channel_id"] else None
        where = " › ".join(x for x in (Ctx.guild_label(gid) if gid else None,
                                             Ctx.channel_label(cid) if cid else None) if x)
        if not where and cid:
            where = f"channel {cid}"
        out.append({"id": r["id"], "ts": r["ts"],
                    "time": wall_str(r["ts"], "%Y-%m-%d %H:%M:%S"),
                    "source": Ctx.src_label(r["src"]), "type": t.get("name"), "label": t.get("label"),
                    "category": t.get("category"), "where": where, "place": place, "ip": f.get("ip") or "",
                    "device": dev, "summary": event_summary(e or {}, t.get("name"))})
    cursor = f"{data[-1]['ts']}:{data[-1]['id']}" if more and data else None
    return table([("time", "Time", "time"), ("label", "Event"), ("type", "event_type", "code"),
                  ("source", "Folder"), ("where", "Where"), ("place", "Location", "secret"), ("ip", "IP", "secret"),
                  ("device", "Client / device"), ("summary", "Details", "code")],
                 out, total=total, cursor=cursor,
                 note=f"CSV export is limited to the first {CSV_EVENT_CAP:,} matching events." if export else None)


def api_activity_event(q):
    Ctx.load()
    eid = qint(q, "id")
    r = one("SELECT * FROM events WHERE id = ?", (eid,))
    if not r:
        raise ApiError(404, "event not found")
    e, line = parse_raw(r["raw"])
    t = Ctx.types.get(r["type_id"], {})
    return {"id": r["id"], "source": Ctx.src_label(r["src"]), "type": t.get("name"), "label": t.get("label"),
            "category": t.get("category"), "description": t.get("description"), "ts": r["ts"],
            "duplicate": {0: None, 2: "Also present in an earlier folder", 3: "Repeated line"}.get(r["dup"]),
            "guild": Ctx.guild_label(r["guild_id"]), "channel": Ctx.channel_label(r["channel_id"]),
            "json": e, "raw": None if e is not None else (line or b"").decode("utf-8", "replace")}


def api_activity_fields(q):
    Ctx.load()
    src = src_param(q)
    ids = type_ids_param(q)
    if len(ids) != 1:
        raise ApiError(400, "pick exactly one event type")
    tid = ids[0]
    key = ("fields", src, tid)

    def compute():
        w = "type_id = ? AND " + ("src = ? AND (dup & 1) = 0" if src else "dup = 0")
        a = [tid] + ([src] if src else [])
        n = scalar(f"SELECT COUNT(*) FROM events WHERE {w}", a, 0)
        step = max(1, n // 2500)
        refs = [r[0] for r in db().execute(
            f"SELECT raw FROM events WHERE {w} AND (id % ?) = 0 LIMIT 3000", a + [step])]
        if len(refs) < 50:
            refs = [r[0] for r in db().execute(f"SELECT raw FROM events WHERE {w} LIMIT 3000", a)]
        present, values = Counter(), {}
        sampled = 0
        for ref in sorted(refs):
            e, _ = parse_raw(ref)
            if not e:
                continue
            sampled += 1
            for k, v in e.items():
                if v in (None, "", "null", [], {}):
                    continue
                present[k] += 1
                if isinstance(v, (dict, list)):
                    v = json.dumps(v, ensure_ascii=False)[:120]
                else:
                    v = str(v).strip('"')[:120]
                values.setdefault(k, Counter())[v] += 1
        out = []
        for k, c in present.most_common():
            vc = values[k]
            out.append({"field": k, "common": k in COMMON_KEYS, "present": round(100 * c / max(sampled, 1), 1),
                        "distinct": len(vc), "top": [{"value": v, "n": n2} for v, n2 in vc.most_common(6)]})
        return {"sampled": sampled, "total": n, "fields": out}
    return cached(key, compute)


def name_voice_channel(cid):
    lbl = Ctx.channel_label(cid)
    if lbl:
        return lbl.lstrip("#")
    c = Ctx.server_channels.get(str(cid)) if cid else None
    if c and c.get("name"):
        return c["name"]
    return f"channel …{str(cid)[-6:]}" if cid else "(unknown)"


def api_activity_voice(q):
    src = src_param(q)
    w, a = spec_where(q, src)
    lw = w + ["kind = 'leave'"]
    tot = one(f"""SELECT COUNT(*) leaves, SUM(duration_ms) ms, MAX(duration_ms) longest,
                  SUM(duration_ms IS NOT NULL) with_duration FROM voice{where_sql(lw)}""", a) or {}
    joins = scalar(f"SELECT COUNT(*) FROM voice{where_sql(w + ['kind = ' + repr('join')])}", a, 0)
    by_channel = rows(f"""SELECT channel_id, guild_id, COUNT(*) sessions, SUM(duration_ms) ms, MAX(ts) last_ts, MIN(ts) first_ts
                          FROM voice{where_sql(lw)} GROUP BY channel_id, guild_id ORDER BY ms DESC LIMIT 200""", a)
    for r in by_channel:
        r["channel"] = name_voice_channel(r["channel_id"])
        r["server"] = Ctx.guild_label(r["guild_id"]) or ("DM / group call" if not r["guild_id"] else f"server {r['guild_id']}")
        r["hours"] = round((r["ms"] or 0) / 3600000, 1)
        r["first"], r["last"] = ms_to_day(r.pop("first_ts")), ms_to_day(r.pop("last_ts"))
    by_server = rows(f"""SELECT guild_id, COUNT(*) sessions, SUM(duration_ms) ms FROM voice{where_sql(lw)}
                         GROUP BY guild_id ORDER BY ms DESC LIMIT 50""", a)
    for r in by_server:
        r["server"] = Ctx.guild_label(r["guild_id"]) or ("DMs & group calls" if not r["guild_id"] else f"server {r['guild_id']}")
        r["hours"] = round((r["ms"] or 0) / 3600000, 1)
    bucket = bucket_param(q)
    tl = rows(f"SELECT {period_expr(lsec('ts'), bucket)} period, SUM(duration_ms) ms FROM voice{where_sql(lw)} GROUP BY period", a)
    timeline = fill_periods({r["period"]: round((r["ms"] or 0) / 3600000, 2) for r in tl if r["period"]}, bucket)
    hm = rows(f"""SELECT CAST(strftime('%w', loc(ts), 'unixepoch') AS INTEGER) dow,
                  CAST(strftime('%H', loc(ts), 'unixepoch') AS INTEGER) hour, COUNT(*) n
                  FROM voice{where_sql(w + ["kind = 'join'"])} GROUP BY dow, hour""", a)
    calls = {}
    for name in ("start_call", "join_call", "start_speaking", "video_stream_started", "media_session_joined"):
        tid = Ctx.type_by_name.get(name)
        if tid:
            dw, da = daily_where({k: v for k, v in q.items() if k in ("from", "to")}, src)
            calls[name] = scalar(f"SELECT SUM({cnt(src)}) FROM event_daily{where_sql(dw + ['type_id = ?'])}", da + [tid], 0)
    durs = [r[0] for r in db().execute(f"SELECT duration_ms FROM voice{where_sql(lw + ['duration_ms > 0'])}", a)]
    return {"totals": {**tot, "joins": joins, "hours": round((tot.get("ms") or 0) / 3600000, 1),
                       "median_ms": statistics.median(durs) if durs else 0},
            "calls": calls,
            "by_channel": table([("channel", "Voice channel"), ("server", "Server"), ("sessions", "Sessions", "num"),
                                 ("hours", "Hours", "num"), ("first", "First"), ("last", "Last")], by_channel),
            "by_server": table([("server", "Server"), ("sessions", "Sessions", "num"), ("hours", "Hours", "num")], by_server),
            "timeline": table([("period", "Period"), ("value", "Hours in voice", "num")], timeline, bucket=bucket),
            "heatmap": heatmap_payload(hm, "Voice joins")}


def api_activity_sessions(q):
    src = src_param(q)
    bucket = bucket_param(q)
    w, a = spec_where(q, src)
    opens_tl = rows(f"SELECT {period_expr(lsec('ts'), bucket)} period, COUNT(*) n FROM app_opens{where_sql(w)} GROUP BY period", a)
    opened_from = rows(f"SELECT coalesce(opened_from, '(not recorded)') source, COUNT(*) n FROM app_opens{where_sql(w)} GROUP BY source ORDER BY n DESC", a)
    by_client = rows(f"""SELECT coalesce(f.browser, f.os, '(unknown)') client, COUNT(*) n FROM app_opens o
                         LEFT JOIN fingerprints f ON f.id = o.fp{where_sql(['o.' + x if not x.startswith('o.') else x for x in w])}
                         GROUP BY client ORDER BY n DESC""", a)
    sw, sa = [], []
    if src:
        sw.append("src = ?")
        sa.append(src)
    else:
        sw.append("dup = 0")
    if qp(q, "from"):
        sw.append("start_ts >= ?")
        sa.append(day_to_ms(qp(q, "from")))
    if qp(q, "to"):
        sw.append("start_ts < ?")
        sa.append(day_to_ms(qp(q, "to"), end=True))
    paired = sw + ["start_ts IS NOT NULL", "end_ts IS NOT NULL", "end_ts >= start_ts",
                   "end_ts - start_ts < 172800000"]
    durs = [r[0] for r in db().execute(f"SELECT end_ts - start_ts FROM app_sessions{where_sql(paired)}", sa)]
    counts = one(f"""SELECT COUNT(*) sessions, SUM(start_ts IS NOT NULL AND end_ts IS NOT NULL) paired
                     FROM app_sessions{where_sql(sw)}""", sa) or {}
    buckets = [("< 1 min", 60e3), ("1-5 min", 300e3), ("5-15 min", 900e3), ("15-60 min", 3600e3),
               ("1-3 h", 3 * 3600e3), ("3-8 h", 8 * 3600e3), ("8 h +", float("inf"))]
    hist = []
    lo = 0
    for name, hi in buckets:
        hist.append({"bucket": name, "n": sum(1 for d in durs if lo <= d < hi)})
        lo = hi
    sess_tl = rows(f"""SELECT {period_expr(lsec('start_ts'), bucket)} period, COUNT(*) n, SUM(end_ts - start_ts) ms
                       FROM app_sessions{where_sql(paired)} GROUP BY period""", sa)
    by_os = rows(f"""SELECT coalesce(f.browser, f.os, '(unknown)') client, COUNT(*) n, SUM(s.end_ts - s.start_ts) ms
                     FROM app_sessions s LEFT JOIN fingerprints f ON f.id = s.fp
                     {where_sql(['s.' + x for x in paired])} GROUP BY client ORDER BY ms DESC""", sa)
    for r in by_os:
        r["hours"] = round((r.pop("ms") or 0) / 3600000, 1)
    return {
        "totals": {"opens": sum(r["n"] for r in opened_from), **counts,
                   "total_hours": round(sum(durs) / 3600000, 1),
                   "median_ms": statistics.median(durs) if durs else 0,
                   "mean_ms": statistics.fmean(durs) if durs else 0},
        "opens_timeline": table([("period", "Period"), ("value", "App opens", "num")],
                                fill_periods({r["period"]: r["n"] for r in opens_tl if r["period"]}, bucket), bucket=bucket),
        "sessions_timeline": table([("period", "Period"), ("value", "Hours in sessions", "num")],
                                   fill_periods({r["period"]: round((r["ms"] or 0) / 3600000, 1) for r in sess_tl if r["period"]}, bucket), bucket=bucket),
        "opened_from": table([("source", "Opened from"), ("n", "Opens", "num")], opened_from),
        "by_client_opens": table([("client", "Client"), ("n", "Opens", "num")], by_client),
        "by_client_sessions": table([("client", "Client"), ("n", "Sessions", "num"), ("hours", "Hours", "num")], by_os),
        "duration_hist": table([("bucket", "Session length"), ("n", "Sessions", "num")], hist),
    }


def app_name(app_id, name=None):
    return name or Ctx.apps.get(str(app_id)) or (f"App {app_id}" if app_id else "(unknown)")


def api_activity_games(q):
    Ctx.load()
    src = src_param(q)
    w, a = spec_where(q, src)
    data = rows(f"""SELECT coalesce(name, app_id) gkey, MAX(name) name, MAX(app_id) app_id,
                    SUM(kind = 'heartbeat') heartbeats, SUM(kind = 'launch') launches,
                    SUM(kind = 'session') sessions, SUM(CASE WHEN kind = 'session' THEN duration_s END) session_s,
                    SUM(kind = 'voice') in_voice, SUM(kind = 'stream') streams,
                    COUNT(DISTINCT date(loc(ts), 'unixepoch')) days,
                    MIN(ts) first_ts, MAX(ts) last_ts
                    FROM games{where_sql(w)} GROUP BY gkey""", a)
    # lifetime totals from Account/user.json
    u = user_json()
    lifetime = {}
    for s in u.get("user_activity_application_statistics") or []:
        lifetime[str(s.get("application_id"))] = s
    out = {}
    for r in data:
        nm = app_name(r["app_id"], r["name"])
        out[nm] = {"game": nm, "app_id": r["app_id"], "days": r["days"], "heartbeats": r["heartbeats"],
                   "launches": r["launches"], "sessions": r["sessions"],
                   "session_hours": round((r["session_s"] or 0) / 3600, 1), "in_voice": r["in_voice"],
                   "streams": r["streams"], "lifetime_hours": None,
                   "first": ms_to_day(r["first_ts"]), "last": ms_to_day(r["last_ts"])}
    by_id = {v["app_id"]: k for k, v in out.items() if v["app_id"]}
    for app_id, s in lifetime.items():
        nm = by_id.get(app_id) or app_name(app_id)
        row = out.setdefault(nm, {"game": nm, "app_id": app_id, "days": 0, "heartbeats": 0, "launches": 0,
                                  "sessions": 0, "session_hours": 0, "in_voice": 0, "streams": 0,
                                  "first": None, "last": None})
        row["lifetime_hours"] = round((s.get("total_duration") or 0) / 3600, 1)
        row["lifetime_first"] = (s.get("first_played_at") or "")[:10]
        row["lifetime_last"] = (s.get("last_played_at") or "")[:10]
        if not row.get("first"):
            row["first"] = row["lifetime_first"]
        if not row.get("last"):
            row["last"] = row["lifetime_last"]
    games = sorted(out.values(), key=lambda r: (-(r.get("lifetime_hours") or 0), -(r["days"] or 0)))
    bucket = bucket_param(q)
    tl = rows(f"""SELECT {period_expr(lsec('ts'), bucket)} period, COUNT(DISTINCT date(loc(ts),'unixepoch') || coalesce(name, app_id)) n
                  FROM games{where_sql(w)} GROUP BY period""", a)
    return {
        "games": table([("game", "Game"), ("lifetime_hours", "Lifetime hours (account)", "num"),
                        ("days", "Days seen", "num"), ("heartbeats", "Detected (heartbeats)", "num"),
                        ("sessions", "Closed sessions", "num"), ("session_hours", "Session hours", "num"),
                        ("launches", "Launched via Discord", "num"), ("in_voice", "Voice joins while playing", "num"),
                        ("streams", "Streams", "num"), ("first", "First"), ("last", "Last")], games),
        "timeline": table([("period", "Period"), ("value", "Game-days", "num")],
                          fill_periods({r["period"]: r["n"] for r in tl if r["period"]}, bucket), bucket=bucket),
        "notes": "Detected = the game Discord saw running at a client heartbeat. Lifetime hours come from "
                 "Account/user.json (user_activity_application_statistics). Closed sessions come from "
                 "application_closed events (activity_duration_s).",
    }


def api_activity_game_timeline(q):
    src = src_param(q)
    name = qp(q, "game")
    bucket = bucket_param(q)
    w, a = spec_where(q, src)
    w.append("(name = ? OR app_id = ?)")
    a += [name, qp(q, "app_id") or name]
    tl = rows(f"""SELECT {period_expr(lsec('ts'), bucket)} period, COUNT(DISTINCT date(loc(ts),'unixepoch')) n
                  FROM games{where_sql(w)} GROUP BY period""", a)
    return table([("period", "Period"), ("value", "Days seen", "num")],
                  fill_periods({r["period"]: r["n"] for r in tl if r["period"]}, bucket), bucket=bucket)


def api_activity_links(q):
    src = src_param(q)
    w, a = spec_where(q, src)
    kinds = rows(f"SELECT kind, SUM(n) n, COUNT(DISTINCT value) values_n FROM links{where_sql(w)} GROUP BY kind ORDER BY n DESC", a)
    kind = qp(q, "kind")
    lw = w + (["kind = ?"] if kind else [])
    la = a + ([kind] if kind else [])
    data = rows(f"""SELECT kind, value, SUM(n) n, MIN(ts) first_ts, MAX(ts) last_ts, MAX(detail) detail
                    FROM links{where_sql(lw)} GROUP BY kind, value ORDER BY n DESC LIMIT 2000""", la)
    for r in data:
        r["first"], r["last"] = ms_to_day(r.pop("first_ts")), ms_to_day(r.pop("last_ts"))
        if r["kind"] == "Invite accepted" and r["detail"]:
            r["detail"] = Ctx.guild_label(r["detail"]) or r["detail"]
    return {"kinds": table([("kind", "Kind"), ("n", "Count", "num"), ("values_n", "Distinct values", "num")], kinds),
            "links": table([("kind", "Kind"), ("value", "Link / value", "code"), ("detail", "Detail"),
                             ("n", "Count", "num"), ("first", "First"), ("last", "Last")], data),
            "note": "Discord's data package has no generic 'link clicked' event. These are the closest signals "
                    "it records: links that opened the app, deep links, accepted invites, referring websites, "
                    "URLs in messages you deleted, and promotion links. Links you posted are under Messages › Stats."}


def privacy_dim(q):
    dim = qp(q, "dim", "ip")
    if dim not in PRIVACY_DIMS:
        raise ApiError(400, "unknown dimension")
    return dim


PERSONAL_DIMS = ("ip", "city")


def api_privacy_values(q):
    src = src_param(q)
    dim = privacy_dim(q)
    c = cnt(src)
    w = ["s.src = ?"] if src else []
    a = [src] if src else []
    extra = ""
    if dim == "city":
        extra = ", MAX(f.region_code) region, MAX(f.country_code) country, MAX(f.time_zone) tz"
    elif dim == "ip":
        extra = ", MAX(f.city) city, MAX(f.country_code) country, MAX(f.isp) isp"
    elif dim == "device_model":
        extra = ", MAX(f.device) device, MAX(f.os) os"
    data = rows(f"""SELECT f.{dim} value, SUM(s.{c}) n, MIN(s.first_ts) first_ts, MAX(s.last_ts) last_ts{extra}
                    FROM fp_stats s JOIN fingerprints f ON f.id = s.fp
                    WHERE f.{dim} IS NOT NULL{' AND ' + ' AND '.join(w) if w else ''}
                    GROUP BY f.{dim} HAVING n > 0 ORDER BY n DESC""", a)
    months = rows(f"""SELECT f.{dim} value, COUNT(DISTINCT m.month) months FROM fp_monthly m
                      JOIN fingerprints f ON f.id = m.fp
                      WHERE f.{dim} IS NOT NULL AND m.{c} > 0{' AND m.src = ?' if src else ''}
                      GROUP BY f.{dim}""", a)
    mm = {r["value"]: r["months"] for r in months}
    for r in data:
        r["first"] = ms_to_day(r.pop("first_ts"))
        r["last"] = ms_to_day(r.pop("last_ts"))
        r["months"] = mm.get(r["value"], 0)
    # IP addresses and cities are personal: blurred like the account facts ("Unblur all" reveals them)
    cols = [("value", PRIVACY_DIMS[dim], "secret" if dim in PERSONAL_DIMS else "code" if dim == "client_version" else "text")]
    if dim == "city":
        cols += [("region", "Region"), ("country", "Country"), ("tz", "Time zone")]
    elif dim == "ip":
        cols += [("city", "City", "secret"), ("country", "Country"), ("isp", "Provider")]
    elif dim == "device_model":
        cols += [("device", "Device code"), ("os", "OS")]
    cols += [("n", "Events", "num"), ("months", "Active months", "num"), ("first", "First seen"), ("last", "Last seen")]
    return table(cols, data, dim=dim, dim_label=PRIVACY_DIMS[dim])


def api_privacy_timeline(q):
    src = src_param(q)
    dim = privacy_dim(q)
    c = cnt(src)
    top_n = qint(q, "top", 5, 1, 7)
    w = ["f.%s IS NOT NULL" % dim, f"m.{c} > 0"] + (["m.src = ?"] if src else [])
    a = [src] if src else []
    distinct = rows(f"""SELECT m.month period, COUNT(DISTINCT f.{dim}) n FROM fp_monthly m JOIN fingerprints f ON f.id = m.fp
                        WHERE {' AND '.join(w)} GROUP BY m.month""", a)
    top = [r["v"] for r in rows(f"""SELECT f.{dim} v, SUM(m.{c}) n FROM fp_monthly m JOIN fingerprints f ON f.id = m.fp
                                    WHERE {' AND '.join(w)} GROUP BY v ORDER BY n DESC LIMIT ?""", a + [top_n])]
    per = rows(f"""SELECT m.month period, f.{dim} v, SUM(m.{c}) n FROM fp_monthly m JOIN fingerprints f ON f.id = m.fp
                   WHERE {' AND '.join(w)} GROUP BY m.month, v""", a)
    series_names = top + ["Other"]
    stacked = {}
    for r in per:
        key = r["v"] if r["v"] in top else "Other"
        stacked.setdefault(r["period"], {k: 0 for k in series_names})[key] += r["n"]
    if all(v.get("Other", 0) == 0 for v in stacked.values()):
        series_names = top
        for v in stacked.values():
            v.pop("Other", None)
    filled = fill_periods(stacked, "month", keys=series_names)
    flat = [{"period": r["period"], **r["value"]} for r in filled]
    return {"distinct": table([("period", "Month"), ("value", f"Distinct {PRIVACY_DIMS[dim].lower()}s", "num")],
                              fill_periods({r["period"]: r["n"] for r in distinct if r["period"]}, "month"), bucket="month"),
            "series": series_names,
            "stacked": table([("period", "Month")] + [(s, s, "num") for s in series_names], flat, bucket="month")}


def api_privacy_profile(q):
    """Account-level facts: what Discord stores about you outside the event logs."""
    Ctx.load()
    u = user_json()
    traits = load_doc("Ads/traits.json", {}) or {}
    sessions = []
    for s in u.get("user_sessions") or []:
        d = s.get("user_data") or {}
        ci = d.get("client_info") or {}
        sessions.append({"created": (d.get("creation_time") or "")[:19].replace("T", " "),
                         "last_used": (d.get("approx_last_used_time") or "")[:19].replace("T", " "),
                         "expires": (d.get("expiration_time") or "")[:10],
                         "os": ci.get("os"), "platform": ci.get("platform"), "ip": ci.get("ip"),
                         "mfa": d.get("is_mfa"), "deleted": s.get("is_soft_deleted")})
    facts = [
        ("Account", "Email", u.get("email")),
        ("Account", "Phone", u.get("phone")),
        ("Account", "Date of birth", u.get("date_of_birth")),
        ("Account", "IP address on the account record", u.get("ip")),
        ("Account", "Account flags", ", ".join(u.get("flags") or [])),
        ("Security", "E-mail verified", u.get("verified")),
        ("Security", "Phone on file", u.get("has_mobile")),
        ("Security", "Text-message (SMS) two-factor", "MFA_SMS" in (u.get("flags") or [])),
        ("Security", "Temporarily banned until", u.get("temp_banned_until")),
        ("Inferred", "Predicted age", u.get("predicted_age")),
        ("Inferred", "Predicted gender", u.get("predicted_gender")),
        ("Inferred", "Age group (ads)", traits.get("age_group")),
        ("Inferred", "Underage (ads)", traits.get("is_underage")),
        ("Inferred", "Registration country (ads)", traits.get("reg_country_code")),
        ("Inferred", "Registration region (ads)", traits.get("reg_region")),
        ("Inferred", "Main platform, last 30 days (ads)", traits.get("primary_platform_l30")),
        ("Inferred", "Mobile advertising ID state", traits.get("maid_state")),
        ("Inferred", "Flagged as invalid traffic", traits.get("is_ivt")),
    ]
    aa = u.get("age_assurance") or {}
    for k, v in aa.items():
        facts.append(("Age assurance", k.replace("_", " ").capitalize(), v))
    loc = ((u.get("settings") or {}).get("settings") or {}).get("localization") or {}
    facts.append(("Settings", "Locale", loc.get("locale")))
    tz = loc.get("timezoneOffset")
    facts.append(("Settings", "Time zone", None if tz is None else f"UTC{-tz / 60:+g} h"))
    out = [{"group": g, "fact": f, "value": "" if v is None else (json.dumps(v) if isinstance(v, (bool, list, dict)) else str(v))}
           for g, f, v in facts]
    connections = [{"type": c.get("type"), "name": c.get("name"), "verified": c.get("verified"),
                    "visibility": "public" if c.get("visibility") == 1 else "hidden",
                    "show_activity": c.get("show_activity"), "revoked": c.get("revoked")}
                   for c in u.get("connections") or []]
    counts = {}
    for dim in ("ip", "city", "country_code", "isp", "device_model", "os", "browser", "client_version"):
        counts[dim] = scalar(f"SELECT COUNT(DISTINCT {dim}) FROM fingerprints WHERE {dim} IS NOT NULL", (), 0)
    return {"facts": table([("group", "Group"), ("fact", "What"), ("value", "Value", "secret")], out),
            "sessions": table([("created", "Logged in"), ("last_used", "Last used"), ("expires", "Expires"),
                               ("os", "OS"), ("platform", "Platform"), ("ip", "IP", "secret"), ("mfa", "Two-factor login", "secret")], sessions),
            "connections": table([("type", "Service"), ("name", "Account name", "secret"), ("verified", "Verified"),
                                  ("visibility", "On profile"), ("show_activity", "Shows activity"), ("revoked", "Revoked")],
                                 connections),
            "counts": counts}


# ---------------------------------------------------------------------------
# servers
# ---------------------------------------------------------------------------
def server_join_info():
    def compute():
        info = {}
        for r in rows("SELECT guild_id, kind, ts, method, guild_name FROM guild_events WHERE dup = 0 AND guild_id IS NOT NULL ORDER BY ts"):
            d = info.setdefault(r["guild_id"], {"joins": [], "leaves": [], "invites": [], "method": None})
            if r["kind"] in ("guild_joined", "guild_joined_pending", "create_guild"):
                d["joins"].append(r["ts"])
                d["method"] = d["method"] or r["method"] or ("created it" if r["kind"] == "create_guild" else None)
            elif r["kind"] == "leave_guild":
                d["leaves"].append(r["ts"])
            elif r["kind"] == "accepted_instant_invite":
                d["invites"].append(r["ts"])
        return info
    return cached("joininfo", compute)


def server_event_counts():
    return cached("guild_event_counts", lambda: {str(r["guild_id"]): r for r in rows(
        "SELECT guild_id, COUNT(*) n, MIN(ts) first_ts, MAX(ts) last_ts FROM events WHERE dup = 0 AND guild_id IS NOT NULL GROUP BY guild_id")})


def api_servers(q):
    Ctx.load()
    gl = rows("SELECT key, id, name, current, owned, icon FROM guilds")
    msg = {r["guild_key"]: r for r in rows("""SELECT guild_key, SUM(n_msgs) n, COUNT(*) channels, MIN(first_ts) first_ts,
                                               MAX(last_ts) last_ts FROM channels WHERE kind='guild' AND n_msgs > 0 GROUP BY guild_key""")}
    # DM and group calls have no guild_id; former servers have no id either, so never let the two meet.
    voice = {r["guild_id"]: r["ms"] for r in rows("""SELECT guild_id, SUM(duration_ms) ms FROM voice
                                                     WHERE dup = 0 AND kind='leave' AND guild_id IS NOT NULL GROUP BY guild_id""")}
    join = server_join_info()
    evc = server_event_counts()
    out = []
    for g in gl:
        m = msg.get(g["key"], {})
        j = join.get(g["id"] or "", {})
        ev = evc.get(g["id"] or "", {})
        joined = min(j["joins"]) if j.get("joins") else (min(j["invites"]) if j.get("invites") else None)
        out.append({"key": g["key"], "id": g["id"] or "", "name": g["name"], "icon": g["icon"],
                    "status": "Owner" if g["owned"] else ("Member" if g["current"] else "Left / no longer visible"),
                    "messages": m.get("n", 0), "channels": m.get("channels", 0),
                    "first_message": ms_to_day(m.get("first_ts")), "last_message": ms_to_day(m.get("last_ts")),
                    "joined": ms_to_day(joined), "join_method": j.get("method") or "",
                    "join_source": "guild_joined event" if j.get("joins") else ("invite accepted" if j.get("invites") else ""),
                    "left": ms_to_day(max(j["leaves"])) if j.get("leaves") else None,
                    "first_activity": ms_to_day(ev.get("first_ts")), "events": ev.get("n", 0),
                    "voice_hours": round((voice.get(g["id"]) or 0) / 3600000, 1) if g["id"] else 0})
    out.sort(key=lambda r: (r["status"].startswith("Left"), -r["messages"]))
    return table([("name", "Server", "server"), ("status", "Status"), ("messages", "Messages sent", "num"),
                  ("channels", "Channels posted in", "num"), ("joined", "Joined"), ("join_method", "Join method"),
                  ("left", "Left"), ("first_message", "First message"), ("last_message", "Last message"),
                  ("voice_hours", "Voice hours", "num"), ("events", "Activity events", "num"),
                  ("first_activity", "First activity seen")], out,
                 note="Join dates come from guild_joined / accepted_instant_invite events in the Activity logs; "
                      "the Servers folder itself has no join dates. Former servers are grouped by name because "
                      "Discord only kept the server name for them.")


def api_server_detail(q):
    Ctx.load()
    key = qp(q, "key")
    g = one("SELECT * FROM guilds WHERE key = ?", (key,))
    if not g:
        raise ApiError(404, "server not found")
    detail = json.loads(g["detail"]) if g.get("detail") else {}
    guild = detail.get("guild") or {}
    chans = rows("""SELECT id, type, display, n_msgs, n_att, first_ts, last_ts FROM channels
                    WHERE guild_key = ? ORDER BY n_msgs DESC""", (key,))
    for c in chans:
        c["first"], c["last"] = ms_to_day(c.pop("first_ts")), ms_to_day(c.pop("last_ts"))
    history = rows("""SELECT ts, kind, method, detail, src FROM guild_events WHERE guild_id = ? AND dup = 0 ORDER BY ts""",
                   (g["id"],)) if g["id"] else []
    for h in history:
        h["time"] = wall_str(h["ts"])
        h["event"] = Ctx.types[Ctx.type_by_name[h["kind"]]]["label"] if h["kind"] in Ctx.type_by_name else h["kind"]
        h["source"] = Ctx.src_label(h.pop("src"))
    tl = rows(f"SELECT {period_expr(msec(), 'month')} period, COUNT(*) value FROM messages WHERE guild_key = ? GROUP BY period", (key,))
    emoji = []
    for e in detail.get("emoji") or []:
        if isinstance(e, dict):
            img = scalar("SELECT path FROM media WHERE path LIKE ?", (f"%/emoji/{e.get('id')}.%",))
            emoji.append({"name": e.get("name"), "animated": e.get("animated"), "image": img})
    roles = guild.get("roles") or {}
    export_channels = [{"name": c.get("name"), "type": {0: "text", 2: "voice", 4: "category", 5: "announcement",
                                                       13: "stage", 15: "forum"}.get(c.get("type"), c.get("type")),
                        "topic": c.get("topic"), "nsfw": c.get("nsfw")}
                       for c in detail.get("channels") or [] if isinstance(c, dict)]
    info = {k: guild.get(k) for k in ("description", "owner_id", "region", "verification_level", "preferred_locale",
                                      "vanity_url_code", "max_members", "mfa_level", "explicit_content_filter") if k in guild}
    return {"server": {"key": g["key"], "id": g["id"], "name": g["name"], "icon": g["icon"], "current": g["current"],
                       "owned": g["owned"], "info": info, "features": guild.get("features") or [],
                       "roles": len(roles), "audit_log": len(detail.get("audit_log") or []),
                       "webhooks": len(detail.get("webhooks") or [])},
            "channels": table([("display", "Channel"), ("type", "Type"), ("n_msgs", "Messages", "num"),
                               ("n_att", "Attachments", "num"), ("first", "First"), ("last", "Last")], chans),
            "history": table([("time", "Time", "time"), ("event", "Event"), ("method", "Method"), ("detail", "Details", "code"),
                              ("source", "Folder")], history),
            "timeline": table([("period", "Month"), ("value", "Messages", "num")],
                              fill_periods({r["period"]: r["value"] for r in tl}, "month"), bucket="month"),
            "emoji": emoji, "export_channels": table([("name", "Channel"), ("type", "Type"), ("topic", "Topic"), ("nsfw", "NSFW")],
                                                     export_channels)}


# ---------------------------------------------------------------------------
# Activities, Ads, Account
# ---------------------------------------------------------------------------
def docs_under(prefix):
    return rows("SELECT path, kind, content FROM docs WHERE lower(path) LIKE ? ORDER BY path", (prefix.lower() + "%",))


def apply_state_ops(ops_list):
    """Replay Activities user.state operation logs into a flat {path: value} dict."""
    state = {}
    for batch in ops_list or []:
        for op in batch if isinstance(batch, list) else [batch]:
            if not isinstance(op, dict):
                continue
            path = op.get("path")
            if op.get("type") == "updateValue":
                state[path] = op.get("value")
            elif op.get("type") == "pushToList":
                state.setdefault(path, [])
                if isinstance(state[path], list):
                    state[path] = state[path] + list(op.get("items") or [])
            elif path:
                state[path] = op.get("value", op.get("items"))
    return state


def api_activities(q):
    Ctx.load()
    out = {"files": [], "apps": [], "users": []}
    for d in docs_under("Activities/"):
        if d["kind"] != "json":
            out["files"].append({"path": d["path"], "text": d["content"]})
            continue
        data = json.loads(d["content"])
        if d["path"].lower().endswith("users/user.json") and isinstance(data, dict):
            row = dict(data)
            if isinstance(row.get("created_at"), (int, float)):
                row["created_at"] = wall_str(row["created_at"] * 1000)
            out["users"].append({"path": d["path"], "record": row})
        elif isinstance(data, dict) and all(isinstance(v, dict) for v in data.values()) and \
                any("instances" in v or "user" in v for v in data.values()):
            for app, v in data.items():
                inst = []
                for iid, i in (v.get("instances") or {}).items():
                    inst.append({"instance": iid, "server": Ctx.guild_label(i.get("guild")) or (i.get("guild") or "DM / group"),
                                 "channel": Ctx.channel_label(i.get("channel")) or i.get("channel"),
                                 "last_accessed": i.get("lastAccessed"), "state_entries": len(i.get("state") or [])})
                st = apply_state_ops((v.get("user") or {}).get("state"))
                out["apps"].append({"app": app, "name": Ctx.apps.get(str(app)), "path": d["path"], "version": (v.get("user") or {}).get("version"),
                                    "operations": sum(len(b) if isinstance(b, list) else 1 for b in (v.get("user") or {}).get("state") or []),
                                    "instances": table([("instance", "Session id", "code"), ("server", "Server"),
                                                        ("channel", "Channel"), ("last_accessed", "Last accessed")], inst),
                                    "state": table([("key", "Saved setting / value path", "code"), ("value", "Final value", "code")],
                                                   [{"key": k, "value": json.dumps(val, ensure_ascii=False)} for k, val in st.items()])})
        else:
            out["files"].append({"path": d["path"], "json": data})
    for name in ("activity_session_joined", "activity_session_left"):
        tid = Ctx.type_by_name.get(name)
        out[name] = scalar("SELECT SUM(nu) FROM event_daily WHERE type_id = ?", (tid,), 0) if tid else 0
    return out


TRAIT_GROUPS = [
    ("About you (inferred)", ["age_group", "is_underage", "reg_country_code", "reg_region", "reg_region_code",
                              "settings_locale", "primary_platform_l30", "is_ivt", "maid_state"]),
    ("Subscriptions", ["has_active_subscription", "subscription_premium_type", "has_active_mobile_subscription"]),
    ("Games you played", ["game_ids_l30", "game_ids_l90", "game_ids_l365", "game_ids_l730", "game_names_clean_l90",
                          "game_names_clean_l365"]),
    ("Game genres & themes", ["genre_names_l90", "genre_ids_l90", "ml_genre_ids_v1", "theme_names_l90", "theme_ids_l90"]),
    ("Interests (inferred)", ["mobile_genre_names", "ml_mobile_genre_names_v1", "movie_and_tv_genre_names",
                              "music_and_audio_genre_names", "movie_and_tv_genre_names_variant",
                              "music_and_audio_genre_names_variant"]),
    ("Advertiser audiences", ["custom_audiences", "custom_audiences_variant", "first_party_custom_audiences",
                              "third_party_traits", "mobile_apps_installed"]),
    ("Quests", ["quest_history_enrolled", "quest_history_reward_claimed"]),
]
TRAIT_HELP = {
    "age_group": "Age bracket Discord uses for ads", "is_underage": "Whether you're treated as under 18",
    "reg_country_code": "Country you registered from", "reg_region": "Region you registered from",
    "primary_platform_l30": "Platform you used most in the last 30 days", "settings_locale": "Your client language",
    "is_ivt": "Flagged as invalid (bot-like) traffic", "maid_state": "Mobile advertising ID availability",
    "subscription_premium_type": "Nitro tier (2 = Nitro)", "game_ids_l30": "Games played, last 30 days",
    "game_ids_l90": "Games played, last 90 days", "game_ids_l365": "Games played, last year",
    "game_ids_l730": "Games played, last 2 years", "genre_ids_l90": "Game genre ids, last 90 days",
    "ml_genre_ids_v1": "Genres predicted by a model", "theme_names_l90": "Game themes, last 90 days",
    "mobile_genre_names": "Mobile-gaming interests", "movie_and_tv_genre_names": "Movie & TV interests",
    "music_and_audio_genre_names": "Music interests", "custom_audiences": "Advertiser audience segments you're in",
    "custom_audiences_variant": "Audience segments from a look-alike model",
    "movie_and_tv_genre_names_variant": "Movie & TV interests from a look-alike model",
    "music_and_audio_genre_names_variant": "Music interests from a look-alike model",
    "quest_history_enrolled": "Quests you enrolled in", "day_pt": "Day this profile was computed",
}


def trait_value(k, v):
    if isinstance(v, list):
        items = []
        for x in v:
            if isinstance(x, dict) and "traits" in x:
                items.append(f"[{x.get('model_version')}] " + ", ".join(str(t) for t in x.get("traits") or []))
            elif k.startswith("game_ids") and str(x) in Ctx.apps:
                items.append(f"{Ctx.apps[str(x)]}")
            else:
                items.append(str(x))
        return items
    return v


def api_ads(q):
    Ctx.load()
    traits = load_doc("Ads/traits.json", {}) or {}
    groups, used = [], set()
    for title, keys in TRAIT_GROUPS:
        items = []
        for k in keys:
            if k in traits:
                used.add(k)
                v = trait_value(k, traits[k])
                unresolved = 0
                if k.startswith("game_ids") and isinstance(traits[k], list):
                    unresolved = sum(1 for x in traits[k] if str(x) not in Ctx.apps)
                items.append({"key": k, "help": TRAIT_HELP.get(k, ""), "value": v, "unresolved": unresolved})
        if items:
            groups.append({"title": title, "items": items})
    other = [{"key": k, "help": TRAIT_HELP.get(k, ""), "value": trait_value(k, v), "unresolved": 0}
             for k, v in traits.items() if k not in used and k not in ("user_id",)]
    if other:
        groups.append({"title": "Other", "items": other})
    quests = load_doc("Ads/quests_user_status.json", []) or []
    qrows = []
    for r in quests if isinstance(quests, list) else []:
        qrows.append({"quest_id": r.get("quest_id"), "enrolled": (r.get("enrolled_at") or "")[:16].replace("T", " "),
                      "completed": (r.get("completed_at") or "")[:16].replace("T", " "),
                      "claimed": (r.get("claimed_at") or "")[:16].replace("T", " "),
                      "stream_progress_s": r.get("stream_progress_seconds"),
                      "dismissed_flags": r.get("dismissed_quest_content"), "orbs": r.get("orb_quantity_claimed")})
    ad_events = []
    for tid, t in Ctx.types.items():
        if t["category"] == "Ads & Quests":
            n = scalar("SELECT SUM(nu) FROM event_daily WHERE type_id = ?", (tid,), 0)
            if n:
                ad_events.append({"type": t["name"], "label": t["label"], "n": n})
    ad_events.sort(key=lambda r: -r["n"])
    other_docs = [{"path": d["path"], "json": json.loads(d["content"]) if d["kind"] == "json" else d["content"]}
                  for d in docs_under("Ads/") if d["path"].lower() not in ("ads/traits.json", "ads/quests_user_status.json")]
    return {"computed_for": traits.get("day_pt"), "groups": groups,
            "quests": table([("quest_id", "Quest", "code"), ("enrolled", "Enrolled"), ("completed", "Completed"),
                             ("claimed", "Claimed"), ("stream_progress_s", "Stream progress (s)", "num"),
                             ("dismissed_flags", "Dismissed (bit-flags)", "num"), ("orbs", "Orbs claimed", "num")], qrows),
            "ad_events": table([("label", "Event"), ("type", "event_type", "code"), ("n", "Count", "num")], ad_events),
            "other_docs": other_docs}


EXPORT_CODES = {
    "status": {0: "Pending", 1: "Completed", 2: "Failed", 3: "Reversed", 4: "Refunded", 5: "Canceled"},
    "payment_gateway": {1: "Stripe", 2: "Braintree", 3: "Apple", 4: "Google", 5: "Adyen", 6: "Apple Partner",
                        7: "Amazon", 8: "Virtual Currency", 9: "Apple Advanced Commerce", 10: "TDS"},
}


def api_account(q):
    Ctx.load()
    u = user_json()
    md = u.get("user_profile_metadata") or {}
    settings = (u.get("settings") or {}).get("settings") or {}
    profile = {
        "id": u.get("id"), "username": u.get("username"), "global_name": u.get("global_name"),
        "legacy_username": md.get("legacy_username"), "created_ms": snowflake_ms(u.get("id")) if u.get("id") else None,
        "premium_until": u.get("premium_until"),
        "premium_started_at": md.get("premium_started_at"), "boosting_started_at": md.get("boosting_started_at"),
        "orbs": u.get("current_orbs_balance"), "profile_badges": profile_badges(u.get("flags")),
        "status": (settings.get("status") or {}).get("status"), "theme": (settings.get("appearance") or {}).get("theme"),
        "developer_mode": (settings.get("appearance") or {}).get("developerMode"),
        "locale": (settings.get("localization") or {}).get("locale"),
    }
    agreements = []
    for kind, lst in (u.get("agreements_history") or {}).items():
        for a in lst or []:
            agreements.append({"document": kind, "version": a.get("version") or "(original)",
                               "accepted": (a.get("accepted_at") or "")[:19].replace("T", " ")})
    agreements.sort(key=lambda r: r["accepted"])
    rel_counts = Counter(r.get("type") for r in u.get("relationships") or [])
    avatars = [r["path"] for r in rows("SELECT path FROM media WHERE lower(path) LIKE 'account/%' ORDER BY path")]
    exports = rows("SELECT path, schema_name, section, description, record_count FROM exports ORDER BY schema_name, section")
    badges = [{"obtained": (b.get("obtained_at") or "")[:10], "type": (b.get("badge") or {}).get("type")}
              for b in md.get("owned_badges") or []]
    return {"profile": profile, "agreements": table([("document", "Document"), ("version", "Version"), ("accepted", "Accepted")], agreements),
            "relationship_counts": dict(rel_counts), "avatars": avatars, "exports": exports,
            "guild_settings": len(u.get("guild_settings") or []), "notes": len(u.get("notes") or {}),
            "badges": badges, "settings": settings}


def api_relationships(q):
    Ctx.load()
    u = user_json()
    notes = u.get("notes") or {}
    t = qp(q, "type")
    data = []
    for r in u.get("relationships") or []:
        if t and r.get("type") != t:
            continue
        usr = r.get("user") or {}
        uid = str(r.get("id"))
        dm = one("SELECT id, n_msgs FROM channels WHERE kind='dm' AND other_user = ?", (uid,))
        data.append({"name": usr.get("global_name") or usr.get("username"), "username": usr.get("username"),
                     "id": uid, "type": r.get("type"), "nickname": r.get("nickname") or "",
                     "note": notes.get(uid, ""), "dm_messages": dm["n_msgs"] if dm else 0,
                     "dm_channel": dm["id"] if dm else None,
                     "since": ms_to_day(snowflake_ms(uid))})
    data.sort(key=lambda r: -r["dm_messages"])
    return table([("name", "Name", "user"), ("username", "Username"), ("type", "Relationship"), ("nickname", "Nickname"),
                  ("note", "Your note"), ("dm_messages", "Your DM messages", "num"), ("since", "Their account created"),
                  ("id", "User id", "code")], data)


def api_export_table(q):
    path = qp(q, "path")
    r = one("SELECT * FROM exports WHERE path = ?", (path,))
    if not r:
        raise ApiError(404, "export not found")
    cols_meta = json.loads(r["columns"] or "[]")
    records = json.loads(r["records"] or "[]")
    keys = []
    for rec in records:
        if isinstance(rec, dict):
            for k in rec:
                if k not in keys:
                    keys.append(k)
    labels = {}
    for i, k in enumerate(keys):
        if i < len(cols_meta) and isinstance(cols_meta[i], dict):
            labels[k] = cols_meta[i].get("name") or k
    out = []
    for rec in records:
        row = {}
        for k in keys:
            v = rec.get(k) if isinstance(rec, dict) else None
            if k in EXPORT_CODES and isinstance(v, int):
                v = f"{EXPORT_CODES[k].get(v, v)} ({v})"
            elif isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            row[k] = v
        out.append(row)
    return table([(k, labels.get(k, k), "secret" if k in ("email", "user_ip", "billing_address", "payment_gateway_customer_id", "payment_gateway_source_id") else "text") for k in keys],
                 out, section=r["section"], schema_name=r["schema_name"], description=r["description"],
                 column_help=[{"name": c.get("name"), "description": c.get("description")} for c in cols_meta if isinstance(c, dict)])


def api_playtime(q):
    Ctx.load()
    u = user_json()
    data = []
    for s in u.get("user_activity_application_statistics") or []:
        data.append({"game": app_name(s.get("application_id")), "app_id": str(s.get("application_id")),
                     "hours": round((s.get("total_duration") or 0) / 3600, 1),
                     "first": (s.get("first_played_at") or "")[:10], "last": (s.get("last_played_at") or "")[:10]})
    data.sort(key=lambda r: -r["hours"])
    return table([("game", "Game"), ("hours", "Hours", "num"), ("first", "First played"), ("last", "Last played"),
                  ("app_id", "Application id", "code")], data)


def api_doc(q):
    path = qp(q, "path")
    r = one("SELECT path, kind, content FROM docs WHERE path = ?", (path,))
    if not r:
        raise ApiError(404, "document not found")
    return {"path": r["path"], "kind": r["kind"],
            "content": json.loads(r["content"]) if r["kind"] == "json" else r["content"]}


def api_docs_list(q):
    return rows("SELECT path, kind, length(content) size FROM docs ORDER BY path")


# ---------------------------------------------------------------------------
# extra analyses: length distribution, attachments, insights, yearly recap
# ---------------------------------------------------------------------------
LEN_BUCKETS = [("No text", 0, 0), ("1-10", 1, 10), ("11-25", 11, 25), ("26-50", 26, 50), ("51-100", 51, 100),
               ("101-200", 101, 200), ("201-500", 201, 500), ("501-1000", 501, 1000), ("over 1000", 1001, 10 ** 9)]


def api_messages_lengths(q):
    w, a = msg_where(q, "m")
    case = " ".join(f"WHEN m.length BETWEEN {lo} AND {hi} THEN {i}" for i, (_, lo, hi) in enumerate(LEN_BUCKETS))
    data = {r["b"]: r["n"] for r in rows(f"SELECT CASE {case} END b, COUNT(*) n FROM messages m{where_sql(w)} GROUP BY b", a)}
    out = [{"bucket": name, "n": data.get(i, 0)} for i, (name, _, _) in enumerate(LEN_BUCKETS)]
    return table([("bucket", "Length (characters)"), ("n", "Messages", "num")], out)


ATT_TYPES = [
    ("Images", {"png", "jpg", "jpeg", "gif", "webp", "bmp", "heic", "heif", "avif", "svg", "tif", "tiff", "jfif"}),
    ("Videos", {"mp4", "mov", "webm", "mkv", "avi", "m4v", "wmv", "flv", "3gp"}),
    ("Audio", {"mp3", "ogg", "wav", "flac", "m4a", "aac", "opus", "wma"}),
    ("Documents", {"pdf", "txt", "doc", "docx", "odt", "rtf", "md", "xls", "xlsx", "ods", "csv", "ppt", "pptx", "odp", "epub"}),
    ("Code & data", {"py", "js", "ts", "java", "c", "h", "cpp", "cs", "lua", "sh", "bat", "ps1", "go", "rs", "php", "rb", "kt",
                     "css", "html", "htm", "json", "xml", "yml", "yaml", "ini", "cfg", "toml", "log", "sql", "luau"}),
    ("Archives", {"zip", "rar", "7z", "tar", "gz", "bz2", "xz"}),
    ("Programs", {"exe", "msi", "apk", "jar", "dll", "dmg", "appimage"}),
]


def att_type(ext):
    for name, exts in ATT_TYPES:
        if ext in exts:
            return name
    return "Other"


def attachment_rows(q):
    key = ("atts", tuple(sorted((k, v[0]) for k, v in q.items() if k in ("channel", "guild", "kind", "from", "to"))))

    def compute():
        w, a = msg_where({k: v for k, v in q.items() if k != "has_att"}, "m")
        out = []
        for mid, cid, ts, atts in db().execute(
                f"SELECT m.id, m.channel_id, m.ts, m.attachments FROM messages m{where_sql(w + ['m.n_att > 0'])} ORDER BY m.ts DESC", a):
            for url in (atts or "").split():
                name = unquote(urlsplit(url).path.rsplit("/", 1)[-1]) or url
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                out.append((mid, cid, ts, url, name, ext, att_type(ext)))
        return out
    return cached(key, compute)


def api_messages_attachments(q):
    Ctx.load()
    allr = attachment_rows(q)
    counts = Counter(r[6] for r in allr)
    typ = qp(q, "type")
    text = (qp(q, "q") or "").lower()
    sel = [r for r in allr if (not typ or r[6] == typ) and (not text or text in r[4].lower())]
    exts = Counter(r[5] or "(none)" for r in sel)
    export = qp(q, "format") == "csv"
    page = qint(q, "page", 1, 1)
    size = qint(q, "size", 60, 1, 500)
    if export:
        page, size = 1, max(1, len(sel))
    out = []
    for mid, cid, ts, url, name, ext, t in sel[(page - 1) * size: page * size]:
        c = Ctx.channels.get(cid) or {}
        out.append({"id": str(mid), "channel_id": cid, "ts": ts,
                    "time": wall_str(ts),
                    "name": name, "ext": ext, "type": t, "channel": Ctx.channel_label(cid) or cid,
                    "where": Ctx.guild_label(c.get("guild_key")) if c.get("kind") == "guild" else
                    ("Direct message" if c.get("kind") == "dm" else "Group DM"), "url": url})
    return table([("time", "Time", "time"), ("name", "File"), ("type", "Type"), ("where", "Where"), ("channel", "Conversation"),
                  ("url", "Link", "links")], out, total=len(sel), page=page, size=size, all_total=len(allr),
                 counts=[{"type": k, "n": v} for k, v in counts.most_common()],
                 exts=[{"ext": k, "n": v} for k, v in exts.most_common(15)])


def month_range(period):
    y, m = int(period[:4]), int(period[5:7])
    last = (datetime(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return f"{period}-01", f"{period}-{last:02d}"


def api_insights(q):
    """Automatically detected highlights across all messages; each links to the messages behind it."""
    Ctx.load()

    def compute():
        out = []
        days = rows(f"SELECT date({msec()},'unixepoch') d, COUNT(*) n FROM messages GROUP BY d ORDER BY d")
        if not days:
            return out
        busiest = max(days, key=lambda r: r["n"])
        out.append({"kind": "busiest_day", "title": "Busiest day ever",
                    "text": f"{busiest['n']:,} messages on {busiest['d']}", "value": busiest["n"], "date": busiest["d"],
                    "link": {"section": "messages", "sub": "search", "params": {"from": busiest["d"], "to": busiest["d"], "sort": "oldest"}}})
        months = rows(f"SELECT {period_expr(msec(), 'month')} p, COUNT(*) n FROM messages GROUP BY p")
        bm = max(months, key=lambda r: r["n"])
        f, t = month_range(bm["p"])
        out.append({"kind": "busiest_month", "title": "Busiest month", "text": f"{bm['n']:,} messages in {bm['p']}", "value": bm["n"],
                    "date": bm["p"], "link": {"section": "messages", "sub": "stats", "params": {"from": f, "to": t, "bucket": "day"}}})
        # unusually busy months (more than mean + 2 standard deviations)
        vals = [r["n"] for r in months]
        if len(vals) >= 6:
            mu, sd = statistics.fmean(vals), statistics.pstdev(vals)
            for r in sorted((r for r in months if sd and r["n"] > mu + 2 * sd), key=lambda r: -r["n"])[:4]:
                if r["p"] == bm["p"]:
                    continue
                f, t = month_range(r["p"])
                out.append({"kind": "peak", "title": "Unusually busy month", "text": f"{r['p']}: {r['n']:,} messages, {r['n'] / mu:.1f}x your monthly average",
                            "value": r["n"], "date": r["p"], "link": {"section": "messages", "sub": "stats", "params": {"from": f, "to": t, "bucket": "day"}}})
        (best_len, best_start, best_end), _ = streaks([r["d"] for r in days])
        out.append({"kind": "streak", "title": "Longest streak", "text": f"{best_len} days in a row, {best_start} to {best_end}", "value": best_len,
                    "link": {"section": "messages", "sub": "stats", "params": {"from": str(best_start), "to": str(best_end), "bucket": "day"}}})
        gap, gs, ge = 0, None, None
        for a, b in zip(days, days[1:]):
            d = (datetime.strptime(b["d"], "%Y-%m-%d") - datetime.strptime(a["d"], "%Y-%m-%d")).days - 1
            if d > gap:
                gap, gs, ge = d, a["d"], b["d"]
        if gap > 1:
            out.append({"kind": "gap", "title": "Longest break", "text": f"{gap} days without a message, after {gs} until {ge}", "value": gap,
                        "link": {"section": "messages", "sub": "search", "params": {"from": ge, "to": ge, "sort": "oldest"}}})
        top = one(f"SELECT channel_id, date({msec()},'unixepoch') d, COUNT(*) n FROM messages GROUP BY channel_id, d ORDER BY n DESC LIMIT 1")
        if top:
            out.append({"kind": "intense", "title": "Most intense conversation day",
                        "text": f"{top['n']:,} messages in {Ctx.channel_label(top['channel_id']) or 'one conversation'} on {top['d']}", "value": top["n"],
                        "link": {"section": "messages", "sub": "browse", "params": {"channel": top["channel_id"], "date": top["d"]}}})
        first = one("SELECT id, channel_id, ts FROM messages ORDER BY ts, id LIMIT 1")
        out.append({"kind": "first", "title": "Your first message", "text": f"{ms_to_day(first['ts'])} in {Ctx.channel_label(first['channel_id']) or 'a conversation'}",
                    "link": {"section": "messages", "sub": "browse", "params": {"channel": first["channel_id"], "around": str(first["id"])}}})
        longest = one("SELECT id, channel_id, ts, length FROM messages ORDER BY length DESC LIMIT 1")
        out.append({"kind": "longest", "title": "Longest message", "text": f"{longest['length']:,} characters on {ms_to_day(longest['ts'])}", "value": longest["length"],
                    "link": {"section": "messages", "sub": "browse", "params": {"channel": longest["channel_id"], "around": str(longest["id"])}}})
        hours = rows(f"SELECT CAST(strftime('%H', {msec()}, 'unixepoch') AS INTEGER) h, COUNT(*) n FROM messages GROUP BY h")
        total = sum(r["n"] for r in hours) or 1
        night = sum(r["n"] for r in hours if r["h"] < 5)
        peak_h = max(hours, key=lambda r: r["n"])["h"]
        out.append({"kind": "hours", "title": "Night owl score", "text": f"{100 * night / total:.1f}% of your messages were sent between midnight and 5 am; your busiest hour is {peak_h:02d}:00",
                    "value": round(100 * night / total, 1), "link": {"section": "messages", "sub": "stats", "params": {}}})
        w = one("SELECT word, n FROM word_counts ORDER BY n DESC LIMIT 1")
        e = one("SELECT emoji, n FROM emoji_counts ORDER BY n DESC LIMIT 1")
        if w:
            out.append({"kind": "word", "title": "Your word", "text": f"\u201c{w['word']}\u201d, used {w['n']:,} times", "value": w["n"],
                        "link": {"section": "messages", "sub": "search", "params": {"q": w["word"]}}})
        if e:
            out.append({"kind": "emoji", "title": "Your emoji", "text": f"{e['emoji']} used {e['n']:,} times", "value": e["n"],
                        "link": {"section": "messages", "sub": "stats", "params": {}}})
        return out
    return {"insights": cached("insights", compute)}



def has_table(name: str) -> bool:
    return bool(scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,), None))


def api_reactions(q):
    """Your most-used reactions (add_reaction events, each counted once across folders)."""
    if not has_table("reactions"):
        return {"rows": [], "total": 0, "note": "Re-import the package to see your reactions."}
    w, a = ["dup = 0"], []
    year = qp(q, "year")
    if year:
        if not re.fullmatch(r"\d{4}", year):
            raise ApiError(400, "year must be YYYY")
        w.append("strftime('%Y', loc(ts), 'unixepoch') = ?")
        a.append(year)
    limit = qint(q, "limit", 20, 1, 200)
    data = rows(f"SELECT emoji, MAX(custom) custom, COUNT(*) n FROM reactions{where_sql(w)} GROUP BY emoji ORDER BY n DESC LIMIT ?", a + [limit])
    total = scalar(f"SELECT COUNT(*) FROM reactions{where_sql(w)}", a, 0)
    return {"rows": data, "total": total}


# events behind the "habits" facts (discord-recap and DDPE count the same ones)
PROMO_TYPES = ("premium_upsell_viewed", "premium_guild_upsell_viewed", "premium_marketing_page_viewed",
               "promotion_viewed", "upsell_viewed", "mktg_page_viewed", "nitro_tab_badge_shown")
CRASH_TYPES = ("app_crashed", "app_native_crash")


def api_habits(q):
    """Small facts with ratios: how you use Discord, beyond message counts."""
    Ctx.load()

    def ev(*names):
        ids = [Ctx.type_by_name[n] for n in names if n in Ctx.type_by_name]
        if not ids:
            return 0
        return scalar(f"SELECT SUM(nu) FROM event_daily WHERE type_id IN ({','.join('?' * len(ids))})", ids, 0) or 0

    def events_link(*names):
        return {"section": "activity", "sub": "events", "params": {"types": ",".join(names)}}

    def compute():
        out = []
        n_msgs = scalar("SELECT COUNT(*) FROM messages", (), 0) or 0

        def fact(key, title, value, text, link=None):
            if value:
                out.append({"key": key, "title": title, "value": value, "text": text, "link": link})

        def share(n):
            return f"{100 * n / n_msgs:.1f}%" if n_msgs else "–"

        edits = ev("message_edited")
        fact("edits", "Second thoughts", edits, f"You edited {edits:,} messages, {share(edits)} of what you sent.",
             events_link("message_edited"))
        dels = ev("message_deleted")
        fact("deletes", "Deleted", dels, f"You deleted {dels:,} messages after sending them ({share(dels)}).",
             events_link("message_deleted"))
        n_emoji = scalar("SELECT SUM(n_emoji) FROM messages", (), 0) or 0
        if n_emoji:
            fact("emoji", "Emoji", n_emoji, f"You used {n_emoji:,} emoji in your messages: one every "
                 f"{n_msgs / n_emoji:.1f} messages.", {"section": "messages", "sub": "stats", "params": {}})
        if has_table("reactions"):
            r = one("SELECT emoji, COUNT(*) n FROM reactions WHERE dup = 0 GROUP BY emoji ORDER BY n DESC LIMIT 1")
            total = scalar("SELECT COUNT(*) FROM reactions WHERE dup = 0", (), 0)
            if r:
                fact("reactions", "Reactions", total, f"You added {total:,} reactions. Your go-to is {r['emoji']} "
                     f"({r['n']:,} times).", events_link("add_reaction"))
        pings = scalar("SELECT COUNT(*) FROM messages WHERE instr(content, '<@') > 0 AND instr(content, '<@&') = 0", (), 0)
        fact("mentions", "Mentions", pings, f"{pings:,} of your messages mention someone ({share(pings)}).")
        everyone = scalar("SELECT COUNT(*) FROM messages WHERE instr(content, '@everyone') > 0 OR instr(content, '@here') > 0", (), 0)
        fact("everyone", "@everyone", everyone, f"You wrote @everyone or @here in {everyone:,} messages.",
             {"section": "messages", "sub": "search", "params": {"q": "everyone OR here"}})
        dm = one("""SELECT SUM(c.n_msgs) total, SUM(CASE WHEN u.rel_type = 'FRIEND' THEN c.n_msgs ELSE 0 END) friends
                    FROM channels c LEFT JOIN users u ON u.id = c.other_user WHERE c.kind = 'dm'""") or {}
        if dm.get("total"):
            pct = 100 * (dm["friends"] or 0) / dm["total"]
            fact("friends", "Friends vs. others", dm["total"], f"{pct:.0f}% of your DM messages went to people on your "
                 f"friends list, {100 - pct:.0f}% to everyone else.", {"section": "account", "sub": "relationships", "params": {}})
        top = one("SELECT id, display, n_msgs, first_ts, last_ts FROM channels WHERE kind = 'dm' ORDER BY n_msgs DESC LIMIT 1")
        if top and top["n_msgs"] and top["first_ts"]:
            days = max(1.0, (top["last_ts"] - top["first_ts"]) / 86400000)
            fact("top_dm", "Closest DM", top["n_msgs"], f"With {Ctx.channel_label(top['id']) or top['display']} you averaged "
                 f"{top['n_msgs'] / days:.1f} messages a day ({top['n_msgs']:,} in total).",
                 {"section": "messages", "sub": "stats", "params": {"channel": top["id"]}})
        for key, title, names, text in (
                ("commands", "Slash commands", ("application_command_used",), "You used {n:,} app (slash) commands."),
                ("notifications", "Notifications", ("notification_clicked",), "You clicked {n:,} Discord notifications."),
                ("saved", "Saved images", ("context_menu_image_saved",), "You saved {n:,} images from Discord."),
                ("limit", "Too long", ("message_length_limit_reached",), "You hit the message length limit {n:,} times."),
                ("search", "Searches", ("search_started",), "You searched Discord {n:,} times."),
                ("shortcuts", "Keyboard shortcuts", ("keyboard_shortcut_used",), "You used keyboard shortcuts {n:,} times."),
                ("streamer", "Streamer mode", ("streamer_mode_toggle",), "You switched streamer mode on or off {n:,} times."),
                ("promos", "Nitro and promotions", PROMO_TYPES, "Discord showed you Nitro or promotion screens {n:,} times."),
                ("crashes", "Crashes", CRASH_TYPES, "Discord crashed {n:,} times, according to its own logs.")):
            n = ev(*names)
            fact(key, title, n, text.format(n=n), events_link(*[x for x in names if x in Ctx.type_by_name]))
        return out
    return {"habits": cached("habits", compute)}

class FileResponse:
    """A download (an API function may return one instead of JSON)."""

    def __init__(self, name: str, body: bytes, mime: str):
        self.name, self.body, self.mime = name, body, mime
        self.ascii_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "download"


EXPORT_CSS = """
body{margin:0;background:#313338;color:#dbdee1;font:15px/1.45 "gg sans","Segoe UI",system-ui,sans-serif}
main{max-width:900px;margin:0 auto;padding:24px 20px 60px}
h1{color:#f2f3f5;font-size:22px;margin:0 0 4px}.meta{color:#949ba4;font-size:13px;margin-bottom:24px}
.day{display:flex;align-items:center;gap:10px;color:#949ba4;font-size:12px;font-weight:600;margin:22px 0 8px}
.day:before,.day:after{content:"";flex:1;border-top:1px solid #3f4147}
.m{display:flex;gap:12px;padding:2px 0}.t{color:#949ba4;font-size:12px;width:44px;flex:none;padding-top:2px;text-align:right}
.c{white-space:pre-wrap;overflow-wrap:anywhere;min-width:0}.a{display:block;color:#00a8fc;font-size:13px;overflow-wrap:anywhere}
.e{color:#949ba4;font-style:italic}
"""


def api_messages_export(q):
    """One conversation as a readable .txt or a single offline .html file (no scripts, nothing loaded)."""
    Ctx.load()
    cid = qp(q, "channel")
    if not cid or cid not in Ctx.channels:
        raise ApiError(400, "channel is required")
    fmt_ = qp(q, "as", "txt")
    if fmt_ not in ("txt", "html"):
        raise ApiError(400, "as must be txt or html")
    c = Ctx.channels[cid]
    name = Ctx.channel_label(cid) or cid
    where = {"dm": "Direct message", "group_dm": "Group DM"}.get(c.get("kind"), Ctx.guild_label(c.get("guild_key")) or "Server")
    w, a = msg_where(q, "m")  # includes the channel, and from/to when given
    data = rows(f"SELECT m.ts, {mt('m.')}m.content, m.attachments FROM messages m{where_sql(w)} ORDER BY m.ts, m.id", a)
    me = (Ctx.users.get(Ctx.meta.get("user_id") or "") or {}).get("display") or "You"
    title = f"{name} ({where})"
    note = (f"{len(data):,} messages · exported {wall_str(int(time.time() * 1000))} from your Discord data package. "
            "The package only holds your own messages. Times are in the time zone you sent them from.")
    if fmt_ == "txt":
        out = [title, note, ""]
        last_day = None
        for r in data:
            d = wall_str(r["ts"], "%A, %d %B %Y", r.get("tz"))
            if d != last_day:
                out += ["", f"--- {d} ---"]
                last_day = d
            text = (r["content"] or "").replace("\r\n", "\n")
            out.append(f"[{wall_str(r['ts'], '%H:%M', r.get('tz'))}] {me}: " + text.replace("\n", "\n        "))
            for u in (r["attachments"] or "").split():
                out.append(f"        attachment: {u}")
        return FileResponse(f"{name} ({where}).txt", ("\n".join(out) + "\n").encode("utf-8"), "text/plain; charset=utf-8")
    from html import escape as esc
    parts = [f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\">"
             f"<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
             f"<title>{esc(title)}</title><style>{EXPORT_CSS}</style></head><body><main>"
             f"<h1>{esc(name)}</h1><div class=\"meta\">{esc(where)} · {esc(note)}</div>"]
    last_day = None
    for r in data:
        d = wall_str(r["ts"], "%A, %d %B %Y", r.get("tz"))
        if d != last_day:
            parts.append(f"<div class=\"day\">{esc(d)}</div>")
            last_day = d
        body = esc(r["content"] or "") or "<span class=\"e\">(no text: probably a sticker, embed or call)</span>"
        atts = "".join(f"<span class=\"a\">{esc(u)}</span>" for u in (r["attachments"] or "").split())
        parts.append(f"<div class=\"m\"><span class=\"t\">{wall_str(r['ts'], '%H:%M', r.get('tz'))}</span><div class=\"c\">{body}{atts}</div></div>")
    parts.append("</main></body></html>")
    return FileResponse(f"{name} ({where}).html", "".join(parts).encode("utf-8"), "text/html; charset=utf-8")


def api_recap_years(q):
    data = rows(f"SELECT {period_expr(msec(), 'year')} y, COUNT(*) n FROM messages GROUP BY y ORDER BY y")
    ev = {r["y"]: r["n"] for r in rows("SELECT substr(day,1,4) y, SUM(nu) n FROM event_daily GROUP BY y")}
    years = sorted(set([r["y"] for r in data]) | set(ev))
    m = {r["y"]: r["n"] for r in data}
    return {"years": [{"year": y, "messages": m.get(y, 0), "events": ev.get(y, 0)} for y in years if y]}


def api_recap(q):
    """A 'year in review' for one calendar year (local time)."""
    Ctx.load()
    year = qp(q, "year")
    if not year or not re.fullmatch(r"\d{4}", year):
        raise ApiError(400, "year=YYYY is required")

    def compute():
        f, t = f"{year}-01-01", f"{year}-12-31"
        qq = {"from": [f], "to": [t]}
        lo, hi = day_to_ms(f), day_to_ms(t, end=True)
        rw, ra = msg_day_range("", f, t)
        R = " AND ".join(rw)
        s = one(f"""SELECT COUNT(*) n, SUM(length) chars, AVG(length) avg_len, SUM(n_words) words, SUM(n_att) atts,
                   COUNT(DISTINCT channel_id) channels FROM messages WHERE {R}""", ra) or {}
        days = rows(f"SELECT date({msec()},'unixepoch') d, COUNT(*) n FROM messages WHERE {R} GROUP BY d ORDER BY d", ra)
        (best_len, bs, be), _ = streaks([r["d"] for r in days])
        per_month = {r["p"]: r["n"] for r in rows(
            f"SELECT {period_expr(msec(), 'month')} p, COUNT(*) n FROM messages WHERE {R} GROUP BY p", ra)}
        months = [{"period": f"{year}-{i:02d}", "value": per_month.get(f"{year}-{i:02d}", 0)} for i in range(1, 13)]
        wd = rows(f"SELECT CAST(strftime('%w', {msec()},'unixepoch') AS INTEGER) d, COUNT(*) n FROM messages WHERE {R} GROUP BY d", ra)
        hr = rows(f"SELECT CAST(strftime('%H', {msec()},'unixepoch') AS INTEGER) h, COUNT(*) n FROM messages WHERE {R} GROUP BY h", ra)
        names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
        top = rows(f"""SELECT channel_id, COUNT(*) n FROM messages WHERE {R} GROUP BY channel_id ORDER BY n DESC LIMIT 5""", ra)
        for r in top:
            c = Ctx.channels.get(r["channel_id"]) or {}
            r["name"] = Ctx.channel_label(r["channel_id"]) or r["channel_id"]
            r["where"] = {"dm": "DM", "group_dm": "Group DM"}.get(c.get("kind"), Ctx.guild_label(c.get("guild_key")) or "Server")
        srv = rows(f"""SELECT guild_key, COUNT(*) n FROM messages WHERE kind='guild' AND {R} GROUP BY guild_key ORDER BY n DESC LIMIT 3""", ra)
        for r in srv:
            r["name"] = Ctx.guild_label(r["guild_key"]) or r["guild_key"]
        new_convs = scalar("SELECT COUNT(*) FROM channels WHERE first_ts >= ? AND first_ts < ?", (lo, hi), 0)
        joined = scalar("SELECT COUNT(DISTINCT guild_id) FROM guild_events WHERE dup = 0 AND kind IN ('guild_joined','accepted_instant_invite') AND ts >= ? AND ts < ?", (lo, hi), 0)
        left = scalar("SELECT COUNT(DISTINCT guild_id) FROM guild_events WHERE dup = 0 AND kind = 'leave_guild' AND ts >= ? AND ts < ?", (lo, hi), 0)
        words, emoji = word_emoji_counts(qq) if s.get("n") else (Counter(), Counter())

        def ev(name):
            tid = Ctx.type_by_name.get(name)
            return scalar("SELECT SUM(nu) FROM event_daily WHERE type_id = ? AND day BETWEEN ? AND ?", (tid, f, t), 0) if tid else 0
        voice_ms = scalar("SELECT SUM(duration_ms) FROM voice WHERE dup = 0 AND kind = 'leave' AND ts >= ? AND ts < ?", (lo, hi), 0)
        game = one("""SELECT coalesce(name, app_id) g, MAX(app_id) app_id, MAX(name) name, COUNT(DISTINCT date(loc(ts),'unixepoch')) days
                      FROM games WHERE dup = 0 AND ts >= ? AND ts < ? GROUP BY g ORDER BY days DESC LIMIT 1""", (lo, hi))
        first = one(f"SELECT id, channel_id, ts, {mt()}content FROM messages WHERE {R} AND length > 0 ORDER BY ts, id LIMIT 1", ra)
        busiest = max(days, key=lambda r: r["n"]) if days else None
        # which activity numbers the package can answer at all (0 vs "not in your package")
        has = lambda *names: any(n in Ctx.type_by_name for n in names)
        available = {"app_opens": has("app_opened"), "sessions": has("session_start"), "reactions": has("add_reaction"),
                     "calls": has("start_call"), "streams": has("video_stream_started"),
                     "voice_hours": has("leave_voice_channel"), "spotify": has("spotify_listen_along_started"),
                     "edits": has("message_edited"), "deletes": has("message_deleted"),
                     "top_game": bool(scalar("SELECT 1 FROM games LIMIT 1", (), 0))}
        return {
            "missing_logs": missing_logs(),
            "available": available,
            "year": year,
            "messages": {**s, "active_days": len(days), "per_active_day": round(s["n"] / len(days), 1) if days else 0},
            "streak": {"days": best_len, "start": str(bs) if bs else None, "end": str(be) if be else None},
            "busiest_day": busiest,
            "busiest_month": max(months, key=lambda r: r["value"]) if s.get("n") else None,
            "busiest_weekday": names[max(wd, key=lambda r: r["n"])["d"]] if wd else None,
            "busiest_hour": max(hr, key=lambda r: r["n"])["h"] if hr else None,
            "hours": [next((r["n"] for r in hr if r["h"] == i), 0) for i in range(24)],
            "months": table([("period", "Month"), ("value", "Messages", "num")], months, bucket="month"),
            "top_conversations": top, "top_servers": srv,
            "new_conversations": new_convs, "servers_joined": joined, "servers_left": left,
            "top_words": [{"word": k, "n": v} for k, v in words.most_common(10)],
            "top_emoji": [{"emoji": k, "n": v} for k, v in emoji.most_common(10)],
            "activity": {"app_opens": ev("app_opened"), "sessions": ev("session_start"), "reactions": ev("add_reaction"),
                         "calls": ev("start_call"), "streams": ev("video_stream_started"), "voice_hours": round((voice_ms or 0) / 3600000, 1),
                         "spotify": ev("spotify_listen_along_started"), "edits": ev("message_edited"), "deletes": ev("message_deleted")},
            "top_game": {"name": app_name(game["app_id"], game["name"]), "days": game["days"]} if game else None,
            "first_message": {"id": str(first["id"]), "channel_id": first["channel_id"], "ts": first["ts"], "tz": first.get("tz"),
                              "channel": Ctx.channel_label(first["channel_id"]), "content": (first["content"] or "")[:280]} if first else None,
        }
    return cached(("recap", year), compute)


ROUTES = {
    **SETUP_ROUTES,
    "/api/meta": api_meta,
    "/api/overview": api_overview,
    "/api/report": api_report,
    "/api/messages/tree": api_messages_tree,
    "/api/messages/list": api_messages_list,
    "/api/messages/mentions": api_mentions,
    "/api/messages/search": api_messages_search,
    "/api/messages/timeline": api_messages_timeline,
    "/api/messages/heatmap": api_messages_heatmap,
    "/api/messages/top": api_messages_top,
    "/api/messages/words": api_messages_words,
    "/api/messages/emoji": api_messages_emoji,
    "/api/messages/summary": api_messages_summary,
    "/api/messages/links": api_messages_links,
    "/api/messages/lengths": api_messages_lengths,
    "/api/messages/attachments": api_messages_attachments,
    "/api/insights": api_insights,
    "/api/habits": api_habits,
    "/api/messages/export": api_messages_export,
    "/api/messages/phrases": api_messages_phrases,
    "/api/messages/suggest": api_messages_suggest,
    "/api/messages/search_timeline": api_messages_search_timeline,
    "/api/reactions": api_reactions,
    "/api/recap/years": api_recap_years,
    "/api/recap": api_recap,
    "/api/activity/overview": api_activity_overview,
    "/api/activity/types": api_activity_types,
    "/api/activity/timeline": api_activity_timeline,
    "/api/activity/heatmap": api_activity_heatmap,
    "/api/activity/events": api_activity_events,
    "/api/activity/event": api_activity_event,
    "/api/activity/fields": api_activity_fields,
    "/api/activity/voice": api_activity_voice,
    "/api/activity/sessions": api_activity_sessions,
    "/api/activity/games": api_activity_games,
    "/api/activity/game-timeline": api_activity_game_timeline,
    "/api/activity/links": api_activity_links,
    "/api/privacy/values": api_privacy_values,
    "/api/privacy/timeline": api_privacy_timeline,
    "/api/privacy/profile": api_privacy_profile,
    "/api/servers": api_servers,
    "/api/servers/detail": api_server_detail,
    "/api/activities": api_activities,
    "/api/ads": api_ads,
    "/api/account": api_account,
    "/api/account/relationships": api_relationships,
    "/api/account/export": api_export_table,
    "/api/account/playtime": api_playtime,
    "/api/docs": api_docs_list,
    "/api/doc": api_doc,
}


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def to_csv(payload) -> bytes:
    """Turn a table payload (or a dict holding exactly one table under 'table') into CSV."""
    if not (isinstance(payload, dict) and "columns" in payload and "rows" in payload):
        raise ApiError(400, "this endpoint has no table to export")
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = payload["columns"]
    w.writerow([c["label"] for c in cols])
    for r in payload["rows"]:
        out = []
        for c in cols:
            v = r.get(c["key"])
            if isinstance(v, (list, dict)):
                v = json.dumps(v, ensure_ascii=False)
            if isinstance(v, str):
                v = v.replace("\x02", "").replace("\x03", "")
                if v[:1] in ("=", "+", "-", "@") and not re.match(r"^-?\d", v):
                    v = "'" + v  # neutralise spreadsheet formulas
            out.append(v)
        w.writerow(out)
    if payload.get("note"):
        w.writerow([])
        w.writerow([payload["note"]])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def pick_table(payload, name):
    if name and isinstance(payload, dict) and isinstance(payload.get(name), dict):
        return payload[name]
    return payload


class Handler(BaseHTTPRequestHandler):
    server_version = APP_NAME + "/" + __version__
    sys_version = ""
    allowed_hosts: set = set()
    httpd = None

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _headers(self, status, ctype, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body), {"Cache-Control": "no-store"})
        self.wfile.write(body)

    def do_POST(self):
        try:
            self._post()
        finally:
            close_db()

    def do_GET(self):
        try:
            self._get()
        finally:
            close_db()

    def _post(self):
        """Local settings and setup actions. Same-origin JSON only, so no other site can post here."""
        host = (self.headers.get("Host") or "").lower()
        origin = (self.headers.get("Origin") or "").lower()
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        fn = POST_ROUTES.get(urlsplit(self.path).path)
        if host not in self.allowed_hosts or (origin and origin != f"http://{host}") or ctype != "application/json":
            return self.send_json({"error": "forbidden"}, 403)
        if fn is None or not 0 < length <= 10_000:
            return self.send_json({"error": "bad request"}, 400)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("not an object")
            self.send_json(fn(body))
        except ApiError as ex:
            self.send_json({"error": str(ex)}, ex.status)
        except ValueError:
            self.send_json({"error": "invalid JSON"}, 400)
        except Exception as ex:  # report, never crash the server
            traceback.print_exc()
            self.send_json({"error": f"{type(ex).__name__}: {ex}"}, 500)

    def data_gate(self) -> bool:
        """True (and an answer sent) when there is no usable database to read right now."""
        if setup.JOB.busy():
            self.send_json({"error": "An import is running. The viewer opens again when it is done.", "setup": True}, 503)
            return True
        st = setup.db_state()["state"]
        if st != "ready":
            msg = {"none": "Nothing is imported yet.", "outdated": "This version needs to import your package again.",
                   "broken": "The imported data can't be read. Import your package again."}.get(st, "Not ready.")
            self.send_json({"error": msg, "setup": True}, 409)
            return True
        return False

    def _get(self):
        host = (self.headers.get("Host") or "").lower()
        if host not in self.allowed_hosts:
            body = b"Forbidden host"
            self._headers(403, "text/plain", len(body))
            self.wfile.write(body)
            return
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        q = parse_qs(parts.query, keep_blank_values=False)
        try:
            if path.startswith("/api/"):
                fn = ROUTES.get(path)
                if fn is None:
                    raise ApiError(404, "unknown endpoint")
                if path not in SETUP_ROUTES and self.data_gate():
                    return
                payload = fn(q)
                if isinstance(payload, FileResponse):
                    self._headers(200, payload.mime, len(payload.body), {
                        "Content-Disposition": f"attachment; filename=\"{payload.ascii_name}\"; filename*=UTF-8''{quote(payload.name)}",
                        "Cache-Control": "no-store"})
                    self.wfile.write(payload.body)
                elif qp(q, "format") == "csv":
                    body = to_csv(pick_table(payload, qp(q, "table")))
                    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", qp(q, "filename") or path.strip("/").replace("/", "_"))
                    self._headers(200, "text/csv; charset=utf-8", len(body),
                                  {"Content-Disposition": f'attachment; filename="{name}.csv"', "Cache-Control": "no-store"})
                    self.wfile.write(body)
                else:
                    self.send_json(payload)
            elif path.startswith("/media/"):
                if not self.data_gate():
                    self.serve_media(path[len("/media/"):])
            else:
                self.serve_static(path)
        except ApiError as ex:
            self.send_json({"error": str(ex)}, ex.status)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as ex:  # report, never crash the server
            traceback.print_exc()
            try:
                self.send_json({"error": f"{type(ex).__name__}: {ex}"}, 500)
            except Exception:
                pass

    def serve_media(self, rel):
        r = db().execute("SELECT mime, data FROM media WHERE path = ?", (rel,)).fetchone()
        if not r:
            self._headers(404, "text/plain", 0)
            return
        self._headers(200, r[0], len(r[1]), {"Cache-Control": "max-age=86400"})
        self.wfile.write(r[1])

    def serve_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        target = (STATIC_DIR / path.lstrip("/")).resolve()
        if STATIC_DIR.resolve() not in target.parents or not target.is_file():
            # single-page app: unknown paths get the shell
            target = STATIC_DIR / "index.html"
        body = target.read_bytes()
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        if target.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        self._headers(200, ctype, len(body), {"Cache-Control": "no-cache"})
        self.wfile.write(body)


def free_port(preferred: int) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 50)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free port")


LOCK_PATH = DATA_DIR / "server.lock"
INFO_PATH = DATA_DIR / "server.json"


def single_instance():
    """Hold data/server.lock while running. Returns the open lock file, or None if another copy runs."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_PATH, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


def running_url() -> str | None:
    """Address of the copy that is already running, if it is answering."""
    try:
        url = json.loads(INFO_PATH.read_text(encoding="utf-8"))["url"]
    except Exception:
        return None
    if not re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}/", url or ""):
        return None
    try:
        import urllib.request
        with urllib.request.urlopen(url + "api/setup/status", timeout=2) as r:
            return url if r.status == 200 else None
    except Exception:
        return None


def main(argv=None):
    utf8_console()
    ap = argparse.ArgumentParser(description=f"Serve {APP_NAME} on 127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    lock = single_instance()
    if lock is None:
        url = running_url()
        if url:
            print(f"\n  {APP_NAME} is already running at {url} . Opening it in your browser.")
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        print(f"\n  Another copy of {APP_NAME} is starting or still closing. Wait a moment and try again.")
        return 1
    port = free_port(args.port)
    Handler.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    Handler.httpd = httpd
    url = f"http://127.0.0.1:{port}/"
    INFO_PATH.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
    print(f"\n  {APP_NAME} {__version__} is running at {url}")
    print("  It is not a website: only this computer can open it, and nothing is sent anywhere.")
    print("  Keep this window open while you use it. Close it (or press Ctrl+C) to stop.\n")
    cloud = synced_folder(ROOT)
    if cloud:
        print(f"  WARNING: this program is in a {cloud} folder, so your imported messages would be uploaded to\n"
              f"  {cloud}. Move the {ROOT.name} folder somewhere that isn't synced (for example C:\\{APP_NAME}).\n")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        setup.JOB.cancel()
        httpd.server_close()
        try:
            INFO_PATH.unlink()
        except OSError:
            pass
        lock.close()
    print(f"  {APP_NAME} stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
