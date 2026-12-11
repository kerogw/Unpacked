"""Build a made-up Discord data package, to try Unpacked before your own package arrives.

Run with:  py -m app.demo [OUT.zip]

Everything in it is invented: the people, servers, messages, games, devices and places.
IP addresses come from the ranges reserved for documentation (192.0.2.x, 198.51.100.x,
203.0.113.x), e-mail addresses use example.com and the phone number is a 555 number.
The same seed always gives the same package, so tests and screenshots are repeatable.

Like a package from someone who turned off "Use data to personalize my Discord experience",
it has no Activity/modelling folder.
"""
from __future__ import annotations

import base64
import json
import random
import struct
import sys
import zipfile
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .common import DEMO_NAME, DISCORD_EPOCH_MS

START = date(2024, 3, 1)
END = date(2026, 11, 30)

ME = {"username": "demo.user", "global_name": "Demo User"}
FRIENDS = [  # username, display name, how chatty the DM is (messages on an active day)
    ("mira.quill", "Mira", 9.0), ("theo.bramble", "Theo", 5.0), ("juno.pike", "Juno", 3.5),
    ("rafe.linden", "Rafe", 2.0), ("ivy.marsh", "Ivy", 1.2), ("otto.fenn", "Otto", 0.6),
]
GROUPS = [("Weekend Crew", ["mira.quill", "theo.bramble", "juno.pike"], 4.0),
          (None, ["rafe.linden", "ivy.marsh"], 0.8)]
SERVERS = [  # name, channels (name, chattiness), owned
    ("Pixel Pals", [("general", 3.0), ("memes", 1.6), ("looking-for-group", 1.2), ("screenshots", 0.5)], False),
    ("Book Nook", [("general", 1.4), ("currently-reading", 0.9), ("book-club", 0.7)], True),
    ("Late Night Lofi", [("chat", 1.0), ("song-requests", 0.6)], False),
    ("Study Hall", [("homework-help", 0.8), ("off-topic", 0.6)], False),
]
FORMER_SERVER = ("Old Raid Team", [("raid-planning", 1.5)])
GAMES = [("Starforge Tactics", 0.45), ("Moss & Mortar", 0.3), ("Neon Drift", 0.18), ("Puzzle Pagoda", 0.07)]
EMOJI = ["😂", "👍", "🔥", "❤️", "😭", "🎮", "✨", "👀", "🙏", "😅", "🙌", "💀"]
CUSTOM_EMOJI = [("pog", 1), ("catjam", 1), ("bookworm", 2), ("gg", 1)]
SONGS = ["Moonlit Arcade", "Paper Lanterns", "Static Bloom", "Rainy Platform", "Velvet Circuit"]
BOOKS = ["The Glass Orchard", "Ninefold Harbor", "A Map of Small Hours", "The Lantern Keeper"]
FOODS = ["pizza", "ramen", "tacos", "pancakes", "curry", "dumplings", "a sandwich", "leftovers"]

SHORT = ["lol", "lmao", "same", "omg yes", "wait what", "no way", "true", "fair", "haha", "nice",
         "ok ok", "yesss", "hmm", "brb", "gg", "ty!", "np", "real", "honestly same", "LOL"]
LINES = [
    "anyone up for {game} tonight?", "just got home, give me 10 min", "did you see the new update for {game}?",
    "i'm making {food} for dinner", "that boss fight in {game} was brutal", "ok who's hosting this weekend",
    "can't sleep again", "listening to {song} on repeat", "finished {book}, the ending got me",
    "we should do a movie night", "my internet is being weird", "running a bit late, start without me",
    "that's actually so funny", "i need coffee", "what time works for everyone?", "saturday works for me",
    "happy birthday!! 🎉", "good luck on the exam tomorrow", "how did the interview go?", "screenshot or it didn't happen",
    "new high score in {game} 😎", "this playlist is perfect for studying", "rain all day here",
    "do you remember the name of that cafe?", "we lost by one point 😭", "omw", "who wants {food}",
    "reading {book} for book club, chapter 4 is wild", "my cat just knocked over my water", "big plans this weekend?",
    "patch notes are out", "i'm so tired lol", "let's queue after dinner", "that meme is so accurate",
    "send me the link when you have it", "the soundtrack in {game} is so good", "voice in 5?",
    "thanks for helping with homework", "who's online", "good morning ☀️", "night everyone 🌙",
]
LINKS = ["https://example.com/news/patch-notes", "https://example.org/recipes/easy-ramen",
         "https://example.net/playlists/lofi-study", "https://example.com/reviews/the-glass-orchard",
         "https://example.org/events/game-night"]


