"""Local time as you saw it: the time zone each message or event was sent from.

Discord logs the IANA time zone of the sending device (``time_zone``) on most activity
events, including ``send_message``. The ingest turns those into a timeline of UTC offsets
(``tz_spans``) and stores the exact offset of every message (``messages.tz``), so the
viewer counts hours and days in the zone you were in, not the one this PC is in today.

Time-zone rules come from, in order:

1. ``zoneinfo`` with the system database (Linux, macOS), or
2. ICU, which ships with Windows 10 (version 1903) and later as ``icu.dll``.

Neither needs an install. Without either, or without any zone in the package, every
offset falls back to this PC's local time, as before.
"""
from __future__ import annotations

import bisect
import ctypes
import time
from datetime import datetime, timedelta, timezone

HOUR_MS = 3_600_000
MIN_MS = 60_000
FAR_PAST = -(1 << 62)


def pc_offset_min(ms: int) -> int:
    """This PC's UTC offset in minutes at ``ms`` (daylight saving included)."""
    try:
        return int(time.localtime(ms / 1000).tm_gmtoff // 60)
    except (OverflowError, OSError, ValueError):
        return int(time.localtime().tm_gmtoff // 60)


# ---------------------------------------------------------------------------
# zone rules
# ---------------------------------------------------------------------------
class _ZoneInfoRules:
    name = "zoneinfo"

    def __init__(self):
        import zoneinfo
        if not zoneinfo.available_timezones():
            raise OSError("no time-zone database")
        self._zi = zoneinfo
        self._cache: dict[str, object] = {}

    def valid(self, zone: str) -> bool:
        try:
            self._cache[zone] = self._zi.ZoneInfo(zone)
            return True
        except Exception:
            return False

    def offset(self, zone: str, ms: int) -> int:
        z = self._cache.get(zone) or self._zi.ZoneInfo(zone)
        d = datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(z)
        return int(d.utcoffset() // timedelta(minutes=1))


class _IcuRules:
    name = "icu"
    ZONE_OFFSET, DST_OFFSET = 15, 16

    def __init__(self):
        icu = ctypes.WinDLL("icu.dll")  # raises on other systems / old Windows
        vp, i32, pint = ctypes.c_void_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int)
        icu.ucal_open.restype = vp
        icu.ucal_open.argtypes = [ctypes.c_wchar_p, i32, ctypes.c_char_p, ctypes.c_int, pint]
        icu.ucal_setMillis.argtypes = [vp, ctypes.c_double, pint]
        icu.ucal_get.argtypes = [vp, ctypes.c_int, pint]
        icu.ucal_close.argtypes = [vp]
        icu.ucal_getCanonicalTimeZoneID.restype = i32
        icu.ucal_getCanonicalTimeZoneID.argtypes = [ctypes.c_wchar_p, i32, ctypes.c_wchar_p, i32,
                                                    ctypes.POINTER(ctypes.c_byte), pint]
        self._icu = icu
        self._cals: dict[str, int] = {}

    def valid(self, zone: str) -> bool:
        st, sys_id = ctypes.c_int(0), ctypes.c_byte(0)
        buf = ctypes.create_unicode_buffer(128)
        self._icu.ucal_getCanonicalTimeZoneID(zone, len(zone), buf, 128, ctypes.byref(sys_id), ctypes.byref(st))
        return st.value <= 0 and bool(sys_id.value)

    def offset(self, zone: str, ms: int) -> int:
        st = ctypes.c_int(0)
        cal = self._cals.get(zone)
        if cal is None:
            cal = self._cals[zone] = self._icu.ucal_open(zone, len(zone), b"en_US", 1, ctypes.byref(st))
        self._icu.ucal_setMillis(cal, float(ms), ctypes.byref(st))
        total = self._icu.ucal_get(cal, self.ZONE_OFFSET, ctypes.byref(st)) + \
            self._icu.ucal_get(cal, self.DST_OFFSET, ctypes.byref(st))
        return total // MIN_MS


def zone_rules():
    """The first available source of time-zone rules, or None."""
    for cls in (_ZoneInfoRules, _IcuRules):
        try:
            rules = cls()
            # self-test with a zone that has daylight saving: Sydney is UTC+11 in January
            if rules.valid("Australia/Sydney") and rules.offset("Australia/Sydney", 1_705_300_000_000) == 660:
                return rules
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# building the offset timeline (ingest)
# ---------------------------------------------------------------------------
class ZoneOffsets:
    """Cached ``(zone, ms) -> offset minutes``; unknown zones and missing rules give None."""

    def __init__(self, rules):
        self.rules = rules
        self._valid: dict[str, bool] = {}
        self._cache: dict[tuple[str, int], int] = {}

    def ok(self, zone) -> bool:
        if not zone or self.rules is None:
            return False
        v = self._valid.get(zone)
        if v is None:
            try:
                v = self._valid[zone] = self.rules.valid(zone)
            except Exception:
                v = self._valid[zone] = False
        return v

    def __call__(self, zone, ms):
        if ms is None or not self.ok(zone):
            return None
        # offsets change only at daylight-saving transitions, which fall on quarter hours
        k = (zone, ms // 900_000)
        v = self._cache.get(k)
        if v is None:
            v = self._cache[k] = self.rules.offset(zone, k[1] * 900_000)
        return v


def build_spans(points, offsets: ZoneOffsets) -> list[tuple[int, int]]:
    """Turn time-ordered ``(ms, zone)`` points into ``[(start_ms, offset_min), ...]``.

    Each run of points in the same zone owns the time up to halfway to the next run.
    Daylight-saving changes inside a run become their own spans. Spans with the same
    offset are merged, and the first span reaches back to the distant past.
    """
    runs: list[list] = []  # [first_ms, last_ms, zone]
    for ms, zone in points:
        if not offsets.ok(zone):
            continue
        if runs and runs[-1][2] == zone:
            runs[-1][1] = ms
        else:
            runs.append([ms, ms, zone])
    if not runs:
        return []
    bounds = [FAR_PAST] + [(runs[i][1] + runs[i + 1][0]) // 2 for i in range(len(runs) - 1)]
    out: list[tuple[int, int]] = []

    def add(start, off):
        # spans must start at strictly increasing times; a later fact at the same moment wins
        if out and start <= out[-1][0]:
            out.pop()
            if out and out[-1][1] == off:
                return
        if not out or out[-1][1] != off:
            out.append((start, off))

    for i, (first, last, zone) in enumerate(runs):
        lo = bounds[i]
        hi = bounds[i + 1] if i + 1 < len(bounds) else last + 366 * 24 * HOUR_MS
        start = max(lo, first - 366 * 24 * HOUR_MS)  # rules before the first sighting matter little
        cur = offsets(zone, start)
        add(lo, cur)
        t = (start // HOUR_MS + 1) * HOUR_MS
        while t < hi:
            off = offsets(zone, t)
            if off != cur:
                # find the transition minute inside the last hour
                a, b = t - HOUR_MS, t
                while b - a > MIN_MS:
                    mid = (a + b) // 2 // MIN_MS * MIN_MS
                    if mid <= a:
                        break
                    if offsets.rules.offset(zone, mid) == cur:
                        a = mid
                    else:
                        b = mid
                add(max(b, lo), off)
                cur = off
            t += HOUR_MS
    return out


# ---------------------------------------------------------------------------
# using the timeline (ingest rollups and server)
# ---------------------------------------------------------------------------
class Clock:
    """Maps UTC ms to the local offset in force at that moment."""

    def __init__(self, spans: list[tuple[int, int]] | None = None):
        spans = sorted(spans or [])
        self.starts = [s for s, _ in spans]
        self.offs = [o for _, o in spans]
        self.sender = bool(spans)

    def offset(self, ms) -> int:
        if ms is None:
            return 0
        if not self.sender:
            return pc_offset_min(ms)
        i = bisect.bisect_right(self.starts, ms) - 1
        return self.offs[i if i >= 0 else 0]

    _lo = _hi = 0
    _off = 0

    def local_s(self, ms):
        """Local wall-clock seconds, for SQLite's ``'unixepoch'`` modifier."""
        if ms is None:
            return None
        if self._lo <= ms < self._hi:  # rows mostly come in time order: reuse the last span
            return ms // 1000 + self._off * 60
        if not self.sender:
            return ms // 1000 + pc_offset_min(ms) * 60
        i = max(bisect.bisect_right(self.starts, ms) - 1, 0)
        self._lo = self.starts[i] if i else FAR_PAST
        self._hi = self.starts[i + 1] if i + 1 < len(self.starts) else 1 << 62
        self._off = self.offs[i]
        return ms // 1000 + self._off * 60

    def wall(self, ms) -> datetime | None:
        """Naive datetime of the local wall-clock time."""
        if ms is None:
            return None
        return datetime(1970, 1, 1) + timedelta(milliseconds=ms + self.offset(ms) * MIN_MS)

    def from_wall(self, d: datetime) -> int:
        """UTC ms of a naive local wall-clock datetime."""
        naive = int((d - datetime(1970, 1, 1)) / timedelta(milliseconds=1))
        guess = naive - self.offset(naive) * MIN_MS
        return naive - self.offset(guess) * MIN_MS

    def install(self, con) -> None:
        """Register ``loc(ms)`` (local seconds) on an SQLite connection."""
        con.create_function("loc", 1, self.local_s, deterministic=True)
