"""Click through every page in a headless Chrome/Edge on the made-up demo data.

    py tests/ui_check.py [--shots DIR] [--keep]

Checks each page for JavaScript errors, error boxes, endless spinners and any request that
leaves this computer. With --shots it saves a screenshot of each page (demo data only).
Needs Chrome, Edge or Chromium; everything else is the standard library. Not part of the
unit tests because it needs a browser.
"""
from __future__ import annotations

import base64
import getpass
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="unpacked-ui-"))
os.environ["DDV_DATA_DIR"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
]


# ---- a minimal DevTools-protocol client over a raw WebSocket ------------------------------------
class CDP:
    def __init__(self, ws_url: str):
        host, rest = ws_url[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.sock = socket.create_connection((h, int(p)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{rest} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.pending = buf.split(b"\r\n\r\n", 1)[1]
        self.id = 0
        self.events: list[dict] = []
        self.results: dict[int, dict] = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def _recv(self, n: int) -> bytes:
        while len(self.pending) < n:
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise ConnectionError("closed")
            self.pending += chunk
        out, self.pending = self.pending[:n], self.pending[n:]
        return out

    def _reader(self):
        msg = b""
        try:
            while True:
                b0, b1 = self._recv(2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._recv(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._recv(8))[0]
                msg += self._recv(n)
                if not b0 & 0x80:
                    continue
                if b0 & 0x0F in (1, 0):
                    d = json.loads(msg)
                    with self.lock:
                        if "id" in d:
                            self.results[d["id"]] = d
                        else:
                            self.events.append(d)
                msg = b""
        except Exception:
            pass

    def send(self, method: str, params: dict | None = None, timeout=60):
        self.id += 1
        i = self.id
        data = json.dumps({"id": i, "method": method, "params": params or {}}).encode()
        mask = os.urandom(4)
        head = bytes([0x81])
        n = len(data)
        head += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.sock.sendall(head + mask + bytes(b ^ mask[k % 4] for k, b in enumerate(data)))
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if i in self.results:
                    return self.results.pop(i).get("result", {})
            time.sleep(0.01)
        raise TimeoutError(method)

    def eval(self, expr: str):
        r = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        return r.get("result", {}).get("value")


def launch_browser(profile: Path) -> tuple[subprocess.Popen, CDP]:
    exe = next((b for b in BROWSERS if Path(b).exists()), None) or shutil.which("chrome") or shutil.which("chromium")
    if not exe:
        sys.exit("No Chrome, Edge or Chromium found.")
    port = 9400 + os.getpid() % 500
    proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
                             "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                             "--window-size=1600,1000", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2).read())
            page = next(t for t in tabs if t.get("type") == "page")
            return proc, CDP(page["webSocketDebuggerUrl"])
        except Exception:
            time.sleep(0.2)
    proc.kill()
    sys.exit("The browser did not start.")


def main():
    shots = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
    from http.server import ThreadingHTTPServer
    from app import server, setup
    from app.demo import write_demo
    from app import ingest
    import contextlib, io
    # the demo as the setup page makes it, and a package search that only sees this temporary folder
    # (so screenshots can never show files from your own Desktop or Downloads)
    pkg = setup.DEMO_DIR / setup.DEMO_NAME
    write_demo(pkg)
    with contextlib.redirect_stdout(io.StringIO()):
        ingest.build(pkg)
    (TMP / "home").mkdir(exist_ok=True)
    setup.search_dirs = lambda: [TMP / "home"]
    real_status = setup.status

    def status():  # show a generic program folder, not this PC's
        st = real_status()
        st["program_folder"] = r"C:\Users\you\Downloads\Unpacked"
        st["data_folder"] = st["program_folder"] + r"\data"
        return st
    setup.status = status
    setup.data_changed()
    port = server.free_port(8865)
    server.Handler.allowed_hosts = {f"127.0.0.1:{port}"}
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def j(path):
        return json.loads(urllib.request.urlopen(base + path).read())
    ov, tree, acc = j("/api/overview"), j("/api/messages/tree"), j("/api/account")
    ch = ov["top_channels"][0]["id"]
    srv = next(s for s in tree["servers"] if s["n_msgs"])
    routes = ["#/overview", "#/overview/report", "#/messages", "#/messages/browse?kind=dm", f"#/messages/browse?channel={ch}",
              "#/messages/search", "#/messages/search?q=starforge", "#/messages/search?q=(((", "#/messages/stats",
              f"#/messages/stats?guild={srv['key']}", "#/messages/attachments", "#/messages/compare",
              "#/recap", "#/recap?year=2025", "#/activity", "#/activity/types", "#/activity/events", "#/activity/voice",
              "#/activity/sessions", "#/activity/games", "#/activity/links", "#/activity/privacy", "#/servers",
              "#/ads", "#/ads/quests", "#/account", "#/account/relationships", "#/account/playtime", "#/account/billing",
              "#/account/settings", "#/account/files", "#/setup"]
    proc, cdp = launch_browser(TMP / "profile")
    for d in ("Runtime.enable", "Log.enable", "Page.enable", "Network.enable"):
        cdp.send(d)
    cdp.send("Emulation.setDeviceMetricsOverride", {"width": 1600, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
    problems = 0
    try:
        for r in routes:
            cdp.events.clear()
            cdp.send("Page.navigate", {"url": "about:blank"})
            time.sleep(0.2)
            cdp.send("Page.navigate", {"url": f"{base}/{r}"})
            t0, done = time.time(), False
            while time.time() - t0 < 45:
                time.sleep(0.25)
                st = cdp.eval("JSON.stringify({r: (document.body && document.body.dataset.rendered) || '', h: location.hash})")
                if st:
                    st = json.loads(st)
                    if st["r"] and st["r"] == st["h"]:
                        done = True
                        break
            time.sleep(1.2)
            info = json.loads(cdp.eval("""JSON.stringify({errors: document.body.dataset.errors || '',
                boxes: [...document.querySelectorAll('.error-box')].map(e => e.textContent.slice(0, 160)),
                spinners: document.querySelectorAll('#content .spinner').length,
                msgs: document.querySelectorAll('#content .msg').length,
                cards: document.querySelectorAll('#content .card').length})"""))
            text = cdp.eval("document.body.innerText") or ""
            private = [w for w in {getpass.getuser(), str(Path.home())} if w and len(w) > 2 and w.lower() in text.lower()]
            with cdp.lock:
                evs = list(cdp.events)
            exc = [e["params"]["exceptionDetails"].get("text", "") for e in evs if e.get("method") == "Runtime.exceptionThrown"]
            logs = [e["params"]["entry"]["text"][:160] for e in evs if e.get("method") == "Log.entryAdded"
                    and e["params"]["entry"]["level"] == "error"]
            offsite = [e["params"]["request"]["url"][:100] for e in evs if e.get("method") == "Network.requestWillBeSent"
                       and not e["params"]["request"]["url"].startswith(("http://127.0.0.1", "data:", "blob:", "about:"))]
            bad = (not done) or info["errors"] or exc or logs or offsite or private or (info["boxes"] and "(((" not in r) \
                or (info["spinners"] and not info["cards"] and not info["msgs"])
            problems += bool(bad)
            print(("FAIL " if bad else "OK   ") + r.ljust(48) + f" cards={info['cards']}"
                  + (f"  {info} {exc} {logs} {offsite}" + (" SHOWS THIS PC'S USER NAME OR HOME FOLDER" if private else "") if bad else ""), flush=True)
            if shots:
                shots.mkdir(parents=True, exist_ok=True)
                png = cdp.send("Page.captureScreenshot", {"format": "png"})["data"]
                name = r.strip("#/").replace("/", "-").replace("?", "_").replace("=", "-").replace("&", "_")[:60] or "home"
                (shots / f"{name}.png").write_bytes(base64.b64decode(png))
    finally:
        proc.kill()
        httpd.shutdown()
        httpd.server_close()
        if "--keep" not in sys.argv:
            time.sleep(1)
            shutil.rmtree(TMP, ignore_errors=True)
    print(f"problems: {problems} of {len(routes)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
