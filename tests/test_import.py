"""The importer, run on the made-up demo package."""
import json
import sqlite3
import unittest
import zipfile
from pathlib import Path

from tests import TMP
from tests.helpers import demo_db, demo_zip, query, run_ingest

from app.common import DB_SCHEMA, db_schema, ro_uri


class DemoImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo_db()

    def test_meta(self):
        meta = dict(query("SELECT key, value FROM meta"))
        self.assertEqual(db_schema(meta), DB_SCHEMA)
        self.assertGreater(int(meta["messages"]), 5000)
        self.assertGreater(int(meta["events"]), 20000)
        self.assertEqual(meta["tz_mode"], "sender")  # time zones come from the activity logs

    def test_sources(self):
        present = {name: bool(p) for name, p in query("SELECT name, present FROM sources")}
        self.assertEqual(present, {"analytics": True, "modelling": False, "reporting": True, "tns": True})

    def test_everything_parsed(self):
        report = json.loads(dict(query("SELECT key, value FROM meta"))["report"])
        self.assertEqual(report["problems"], [], report["problems"])

    def test_channels_and_names(self):
        kinds = dict(query("SELECT kind, COUNT(*) FROM channels GROUP BY kind"))
        self.assertEqual(kinds.get("dm"), 6)
        self.assertEqual(kinds.get("group_dm"), 2)
        self.assertGreaterEqual(kinds.get("guild", 0), 12)
        names = {r[0] for r in query("SELECT display FROM users")}
        self.assertIn("Mira", names)
        former = query("SELECT key FROM guilds WHERE key LIKE 'former:%'")
        self.assertEqual(len(former), 1)

    def test_deduplication(self):
        # Trust & Safety repeats reporting events with the same event_id: "all folders" totals count them once
        dup = query("SELECT COUNT(*) FROM events WHERE dup & 2")[0][0]
        self.assertGreater(dup, 1000)

    def test_demo_is_deterministic(self):
        from app.demo import Demo
        a, b = Demo(3).build(), Demo(3).build()
        self.assertEqual(a.keys(), b.keys())
        self.assertEqual(a["Messages/index.json"], b["Messages/index.json"])

    def test_demo_uses_documentation_addresses_only(self):
        with zipfile.ZipFile(demo_zip()) as z:
            text = b"".join(z.read(n) for n in z.namelist() if n.endswith(".json")).decode("utf-8")
        import re
        ips = set(re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text))
        allowed = ("192.0.2.", "198.51.100.", "203.0.113.")
        self.assertTrue(ips and all(ip.startswith(allowed) for ip in ips), sorted(ips)[:5])
        emails = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", text))
        self.assertTrue(all(e.endswith("@example.com") for e in emails), emails)


class SpellingAndLayout(unittest.TestCase):
    def test_us_spelling_of_modelling_folder(self):
        """A package with Activity/modeling/ counts as having the personalisation logs."""
        pkg = Path(TMP) / "modeling.zip"
        with zipfile.ZipFile(pkg, "w") as z:
            z.writestr("Account/user.json", json.dumps({"id": "123456789012345678", "username": "x"}))
            z.writestr("Messages/index.json", "{}")
            z.writestr("Activity/modeling/events-2026-00000-of-00001.json",
                       json.dumps({"event_type": "app_opened", "event_id": "a", "timestamp": "\"2026-01-02T03:04:05Z\""}) + "\n")
        out = Path(TMP) / "modeling-data"
        r = run_ingest(pkg, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        con = sqlite3.connect(ro_uri(out / "discord.db"), uri=True)
        present = dict(con.execute("SELECT name, present FROM sources").fetchall())
        con.close()
        self.assertEqual(present.get("modelling"), 1)
        self.assertNotIn("modeling", present)

    def test_path_with_hash_and_spaces(self):
        """The database opens from a folder whose name has '#' and spaces (a plain file: URI would break)."""
        out = Path(TMP) / "odd # folder name" / "data"
        r = run_ingest(demo_zip(), out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        con = sqlite3.connect(ro_uri(out / "discord.db"), uri=True)
        n = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        con.close()
        self.assertGreater(n, 5000)


if __name__ == "__main__":
    unittest.main()