class Rng(random.Random):
    def snowflake(self, ms: int) -> int:
        return ((ms - DISCORD_EPOCH_MS) << 22) | self.getrandbits(22)

    def hexs(self, n: int) -> str:
        return "".join(self.choice("0123456789abcdef") for _ in range(n))

    def b64(self) -> str:
        return base64.urlsafe_b64encode(self.getrandbits(128).to_bytes(16, "big")).decode().rstrip("=")


# ---- time helpers (the demo person lives in a made-up place on Eastern time) ----------------
def _nth_sunday(year: int, month: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def utc_offset_min(local: datetime) -> int:
    """Eastern time: UTC-5, or UTC-4 from the second Sunday in March to the first Sunday in November."""
    y = local.year
    start = datetime.combine(_nth_sunday(y, 3, 2), datetime.min.time()).replace(hour=2)
    end = datetime.combine(_nth_sunday(y, 11, 1), datetime.min.time()).replace(hour=2)
    return -240 if start <= local < end else -300


def to_utc_ms(local: datetime) -> int:
    utc = local - timedelta(minutes=utc_offset_min(local))
    return int(utc.replace(tzinfo=timezone.utc).timestamp() * 1000)


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def plain(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# ---- tiny PNG writer (avatars, icons, emoji) -------------------------------------------------
def png(size: int, rgb: tuple[int, int, int], ring: tuple[int, int, int] | None = None) -> bytes:
    rows = []
    c = (size - 1) / 2
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d = ((x - c) ** 2 + (y - c) ** 2) ** 0.5
            if d > c:
                row += bytes((0, 0, 0, 0))
            elif ring and d > c * 0.78:
                row += bytes((*ring, 255))
            else:
                row += bytes((*rgb, 255))
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
            + chunk(b"IEND", b""))


# ---- the generator ----------------------------------------------------------------------------
class Demo:
    def __init__(self, seed: int = 7):
        self.r = Rng(seed)
        r = self.r
        self.me_id = r.snowflake(int(datetime(2019, 5, 14, 18, 0, tzinfo=timezone.utc).timestamp() * 1000))
        self.people = {}
        for i, (uname, gname, chat) in enumerate(FRIENDS):
            ms = int(datetime(2017 + i % 4, 1 + i, 3 + i, tzinfo=timezone.utc).timestamp() * 1000)
            self.people[uname] = {"id": r.snowflake(ms), "username": uname, "global_name": gname, "chat": chat}
        self.blocked = {"id": r.snowflake(1_600_000_000_000), "username": "spam.bot.42", "global_name": None}
        self.pending = {"id": r.snowflake(1_700_000_000_000), "username": "new.friend", "global_name": "Nova"}
        self.files: dict[str, bytes] = {}
        self.events = {"reporting": [], "tns": [], "analytics": []}
        self.messages: dict[int, list] = {}
        self.channels: list[dict] = []
        self.guilds: list[dict] = []
        self.game_ids = {name: str(r.snowflake(1_550_000_000_000 + i * 10**9)) for i, (name, _) in enumerate(GAMES)}

    # -- structure ---------------------------------------------------------------------------
    def build_structure(self):
        r = self.r
        for uname, p in self.people.items():
            cid = r.snowflake(1_560_000_000_000 + p["id"] % 10**9)
            self.channels.append({"id": cid, "kind": "dm", "type": "DM", "label": f"Direct Message with {uname}",
                                  "recipients": [str(self.me_id), str(p["id"])], "chat": p["chat"], "friend": uname})
        for name, members, chat in GROUPS:
            cid = r.snowflake(1_610_000_000_000 + len(self.channels) * 10**8)
            self.channels.append({"id": cid, "kind": "group", "type": "GROUP_DM", "label": name or "None", "name": name,
                                  "recipients": [str(self.me_id)] + [str(self.people[m]["id"]) for m in members],
                                  "chat": chat})
        for gi, (gname, chans, owned) in enumerate(SERVERS):
            gid = r.snowflake(1_500_000_000_000 + gi * 3 * 10**10)
            joined = datetime(2024, 3 + gi * 2, 5 + gi, 20, 15)
            g = {"id": gid, "name": gname, "owned": owned, "joined": joined, "channels": []}
            for cname, chat in chans:
                cid = r.snowflake(1_520_000_000_000 + gi * 3 * 10**10 + len(g["channels"]) * 10**8)
                ch = {"id": cid, "kind": "guild", "type": "GUILD_TEXT", "name": cname, "guild": g,
                      "label": f"{cname}, {gname}", "chat": chat}
                g["channels"].append(ch)
                self.channels.append(ch)
            self.guilds.append(g)
        fname, fchans = FORMER_SERVER
        fg = {"id": r.snowflake(1_480_000_000_000), "name": fname, "former": True, "channels": [],
              "joined": datetime(2024, 3, 2, 19, 0), "left": datetime(2025, 2, 20, 22, 40)}
        for cname, chat in fchans:
            ch = {"id": r.snowflake(1_490_000_000_000), "kind": "guild", "type": "GUILD_TEXT", "name": cname,
                  "guild": fg, "label": f"Unknown channel, {fname}", "chat": chat, "bare": True}
            fg["channels"].append(ch)
            self.channels.append(ch)
        self.former = fg

    # -- text ------------------------------------------------------------------------------------
    def text(self, ch) -> tuple[str, str]:
        r = self.r
        roll = r.random()
        if roll < 0.28:
            s = r.choice(SHORT)
        else:
            s = r.choice(LINES).format(game=r.choices([g for g, _ in GAMES], [w for _, w in GAMES])[0],
                                       food=r.choice(FOODS), song=r.choice(SONGS), book=r.choice(BOOKS))
            if r.random() < 0.18:
                s += " " + r.choice(LINES).format(game=GAMES[0][0], food=r.choice(FOODS), song=r.choice(SONGS),
                                                  book=r.choice(BOOKS))
        if r.random() < 0.22:
            s += " " + r.choice(EMOJI)
        if r.random() < 0.05:
            name, n = r.choice(CUSTOM_EMOJI)
            s += f" <:{name}:{100000000000000000 + n * 7919}>"
        if ch["kind"] != "dm" and r.random() < 0.05:
            s = f"<@{r.choice(list(self.people.values()))['id']}> " + s
        if r.random() < 0.025:
            s += " " + r.choice(LINKS)
        elif r.random() < 0.01:
            s = f"[{r.choice(['patch notes', 'this recipe', 'the playlist'])}]({r.choice(LINKS)})"
        if r.random() < 0.012:
            s = "||" + s + "||"
        att = ""
        if r.random() < 0.035:
            kind = r.choice(["screenshot.png", "IMG_2041.jpg", "clip.mp4", "notes.pdf", "meme.gif"])
            att = (f"https://cdn.discordapp.com/attachments/{ch['id']}/{r.snowflake(1_700_000_000_000)}/{kind}"
                   f"?ex=0&is={r.hexs(8)}&hm={r.hexs(64)}&uc=dp")
            if r.random() < 0.4:
                s = ""
        return s, att

    # -- fingerprint (where the demo person's devices log in from) -------------------------------
    def fp(self, ms: int, mobile: bool, tns: bool) -> dict:
        d = {"city": "Lakeview", "region_code": "ON", "country_code": "CA", "time_zone": "America/Toronto",
             "isp": "Example Fiber"}
        if ms > 1_735_689_600_000 and ms % 7 == 0:  # some 2025+ events come from a trip
            d.update(city="Harbour City", region_code="BC", time_zone="America/Vancouver", isp="Example Mobile")
        if mobile:
            d.update(os="Android", os_version="14", browser="Discord Android", device="phone",
                     device_model="Example Phone 8", client_version="260.12")
        else:
            d.update(os="Windows", os_version="10.0.22631", browser="Discord Client", client_version="1.0.9178",
                     release_channel="stable")
        if tns:
            d["ip"] = "203.0.113." + str(10 + (ms // 86_400_000) % 40)
        return d

    def event(self, folder: str, et: str, ms: int, mobile=False, also_tns=False, **fields):
        r = self.r
        e = {"event_type": et, "event_id": r.b64(), "user_id": str(self.me_id), "event_source": "client",
             "timestamp": json.dumps(iso(ms)), "domain": "Reporting"}
        e.update(self.fp(ms, mobile, folder == "tns"))
        e.update({k: (str(v) if isinstance(v, int) and not isinstance(v, bool) else v) for k, v in fields.items()})
        self.events[folder].append(e)
        if also_tns and ms > 1_732_000_000_000:  # Trust & Safety keeps about two years
            t = dict(e)
            t.update(self.fp(ms, mobile, True))
            self.events["tns"].append(t)
        return e

    # -- the year by day ---------------------------------------------------------------------
    def simulate(self):
        r = self.r
        day = START
        friends_added = set()
        while day <= END:
            wd = day.weekday()
            season = 1.0 + 0.35 * (day.month in (6, 7, 8, 12)) - 0.25 * (day.month in (3, 4))
            trend = 0.75 + 0.5 * ((day - START).days / (END - START).days)
            vacation = date(2025, 8, 4) <= day <= date(2025, 8, 15)
            busy = 1.0 if wd < 4 else 1.5
            mobile_day = r.random() < 0.35
            # sessions
            quiet = date(2026, 3, 9) <= day <= date(2026, 3, 13) or date(2025, 11, 17) <= day <= date(2025, 11, 20)
            if (vacation and r.random() < 0.7) or quiet or r.random() < 0.09:
                day += timedelta(days=1)
                continue
            n_sessions = 1 + (r.random() < 0.6) + (r.random() < 0.25 * busy)
            for s in range(n_sessions):
                start_h = r.choice([8, 12, 17, 19, 20, 21, 22]) if s else r.choice([7, 8, 9, 16, 18])
                st = datetime.combine(day, datetime.min.time()) + timedelta(hours=start_h, minutes=r.randrange(60))
                ms = to_utc_ms(st)
                sess = r.b64()
                mob = mobile_day and s == 0
                self.event("reporting", "app_opened", ms, mob, also_tns=True,
                           opened_from=r.choice(["launcher", "launcher", "notification", "deeplink"]))
                self.event("reporting", "session_start", ms + 400, mob, also_tns=True, session=sess)
                self.event("reporting", "session_end", ms + 400 + r.randrange(10, 140) * 60_000, mob, also_tns=True,
                           session=sess)
                if r.random() < 0.5:
                    self.event("analytics", "channel_opened", ms + 2000, mob, channel_type=1)
            # messages per channel
            for ch in self.channels:
                g = ch.get("guild")
                if g and (datetime.combine(day, datetime.min.time()) < g["joined"]
                          or (g.get("left") and datetime.combine(day, datetime.min.time()) > g["left"])):
                    continue
                if ch["kind"] == "dm" and ch["friend"] not in friends_added:
                    friends_added.add(ch["friend"])
                    self.event("reporting", "update_relationship", to_utc_ms(datetime.combine(day, datetime.min.time())
                                                                             + timedelta(hours=19)),
                               type=1, is_initiator=r.random() < 0.5)
                lam = ch["chat"] * season * trend * busy * (0.25 if vacation else 1.0)
                if r.random() > min(0.92, 0.18 + lam / 6):
                    continue
                n = max(1, int(r.expovariate(1 / max(lam, 0.3))))
                if r.random() < 0.004:
                    n *= 6  # a few very busy days
                hour = r.choices(range(24), [1, .4, .2, .1, .1, .1, .3, 1, 2, 2, 2, 3, 3, 3, 3, 3, 4, 5, 6, 7, 8, 8, 6, 3])[0]
                t = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour, minutes=r.randrange(60))
                for _ in range(min(n, 120)):
                    t += timedelta(seconds=r.randrange(8, 420))
                    if t.date() != day:
                        break
                    ms = to_utc_ms(t) + r.randrange(1000)
                    text, att = self.text(ch)
                    mid = r.snowflake(ms)
                    self.messages.setdefault(ch["id"], []).append((mid, ms, text, att))
                    self.event("reporting", "send_message", ms, mobile_day, also_tns=True, message_id=str(mid),
                               channel_id=str(ch["id"]), channel=str(ch["id"]),
                               guild_id=str(g["id"]) if g else None, channel_type={"dm": 1, "group": 3}.get(ch["kind"], 0),
                               length=len(text), word_count=len(text.split()), num_attachments=1 if att else 0)
                    if r.random() < 0.03:
                        self.event("reporting", "message_edited", ms + 30_000, mobile_day, message_id=str(mid))
            # reactions
            for _ in range(int(r.expovariate(1 / 2.5))):
                ms = to_utc_ms(datetime.combine(day, datetime.min.time()) + timedelta(hours=r.randrange(9, 24), minutes=r.randrange(60)))
                if r.random() < 0.15:
                    nm, n = r.choice(CUSTOM_EMOJI)
                    self.event("reporting", "add_reaction", ms, mobile_day, emoji_name=nm, emoji_id=str(100000000000000000 + n * 7919))
                else:
                    self.event("reporting", "add_reaction", ms, mobile_day,
                               emoji_name=r.choices(EMOJI, [8, 9, 5, 6, 3, 2, 2, 3, 1, 2, 1, 2])[0])
            # voice and games in the evening
            if not vacation and r.random() < (0.32 if wd < 4 else 0.55):
                g = r.choice([x for x in self.guilds if datetime.combine(day, datetime.min.time()) >= x["joined"]] or self.guilds[:1])
                game = r.choices([n for n, _ in GAMES], [w for _, w in GAMES])[0]
                st = datetime.combine(day, datetime.min.time()) + timedelta(hours=r.choice([19, 20, 21, 22]), minutes=r.randrange(60))
                ms = to_utc_ms(st)
                dur = r.randrange(15, 210) * 60_000
                vc = str(r.snowflake(1_530_000_000_000))
                self.event("reporting", "join_voice_channel", ms, False, also_tns=True, guild_id=str(g["id"]),
                           channel_id=vc, channel_type=2, voice_state_count=r.randrange(2, 6), game_name=game,
                           game_id=self.game_ids[game])
                self.event("reporting", "leave_voice_channel", ms + dur, False, also_tns=True, guild_id=str(g["id"]),
                           channel_id=vc, channel_type=2, duration=dur, max_voice_state_count=r.randrange(2, 7))
                self.event("reporting", "application_opened", ms - 120_000, False, application_id=self.game_ids[game],
                           application_name=game, type="launch")
                self.event("reporting", "application_closed", ms + dur + 60_000, False, application_id=self.game_ids[game],
                           application_name=game, activity_duration_s=dur // 1000 + 180)
                for k in range(0, dur // 1_800_000 + 1):
                    self.event("analytics", "client_heartbeat", ms + k * 1_800_000, False,
                               client_heartbeat_current_game_name=game,
                               client_heartbeat_current_game_id=self.game_ids[game])
                if r.random() < 0.25:
                    self.event("reporting", "video_stream_started", ms + 300_000, False, share_game_name=game,
                               share_game_id=self.game_ids[game], participant_type=r.choice(["streamer", "receiver"]))
            if r.random() < 0.05:
                ms = to_utc_ms(datetime.combine(day, datetime.min.time()) + timedelta(hours=21))
                self.event("reporting", "start_call", ms, mobile_day, channel_type=1)
            if r.random() < 0.02:
                ms = to_utc_ms(datetime.combine(day, datetime.min.time()) + timedelta(hours=15))
                self.event("reporting", "spotify_listen_along_started", ms, False)
            if r.random() < 0.01:
                ms = to_utc_ms(datetime.combine(day, datetime.min.time()) + timedelta(hours=10))
                self.event("reporting", "login_successful", ms, mobile_day, also_tns=True, login_method="password")
            day += timedelta(days=1)
        # server joins and the one you left
        for g in self.guilds + [self.former]:
            ms = to_utc_ms(g["joined"])
            code = "".join(r.choice("abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
            self.event("reporting", "accepted_instant_invite", ms - 5000, False, guild_id=str(g["id"]), invite=code,
                       guild_name=g["name"])
            self.event("reporting", "guild_joined", ms, False, also_tns=True, guild_id=str(g["id"]), join_method="invite",
                       invite_code=code, guild_size=r.randrange(12, 4000), guild_name=g["name"])
        self.event("reporting", "leave_guild", to_utc_ms(self.former["left"]), False, also_tns=True,
                   guild_id=str(self.former["id"]), guild_name=self.former["name"])
        self.event("reporting", "ad_request_user_traits", to_utc_ms(datetime(2026, 6, 1, 12)), False,
                   game_ids_l30=[self.game_ids[GAMES[0][0]]], request_os="windows")
        self.event("reporting", "experiment_user_triggered", to_utc_ms(datetime(2026, 2, 1, 12)), False,
                   name="2026-01_demo_layout_test", bucket=1, revision=3)

    # -- files ---------------------------------------------------------------------------------
    def write_files(self):
        r = self.r
        put = lambda path, obj: self.files.__setitem__(path, json.dumps(obj, ensure_ascii=False, indent=None).encode("utf-8"))
        rels = [{"id": str(p["id"]), "type": "FRIEND", "nickname": None, "user_ignored": False, "is_spam_request": False,
                 "user": {"id": str(p["id"]), "username": p["username"], "global_name": p["global_name"], "avatar": None,
                          "discriminator": "0", "public_flags": 0}} for p in self.people.values()]
        rels.append({"id": str(self.blocked["id"]), "type": "BLOCKED", "nickname": None,
                     "user": {"id": str(self.blocked["id"]), "username": self.blocked["username"], "global_name": None, "discriminator": "0"}})
        rels.append({"id": str(self.pending["id"]), "type": "PENDING_INCOMING", "nickname": None,
                     "user": {"id": str(self.pending["id"]), "username": self.pending["username"],
                              "global_name": self.pending["global_name"], "discriminator": "0"}})
        user = {
            "id": str(self.me_id), "username": ME["username"], "global_name": ME["global_name"], "discriminator": "0",
            "email": "demo.user@example.com", "verified": True, "phone": "+15555550142", "has_mobile": True,
            "needs_email_verification": False, "premium_until": "2027-01-15T00:00:00+00:00", "flags": [
                "HYPESQUAD_ONLINE_HOUSE_2", "USED_DESKTOP_CLIENT", "USED_MOBILE_CLIENT"],
            "ip": "192.0.2.44", "avatar_hash": r.hexs(32), "date_of_birth": "2000-01-01",
            "relationships": rels,
            "notes": {str(self.people["theo.bramble"]["id"]): "owes me a rematch"},
            "connections": [{"type": "steam", "id": "76500000000000000", "name": "demo_gamer", "visibility": 1,
                             "friend_sync": False, "show_activity": True, "verified": True, "revoked": False}],
            "user_sessions": [
                {"id_hash": r.hexs(40), "is_soft_deleted": False, "user_data": {
                    "creation_time": "2025-09-01T18:00:00Z", "approx_last_used_time": "2026-11-29T21:00:00Z",
                    "is_mfa": True, "client_info": {"ip": "203.0.113.25", "os": "Windows", "platform": "Discord Client"}}},
                {"id_hash": r.hexs(40), "is_soft_deleted": False, "user_data": {
                    "creation_time": "2026-02-11T08:30:00Z", "approx_last_used_time": "2026-11-30T07:45:00Z",
                    "is_mfa": True, "client_info": {"ip": "198.51.100.77", "os": "Android", "platform": "Discord Android"}}}],
            "user_activity_application_statistics": [
                {"application_id": self.game_ids[g], "first_played_at": "2024-03-04T20:00:00+00:00",
                 "last_played_at": "2026-11-28T23:00:00+00:00", "total_duration": int(w * 900_000),
                 "total_discord_sku_duration": 0} for g, w in GAMES],
            "settings": {"settings": {"status": {"status": "online"}, "localization": {"locale": "en-US", "timezoneOffset": -300},
                                      "appearance": {"theme": "DARK"}}},
            "user_profile_metadata": {"legacy_username": "DemoUser#4321"},
            "guild_settings": [{"guild_id": str(g["id"]), "muted": g["name"] == "Study Hall", "message_notifications": 1}
                               for g in self.guilds],
        }
        put("Account/user.json", user)
        self.files["Account/avatar.png"] = png(128, (240, 124, 79), (255, 255, 255))
        put("Account/user_data_exports/discord_billing/payments.json", {
            "section": "Payments", "generated_at": "2026-12-01T00:00:00Z", "record_count": 2,
            "metadata": {"name": "Payments", "schema_name": "discord_billing", "schema_description": "Billing schema",
                         "description": "table for payments", "columns": [
                             {"name": "Payment ID", "description": ""}, {"name": "Created at", "description": ""},
                             {"name": "Currency", "description": ""}, {"name": "Amount", "description": "minor units"},
                             {"name": "Status", "description": "1 Pending, 2 Succeeded"},
                             {"name": "Description", "description": ""}]},
            "records": [{"id": str(r.snowflake(1_736_000_000_000)), "created_at": "2025-01-15T10:00:00Z", "currency": "usd",
                         "amount": 999, "status": 2, "description": "Nitro Monthly"},
                        {"id": str(r.snowflake(1_768_000_000_000)), "created_at": "2026-01-15T10:00:00Z", "currency": "usd",
                         "amount": 999, "status": 2, "description": "Nitro Monthly"}]})
        put("Account/user_data_exports/discord_harvests/data_subject_access_requests.json", {
            "section": "Data requests", "generated_at": "2026-12-01T00:00:00Z", "record_count": 1,
            "metadata": {"name": "Data requests", "schema_name": "discord_harvests", "columns": [
                {"name": "ID", "description": ""}, {"name": "Created at", "description": ""}]},
            "records": [{"id": str(r.snowflake(1_764_500_000_000)), "created_at": "2026-11-30T12:00:00Z"}]})
        # servers
        put("Servers/index.json", {str(g["id"]): g["name"] for g in self.guilds})
        for g in self.guilds:
            gj = {"id": str(g["id"]), "name": g["name"]}
            if g["owned"]:
                gj.update(owner_id=str(self.me_id), description="A cosy server for readers.", verification_level=1,
                          features=["COMMUNITY"], preferred_locale="en-US",
                          roles={str(g["id"]): {"id": str(g["id"]), "name": "@everyone", "permissions": "104324673", "position": 0}})
                put(f"Servers/{g['id']}/channels.json", [{"id": str(c["id"]), "type": 0, "name": c["name"], "position": i}
                                                        for i, c in enumerate(g["channels"])])
                put(f"Servers/{g['id']}/emoji.json", [{"id": str(100000000000000000 + 2 * 7919), "name": "bookworm",
                                                       "animated": False, "available": True}])
                self.files[f"Servers/{g['id']}/emoji/{100000000000000000 + 2 * 7919}.png"] = png(32, (240, 178, 50))
            put(f"Servers/{g['id']}/guild.json", gj)
            self.files[f"Servers/{g['id']}/icon.png"] = png(64, [(46, 160, 120), (210, 105, 30), (120, 90, 200), (60, 130, 200)][self.guilds.index(g) % 4])
        # messages
        index = {}
        for ch in self.channels:
            cid = str(ch["id"])
            index[cid] = ch["label"]
            if ch.get("bare"):
                cj = {"id": cid, "type": ch["type"]}
            elif ch["kind"] == "guild":
                cj = {"id": cid, "type": ch["type"], "name": ch["name"], "guild": {"id": str(ch["guild"]["id"]), "name": ch["guild"]["name"]}}
            else:
                cj = {"id": cid, "type": ch["type"], "recipients": ch["recipients"]}
                if ch.get("name"):
                    cj["name"] = ch["name"]
            put(f"Messages/c{cid}/channel.json", cj)
            rows = sorted(self.messages.get(ch["id"], []), key=lambda m: -m[1])  # newest first, like Discord
            put(f"Messages/c{cid}/messages.json", [{"ID": mid, "Timestamp": plain(ms), "Contents": text, "Attachments": att}
                                                   for mid, ms, text, att in rows])
        put("Messages/index.json", index)
        # ads
        put("Ads/traits.json", {"user_id": str(self.me_id), "day_pt": "2026-11-29", "age_group": "18-24",
                                "reg_country_code": "CA", "primary_platform_l30": "desktop", "settings_locale": "en-US",
                                "has_active_subscription": True, "subscription_premium_type": 2,
                                "game_ids_l30": [self.game_ids[GAMES[0][0]]], "genre_names_l90": ["Strategy", "Puzzle"],
                                "theme_names_l90": ["FANTASY", "SCIENCE_FICTION"], "is_ivt": False})
        put("Ads/quests_user_status.json", [{"user_id": str(self.me_id), "quest_id": str(r.snowflake(1_750_000_000_000)),
                                             "enrolled_at": "2026-05-02T18:00:00Z", "completed_at": "2026-05-03T20:00:00Z",
                                             "claimed_at": None}])
        # activity logs
        for folder, evs in self.events.items():
            evs.sort(key=lambda e: e["timestamp"])
            lines = "\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in evs) + "\n"
            self.files[f"Activity/{folder}/events-2026-00000-of-00001.json"] = lines.encode("utf-8")
        self.files["README.txt"] = (
            "Unpacked demo package\r\n\r\nThis is NOT a real Discord data package. Unpacked made it up so you can try the "
            "program before your own package arrives. Every person, server, message, device and place in it is "
            "invented.\r\n\r\nLike a package from someone who turned off “Use data to personalize my Discord "
            "experience”, it has no Activity/modelling folder.\r\n").encode("cp1252")

    def build(self) -> dict[str, bytes]:
        self.build_structure()
        self.simulate()
        self.write_files()
        return self.files


def write_demo(dest: Path, seed: int = 7) -> dict:
    files = Demo(seed).build()
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, date_time=(2026, 12, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[path])
    tmp.replace(dest)
    n_msgs = sum(1 for p in files if p.endswith("messages.json"))
    return {"path": str(dest), "files": len(files), "bytes": dest.stat().st_size, "channels": n_msgs}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    dest = Path(argv[0]) if argv else Path.cwd() / DEMO_NAME
    info = write_demo(dest)
    print(f"  Wrote {info['path']} ({info['files']} files, {info['bytes'] / 1024:.0f} KB). Everything in it is made up.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
