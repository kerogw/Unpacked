"""Copies for friends never contain data; helpers for paths, cloud folders and versions."""
import io
import os
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from app.common import ROOT, db_schema, parse_time_ms, ro_uri, synced_folder
from app.share import repo_files, share_files, write_share


class ShareCopy(unittest.TestCase):
    def test_allow_list(self):
        rel = {p.relative_to(ROOT).as_posix() for p in share_files()}
        for must in ("start.bat", "start.command", "start.sh", "START HERE.txt", "LICENSE", "app/server.py",
                     "app/ingest.py", "app/setup.py", "app/demo.py", "static/index.html", "static/js/app.js"):
            self.assertIn(must, rel)
        for p in rel:
            self.assertFalse(p.startswith(("data/", ".venv/", "tests/", ".git/", "dist/", "runtime/")), p)
            self.assertNotIn("__pycache__", p)
            self.assertFalse(p.endswith((".db", ".zip", ".json")) and not p.startswith("static/"), p)

    def test_repo_has_tests_but_share_copy_does_not(self):
        self.assertTrue(any(p.parts[-2] == "tests" for p in repo_files()))
        self.assertFalse(any("tests" in p.relative_to(ROOT).parts for p in share_files()))

    def test_zip(self):
        buf = io.BytesIO()
        write_share(buf, include_runtime=False)
        z = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
        names = z.namelist()
        self.assertTrue(all(n.startswith("Unpacked/") for n in names))
        mode = (z.getinfo("Unpacked/start.sh").external_attr >> 16) & 0o777
        self.assertEqual(mode, 0o755)  # stays executable on Mac/Linux
        self.assertIn(b"\r\n", z.read("Unpacked/start.bat"))  # batch files need CRLF
        self.assertNotIn(b"\r\n", z.read("Unpacked/start.sh"))  # shell scripts need LF


class Paths(unittest.TestCase):
    def test_ro_uri_escapes(self):
        uri = ro_uri(Path("C:/odd # name/discord.db") if os.name == "nt" else Path("/tmp/odd # name/discord.db"))
        self.assertIn("%23", uri)
        self.assertIn("%20", uri)
        self.assertTrue(uri.endswith("?mode=ro"))

    def test_synced_folder(self):
        with mock.patch.dict(os.environ, {"OneDrive": str(Path.home() / "OneDrive")}):
            self.assertEqual(synced_folder(Path.home() / "OneDrive" / "Desktop" / "Unpacked"), "OneDrive")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OneDrive", None)
            self.assertEqual(synced_folder(Path.home() / "Dropbox" / "Unpacked"), "Dropbox")
            self.assertIsNone(synced_folder(Path.home() / "Programs" / "Unpacked"))
            lib = Path.home() / "Library"  # macOS
            self.assertEqual(synced_folder(lib / "CloudStorage" / "Dropbox-Personal" / "Unpacked"), "Dropbox")
            self.assertEqual(synced_folder(lib / "CloudStorage" / "GoogleDrive-x" / "My Drive" / "Unpacked"), "Google Drive")
            self.assertEqual(synced_folder(lib / "Mobile Documents" / "com~apple~CloudDocs" / "Unpacked"), "iCloud Drive")

    def test_db_schema(self):
        self.assertEqual(db_schema({"db_schema": "1"}), 1)
        self.assertEqual(db_schema({"app_version": "1.1.0"}), 1)  # databases from 1.1 stay usable
        self.assertEqual(db_schema({"app_version": "1.0.3"}), 0)
        self.assertEqual(db_schema({}), 0)

    def test_time_formats(self):
        ms = 1609556645000  # 2021-01-02 03:04:05 UTC
        for v in ("2021-01-02T03:04:05Z", '"2021-01-02T03:04:05Z"', "2021-01-02 03:04:05",
                  "2021-01-02 03:04:05+00:00", "2021-01-02 03:04:05 UTC"):
            self.assertEqual(parse_time_ms(v), ms, v)
        self.assertEqual(parse_time_ms('"2021-01-02T03:04:05.123Z"'), ms + 123)
        self.assertIsNone(parse_time_ms("null"))


if __name__ == "__main__":
    unittest.main()
