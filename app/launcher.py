"""Launcher window: find a Discord data package, import it, and open the viewer.

Run with:  pythonw -m app.launcher      (start.bat does this)

Standard library only (tkinter). The data package is only ever read. The import and the
web server run as child processes, so a cancelled import never leaves a half-built database:
the import writes data/discord.db.building and swaps it in only when it is complete.
"""
from __future__ import annotations

import os
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .common import BUILD_PATH, CONFIG_PATH, DATA_DIR, DB_PATH, ROOT, load_config
from .pkgreader import find_packages, looks_like_package

NAMES_PATH = DATA_DIR / "names.json"
LOCK_PATH = DATA_DIR / "launcher.lock"
ERROR_LOG = DATA_DIR / "launcher-error.log"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: no console flashes up

# Discord-like dark colours
BG, PANEL, FIELD, BORDER = "#313338", "#2b2d31", "#1e1f22", "#3f4147"
TEXT, MUTED, HEAD = "#dbdee1", "#949ba4", "#f2f3f5"
ACCENT, ACCENT_HOVER, LINK = "#5865f2", "#4752c4", "#00a8fc"
OK, WARN, ERR = "#23a55a", "#f0b232", "#f23f43"
FONT = "Segoe UI"

HELP = [
    ("h", "How to get your Discord data"),
    ("p", "1.  Open Discord and go to User Settings (the gear next to your name at the bottom left)."),
    ("p", "2.  Open Data & Privacy and scroll down to Request all of my data "
          "(some versions call it Request Data). Discord's wording changes now and then."),
    ("p", "3.  If you can choose what to include, pick at least Messages. Add Activity and Account too "
          "if you want the activity and account pages; Activity makes the download much bigger."),
    ("p", "4.  Discord e-mails you a download link when the package is ready. This usually takes a few days "
          "but can take up to 30. The link expires after a while, so download it soon."),
    ("p", "5.  Save the file (usually package.zip) on your Desktop or in Downloads. You don't need to unzip it."),
    ("p", "6.  Come back to this window. The package shows up in the list by itself; if you saved it "
          "somewhere else, use Browse for ZIP."),
    ("h", "Using the viewer"),
    ("p", "•  Click Import. A big package takes a few minutes the first time, and a progress bar shows "
          "how far it is. You only do this once per package."),
    ("p", "•  Click Open viewer. It opens in your web browser, but it is not a website: it runs on this "
          "computer only, and nothing is sent anywhere."),
    ("p", "•  Keep this window open while you use the viewer. Closing it stops the viewer."),
    ("p", "•  Got a newer package later? Pick it in the list and click Import this package."),
    ("p", "•  In the viewer, most charts and numbers can be clicked to see the messages behind them. "
          "Press F to hide the sidebars."),
    ("h", "Your privacy"),
    ("p", "•  The ZIP is only read. It is never changed, moved or uploaded."),
    ("p", "•  The imported copy is saved in the data folder next to this program. "
          "Delete imported data removes it again."),
    ("p", "•  E-mail, phone, IP addresses and similar details are blurred on screen. Click one to show it."),
    ("p", "•  Want to give this program to a friend? Use Make a copy to share. "
          "The copy contains only the program, never your data."),
]


def fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit in ("B", "KB") else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def nice_folder(p: Path) -> str:
    home = Path.home()
    try:
        rel = p.relative_to(home)
    except ValueError:
        return str(p)
    return "~" if str(rel) == "." else str(rel)


def search_dirs() -> list[Path]:
    """Where people usually save the package, including OneDrive-redirected desktops."""
    home = Path.home()
    dirs = [home / "Desktop", home / "Downloads", home / "Documents", ROOT.parent]
    dirs += sorted(home.glob("OneDrive*/Desktop")) + sorted(home.glob("OneDrive*/Documents"))
    out, seen = [], set()
    for d in dirs:
        try:
            key = d.resolve()
        except OSError:
            continue
        if key not in seen and d.is_dir():
            seen.add(key)
            out.append(d)
    return out


def describe(path: Path) -> dict:
    st = path.stat()
    return {"path": path.resolve(), "name": path.name + ("" if path.is_file() else "  (folder)"),
            "folder": nice_folder(path.resolve().parent), "is_zip": path.is_file(),
            "size": st.st_size if path.is_file() else None, "mtime": st.st_mtime}


def scan_packages() -> list[dict]:
    """Packages on the Desktop, in Downloads etc., plus the one imported last; newest first."""
    found: dict[Path, dict] = {}
    dirs = search_dirs()
    for p in find_packages(dirs):
        found[p.resolve()] = describe(p)
    for d in dirs:  # unzipped packages, one level deep
        try:
            subs = [s for s in d.iterdir() if s.is_dir()]
        except OSError:
            continue
        for s in subs:
            if ((s / "Messages" / "index.json").exists() or (s / "Account" / "user.json").exists()) \
                    and s.resolve() not in found:
                found[s.resolve()] = describe(s)
    last = load_config().get("package_path")
    if last and Path(last).exists() and Path(last).resolve() not in found:
        found[Path(last).resolve()] = describe(Path(last))
    return sorted(found.values(), key=lambda d: d["mtime"], reverse=True)


def db_status() -> dict | None:
    """What is imported right now (read-only, connection closed straight away)."""
    if not DB_PATH.exists():
        return None
    try:
        con = sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)
        try:
            meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
        finally:
            con.close()
        import json
        return {"package": json.loads(meta.get("package", "{}")), "name": meta.get("package_name", ""),
                "messages": int(meta.get("messages") or 0), "events": int(meta.get("events") or 0),
                "at": int(meta.get("ingested_at") or 0), "version": meta.get("app_version")}
    except Exception:
        return {"broken": True}


def child_python() -> str:
    """python.exe next to pythonw.exe, so the child processes have a stdout to read."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return str(exe)


class Launcher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.packages: list[dict] = []
        self.selected: Path | None = None
        self.status: dict | None = None
        self.ingest_proc: subprocess.Popen | None = None
        self.cancelled = False
        self.server_proc: subprocess.Popen | None = None
        self.server_url: str | None = None
        self.log_lines: list[str] = []
        self.open_after_import = True
        self._style()
        self._build()
        self.refresh_status()
        self.rescan()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(80, self.poll)

    # ---- look ---------------------------------------------------------------------------------
    def _style(self):
        r = self.root
        r.title("Discord Data Viewer")
        r.configure(bg=BG)
        try:  # a small chat-bubble icon instead of Tk's feather
            icon = tk.PhotoImage(width=32, height=32)
            icon.put(ACCENT, to=(0, 0, 32, 32))
            icon.put("#ffffff", to=(6, 8, 26, 21))
            icon.put("#ffffff", to=(9, 21, 14, 26))
            icon.put(ACCENT, to=(10, 12, 22, 14))
            icon.put(ACCENT, to=(10, 16, 18, 18))
            r.iconphoto(True, icon)
            self._icon = icon
        except tk.TclError:
            pass
        s = ttk.Style(r)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), bordercolor=BORDER,
                    darkcolor=PANEL, lightcolor=PANEL, troughcolor=FIELD, focuscolor=ACCENT,
                    selectbackground=ACCENT, selectforeground="#ffffff", fieldbackground=FIELD)
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("Title.TLabel", font=(FONT, 17, "bold"), foreground=HEAD)
        s.configure("Muted.TLabel", foreground=MUTED)
        for name, fg, font in (("Card", TEXT, (FONT, 10)), ("CardMuted", MUTED, (FONT, 9)),
                               ("CardHead", HEAD, (FONT, 12, "bold")), ("Step", "#ffffff", (FONT, 10, "bold")),
                               ("CardOk", OK, (FONT, 10)), ("CardWarn", WARN, (FONT, 10)), ("CardErr", ERR, (FONT, 10))):
            s.configure(f"{name}.TLabel", background=PANEL, foreground=fg, font=font)
        s.configure("Step.TLabel", background=ACCENT, padding=(7, 1))
        s.configure("TButton", background="#4e5058", foreground="#ffffff", borderwidth=0, padding=(14, 7),
                    focusthickness=0, font=(FONT, 10))
        s.map("TButton", background=[("disabled", "#3a3c42"), ("active", "#6d6f78")],
              foreground=[("disabled", "#80848e")])
        s.configure("Accent.TButton", background=ACCENT, font=(FONT, 10, "bold"))
        s.map("Accent.TButton", background=[("disabled", "#3a3c42"), ("active", ACCENT_HOVER)],
              foreground=[("disabled", "#80848e")])
        for name, bg in (("Link", BG), ("CardLink", PANEL)):
            s.configure(f"{name}.TButton", background=bg, foreground=LINK, padding=(0, 0), font=(FONT, 10, "underline"))
            s.map(f"{name}.TButton", background=[("active", bg), ("disabled", bg)],
                  foreground=[("active", "#4cc4ff"), ("disabled", MUTED)])
        s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, rowheight=26,
                    borderwidth=0, font=(FONT, 10))
        s.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])
        s.configure("Treeview.Heading", background=PANEL, foreground=MUTED, relief="flat", font=(FONT, 9, "bold"))
        s.map("Treeview.Heading", background=[("active", PANEL)])
        s.configure("Horizontal.TProgressbar", troughcolor=FIELD, background=ACCENT, bordercolor=FIELD,
                    lightcolor=ACCENT, darkcolor=ACCENT, thickness=10)
        s.configure("Vertical.TScrollbar", background=PANEL, troughcolor=FIELD, arrowcolor=MUTED, bordercolor=FIELD)

    def _card(self, parent, step: str, title: str) -> ttk.Frame:
        outer = ttk.Frame(parent, style="Card.TFrame", padding=(14, 10, 14, 12))
        outer.pack(fill="x", pady=(0, 10))
        head = ttk.Frame(outer, style="Card.TFrame")
        head.pack(fill="x", pady=(0, 6))
        ttk.Label(head, text=step, style="Step.TLabel").pack(side="left")
        ttk.Label(head, text="  " + title, style="CardHead.TLabel").pack(side="left")
        return outer

    def _build(self):
        main = ttk.Frame(self.root, padding=(18, 12, 18, 10))
        main.pack(fill="both", expand=True)

        top = ttk.Frame(main)
        top.pack(fill="x", pady=(0, 2))
        ttk.Label(top, text="Discord Data Viewer", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="How do I get my data?", style="Link.TButton", command=self.show_help,
                   cursor="hand2").pack(side="right", pady=(8, 0))
        ttk.Label(main, text="Explore the data package Discord sends you. Everything stays on this computer.",
                  style="Muted.TLabel", wraplength=720).pack(fill="x", pady=(0, 10))

        # 1 -- pick the package
        c1 = self._card(main, "1", "Pick your data package")
        box = ttk.Frame(c1, style="Card.TFrame")
        box.pack(fill="x")
        self.tree = ttk.Treeview(box, columns=("name", "folder", "size", "date"), show="headings", height=3,
                                 selectmode="browse")
        for col, label, w, anchor in (("name", "File", 200, "w"), ("folder", "Where", 260, "w"),
                                      ("size", "Size", 90, "e"), ("date", "Date", 110, "w")):
            self.tree.heading(col, text=label, anchor=anchor)
            self.tree.column(col, width=w, anchor=anchor, stretch=(col == "folder"))
        self.tree.pack(side="left", fill="x", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.empty = tk.Label(box, bg=FIELD, fg=MUTED, font=(FONT, 10), justify="center",
                              text="Looking for packages on your Desktop and in Downloads…")
        self.empty.place(relx=0.5, rely=0.58, anchor="center")
        row = ttk.Frame(c1, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.btn_zip = ttk.Button(row, text="Browse for ZIP…", command=self.browse_zip)
        self.btn_zip.pack(side="left")
        self.btn_dir = ttk.Button(row, text="Unzipped folder…", command=self.browse_dir)
        self.btn_dir.pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Search again", style="CardLink.TButton", command=self.rescan,
                   cursor="hand2").pack(side="left", padx=(14, 0))
        self.pick_note = ttk.Label(c1, text="", style="CardMuted.TLabel", wraplength=720)
        self.pick_note.pack(fill="x", pady=(8, 0))

        # 2 -- import
        c2 = self._card(main, "2", "Import it")
        self.status_lbl = ttk.Label(c2, text="", style="Card.TLabel")
        self.status_lbl.pack(fill="x")
        self.status_note = ttk.Label(c2, text="", style="CardMuted.TLabel")
        self.status_note.pack(fill="x", pady=(2, 0))
        self.bar = ttk.Progressbar(c2, maximum=1000)
        self.prog_lbl = ttk.Label(c2, text="", style="CardMuted.TLabel")
        row = ttk.Frame(c2, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.row2 = row
        self.btn_import = ttk.Button(row, text="Import", style="Accent.TButton", command=self.start_import)
        self.btn_import.pack(side="left")
        self.btn_cancel = ttk.Button(row, text="Cancel", command=self.cancel_import)
        ttk.Label(row, text="Your ZIP is only read, never changed.", style="CardMuted.TLabel").pack(side="left", padx=(14, 0))

        # 3 -- explore
        c3 = self._card(main, "3", "Explore")
        row = ttk.Frame(c3, style="Card.TFrame")
        row.pack(fill="x")
        self.btn_open = ttk.Button(row, text="Open viewer", style="Accent.TButton", command=self.open_viewer)
        self.btn_open.pack(side="left")
        self.btn_stop = ttk.Button(row, text="Stop", command=self.stop_server)
        self.server_lbl = ttk.Label(c3, text="Opens in your web browser, but runs only on this computer. "
                                             "Keep this window open while you use it.", style="CardMuted.TLabel",
                                    wraplength=720)
        self.server_lbl.pack(fill="x", pady=(8, 0))

        # footer
        foot = ttk.Frame(main)
        foot.pack(fill="x", side="bottom")
        self.btn_log = ttk.Button(foot, text="Show details", style="Link.TButton", command=self.toggle_log, cursor="hand2")
        self.btn_log.pack(side="left")
        ttk.Button(foot, text="Make a copy to share…", style="Link.TButton", command=self.make_share,
                   cursor="hand2").pack(side="left", padx=(16, 0))
        self.btn_delete = ttk.Button(foot, text="Delete imported data…", style="Link.TButton",
                                     command=self.delete_data, cursor="hand2")
        self.btn_delete.pack(side="left", padx=(16, 0))
        ttk.Label(foot, text=f"v{__version__} · offline", style="Muted.TLabel").pack(side="right")

        self.log_frame = ttk.Frame(main)
        self.log = tk.Text(self.log_frame, height=7, width=1, bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat",
                           font=("Consolas", 9), wrap="word", padx=8, pady=6, state="disabled")
        sb = ttk.Scrollbar(self.log_frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        self.update_buttons()

    # ---- helpers ------------------------------------------------------------------------------
    def add_log(self, line: str):
        line = line.rstrip()
        if not line.strip():
            return
        self.log_lines = (self.log_lines + [line])[-400:]
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def toggle_log(self, show: bool | None = None):
        visible = self.log_frame.winfo_ismapped()
        show = (not visible) if show is None else show
        if show and not visible:
            self.log_frame.pack(fill="both", expand=True, pady=(0, 8), before=self.btn_log.master)
        elif not show and visible:
            self.log_frame.pack_forget()
        self.btn_log.configure(text="Hide details" if show else "Show details")

    def poll(self):
        try:
            while True:
                kind, *args = self.q.get_nowait()
                getattr(self, "on_" + kind)(*args)
        except queue.Empty:
            pass
        self.root.after(80, self.poll)

    def is_current(self) -> bool:
        """Is the selected package the one that is imported, unchanged, by this version?"""
        st, sel = self.status, self.selected
        if not st or st.get("broken") or not sel:
            return False
        pk = st.get("package") or {}
        if str(sel) != pk.get("path"):
            return False
        try:
            stat = sel.stat()
        except OSError:
            return False
        if pk.get("is_zip", True) and (stat.st_size != pk.get("size") or int(stat.st_mtime) != pk.get("mtime")):
            return False
        return True

    # ---- package list -------------------------------------------------------------------------
    def rescan(self):
        self.empty.configure(text="Looking for packages on your Desktop and in Downloads…")
        self.empty.place(relx=0.5, rely=0.58, anchor="center")

        def work():
            try:
                self.q.put(("scan", scan_packages()))
            except Exception as e:
                self.q.put(("scan", []))
                self.q.put(("log", f"Search failed: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def on_scan(self, found: list[dict]):
        keep = [p for p in self.packages if p.get("picked") and all(p["path"] != f["path"] for f in found)]
        self.packages = keep + found
        self.fill_tree()
        if self.selected is None or all(p["path"] != self.selected for p in self.packages):
            imported = (self.status or {}).get("package", {}).get("path")
            pick = next((p for p in self.packages if str(p["path"]) == imported), None) \
                or (self.packages[0] if self.packages else None)
            if pick:
                self.select(pick["path"])
        else:
            self.select(self.selected)
        if not self.packages:
            self.empty.configure(text="No Discord data package found on your Desktop or in Downloads.\n"
                                      "Use Browse for ZIP, or click “How do I get my data?” at the top.")
            self.empty.place(relx=0.5, rely=0.58, anchor="center")
        else:
            self.empty.place_forget()
        self.update_buttons()

    def fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for p in self.packages:
            self.tree.insert("", "end", iid=str(p["path"]), values=(
                p["name"], p["folder"], fmt_bytes(p["size"]) if p["size"] is not None else "",
                datetime.fromtimestamp(p["mtime"]).strftime("%d %b %Y")))

    def select(self, path: Path):
        self.selected = path
        if self.tree.exists(str(path)):
            self.tree.selection_set(str(path))
            self.tree.see(str(path))
        self.update_buttons()

    def on_select(self, _e=None):
        sel = self.tree.selection()
        if sel:
            self.selected = Path(sel[0])
        self.update_buttons()

    def add_picked(self, path: Path):
        if not looks_like_package(path):
            if not messagebox.askyesno("Not a Discord package?",
                                       f"{path.name} does not look like a Discord data package "
                                       "(no Messages or Account folder found).\n\nUse it anyway?", parent=self.root):
                return
        d = describe(path)
        d["picked"] = True
        self.packages = [d] + [p for p in self.packages if p["path"] != d["path"]]
        self.empty.place_forget()
        self.fill_tree()
        self.select(d["path"])

    def browse_zip(self):
        f = filedialog.askopenfilename(parent=self.root, title="Choose your Discord data package",
                                       initialdir=str(Path.home() / "Downloads"),
                                       filetypes=[("ZIP files", "*.zip"), ("All files", "*.*")])
        if f:
            self.add_picked(Path(f))

    def browse_dir(self):
        d = filedialog.askdirectory(parent=self.root, title="Choose the unzipped package folder "
                                                            "(the one with Messages and Account inside)",
                                    initialdir=str(Path.home() / "Downloads"), mustexist=True)
        if d:
            self.add_picked(Path(d))

    # ---- status / buttons ---------------------------------------------------------------------
    def refresh_status(self):
        self.status = db_status()
        self.update_buttons()

    def update_buttons(self):
        importing = self.ingest_proc is not None
        st = self.status
        imported = bool(st) and not st.get("broken")
        current = self.is_current()

        if not st:
            self.status_lbl.configure(text="Nothing imported yet.", style="Card.TLabel")
        elif st.get("broken"):
            self.status_lbl.configure(text="The imported data could not be read. Import again.", style="CardErr.TLabel")
        else:
            when = datetime.fromtimestamp(st["at"] / 1000).strftime("%d %b %Y, %H:%M") if st["at"] else "?"
            self.status_lbl.configure(text=f"Imported: {st['name']} · {st['messages']:,} messages · {when}",
                                      style="Card.TLabel")
        note, style = "", "CardMuted.TLabel"
        if importing:
            note = "Importing… The viewer opens by itself when it is done."
        elif imported and st.get("version") != __version__:
            note, style = "This program was updated since then. Import again to get the new features.", "CardWarn.TLabel"
        elif imported and self.selected and not current:
            note, style = "The package you picked is not the one imported. Click Import this package to switch.", "CardWarn.TLabel"
        elif current:
            note, style = "✓ Up to date. Go ahead and open the viewer.", "CardOk.TLabel"
        elif not imported and self.selected:
            note = "The first import of a big package takes a few minutes."
        self.status_note.configure(text=note, style=style)

        if self.selected:
            kind = "ZIP" if self.selected.is_file() else "folder"
            self.pick_note.configure(text=f"Selected {kind}: {self.selected}")
        else:
            self.pick_note.configure(text="")

        label = "Import again" if current else ("Import this package" if imported else "Import")
        self.btn_import.configure(text=label, style="TButton" if current else "Accent.TButton",
                                  state="normal" if self.selected and not importing else "disabled")
        if importing:
            self.btn_cancel.pack(side="left", padx=(8, 0), after=self.btn_import)
        else:
            self.btn_cancel.pack_forget()
        for b in (self.btn_zip, self.btn_dir):
            b.configure(state="disabled" if importing else "normal")

        running = self.server_proc is not None
        self.btn_open.configure(text="Open in browser" if self.server_url else ("Starting…" if running else "Open viewer"),
                                state="normal" if imported and not importing and not (running and not self.server_url) else "disabled",
                                style="Accent.TButton" if (current or not self.selected or running) else "TButton")
        if running:
            self.btn_stop.pack(side="left", padx=(8, 0))
        else:
            self.btn_stop.pack_forget()
        self.btn_delete.configure(state="disabled" if importing else "normal")

    # ---- import -------------------------------------------------------------------------------
    def start_import(self):
        if not self.selected or self.ingest_proc:
            return
        if not self.selected.exists():
            messagebox.showerror("Package missing", f"{self.selected} is not there any more.", parent=self.root)
            self.rescan()
            return
        if self.server_proc:  # Windows cannot replace a database file that is open
            self.stop_server()
        self.cancelled = False
        self.add_log(f"Importing {self.selected}")
        env = dict(os.environ, DDV_GUI="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        try:
            self.ingest_proc = subprocess.Popen(
                [child_python(), "-X", "utf8", "-u", "-m", "app.ingest", str(self.selected), "--force"],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                env=env, creationflags=NO_WINDOW)
        except OSError as e:
            messagebox.showerror("Could not start the import", str(e), parent=self.root)
            return
        self.bar["value"] = 0
        self.bar.pack(fill="x", pady=(10, 0), before=self.row2)
        self.prog_lbl.configure(text="Starting…")
        self.prog_lbl.pack(fill="x", pady=(4, 0), before=self.row2)
        threading.Thread(target=self._read_ingest, args=(self.ingest_proc,), daemon=True).start()
        self.update_buttons()

    def _read_ingest(self, proc: subprocess.Popen):
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("@progress\t"):
                self.q.put(("progress", *line.split("\t")[1:5]))
            else:
                for part in line.split("\r"):
                    self.q.put(("log", part))
        self.q.put(("ingest_done", proc.wait()))

    def on_log(self, line: str):
        self.add_log(line)

    def on_progress(self, frac: str, label: str = "", extra: str = "", eta: str = ""):
        try:
            f = float(frac)
        except ValueError:
            return
        self.bar["value"] = int(f * 1000)
        bits = [b for b in (label.strip(), extra.strip()) if b]
        txt = " · ".join(bits) + f"  —  {f * 100:.0f}%"
        if eta.strip():
            txt += f"  ·  about {eta.replace('ETA ', '').strip()} left"
        self.prog_lbl.configure(text=txt)

    def cancel_import(self):
        if self.ingest_proc and messagebox.askyesno("Cancel the import?", "Stop the import? Data you imported "
                                                     "before stays as it was.", parent=self.root):
            self.cancelled = True
            self.ingest_proc.terminate()

    def on_ingest_done(self, rc: int):
        self.ingest_proc = None
        self.bar.pack_forget()
        self.prog_lbl.pack_forget()
        if self.cancelled or rc != 0:
            for p in (BUILD_PATH, Path(str(BUILD_PATH) + "-journal")):
                try:
                    p.unlink()
                except OSError:
                    pass
        self.refresh_status()
        if self.cancelled:
            self.add_log("Import cancelled.")
        elif rc == 0:
            self.add_log("Import finished.")
            if self.open_after_import:
                self.open_viewer()
        else:
            self.toggle_log(True)
            tail = "\n".join(l for l in self.log_lines[-12:] if l.strip())
            messagebox.showerror("The import did not finish",
                                 "Something went wrong while importing. Data you imported before is unchanged.\n\n"
                                 + tail[-1500:], parent=self.root)
        self.update_buttons()

    # ---- viewer -------------------------------------------------------------------------------
    def open_viewer(self):
        if self.server_url:
            webbrowser.open(self.server_url)
            return
        if self.server_proc or not DB_PATH.exists():
            return
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        try:
            self.server_proc = subprocess.Popen([child_python(), "-X", "utf8", "-u", "-m", "app.server", "--no-browser"], cwd=ROOT,
                                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                                stdin=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW)
        except OSError as e:
            messagebox.showerror("Could not start the viewer", str(e), parent=self.root)
            return
        self.server_lbl.configure(text="Starting the viewer…", style="CardMuted.TLabel")
        threading.Thread(target=self._read_server, args=(self.server_proc,), daemon=True).start()
        self.update_buttons()

    def _read_server(self, proc: subprocess.Popen):
        seen = False
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            m = None if seen else re.search(r"running at (http://127\.0\.0\.1:\d{1,5}/)", line)
            if m:  # only the viewer's own start line, once
                seen = True
                self.q.put(("server_url", m.group(1)))
            elif line.strip() and "Ctrl+C" not in line:  # console hint; here the window stops it
                self.q.put(("log", line))
        self.q.put(("server_done", proc, proc.wait()))

    def on_server_url(self, url: str):
        self.server_url = url
        self.add_log(f"Viewer running at {url}")
        webbrowser.open(url)
        self.server_lbl.configure(text=f"Running at {url} (only this computer can open it). "
                                       "Keep this window open while you use it.", style="CardOk.TLabel")
        self.update_buttons()

    def on_server_done(self, proc, rc: int):
        if proc is not self.server_proc:  # stopped on purpose (stop_server clears server_proc first)
            return
        self.server_proc, self.server_url = None, None
        self.toggle_log(True)
        self.server_lbl.configure(text="The viewer stopped unexpectedly. See the details below.", style="CardErr.TLabel")
        self.update_buttons()

    def stop_server(self):
        proc = self.server_proc
        if not proc:
            return
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        self.server_proc, self.server_url = None, None
        self.server_lbl.configure(text="Viewer stopped.", style="CardMuted.TLabel")
        self.update_buttons()

    # ---- extras -------------------------------------------------------------------------------
    def show_help(self):
        top = tk.Toplevel(self.root, bg=BG)
        top.title("How to get your Discord data")
        top.configure(padx=0, pady=0)
        top.geometry(f"660x{min(760, top.winfo_screenheight() - 120)}")
        top.transient(self.root)
        txt = tk.Text(top, bg=BG, fg=TEXT, relief="flat", wrap="word", padx=22, pady=14, font=(FONT, 10),
                      spacing1=2, spacing3=6, cursor="arrow", highlightthickness=0)
        txt.tag_configure("h", font=(FONT, 13, "bold"), foreground=HEAD, spacing1=12, spacing3=6)
        txt.tag_configure("p", lmargin1=4, lmargin2=26)
        for tag, line in HELP:
            txt.insert("end", line + "\n", tag)
        txt.configure(state="disabled")
        ttk.Button(top, text="Close", style="Accent.TButton", command=top.destroy).pack(side="bottom", pady=10)
        sb = ttk.Scrollbar(top, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        top.bind("<MouseWheel>", lambda e: txt.yview_scroll(-1 * (e.delta // 120), "units"))
        top.bind("<Escape>", lambda _e: top.destroy())

    def make_share(self):
        from .share import build_share, default_name
        dest = filedialog.asksaveasfilename(parent=self.root, title="Save a copy of the program to share",
                                            initialdir=str(Path.home() / "Desktop"), initialfile=default_name(),
                                            defaultextension=".zip", filetypes=[("ZIP files", "*.zip")])
        if not dest:
            return
        try:
            info = build_share(Path(dest))
        except Exception as e:
            messagebox.showerror("Could not make the copy", str(e), parent=self.root)
            return
        messagebox.showinfo("Copy saved",
                            f"Saved {Path(dest).name} ({fmt_bytes(info['bytes'])}, {info['files']} files).\n\n"
                            "It contains only the program: none of your messages, your imported data or your "
                            "package. Your friend unzips it and double-clicks start.bat.", parent=self.root)

    def delete_data(self):
        if not messagebox.askyesno("Delete imported data?",
                                   "This removes the imported copy of your data and the names you gave people "
                                   "from this computer (the data folder).\n\nYour package ZIP is not touched, "
                                   "so you can import it again at any time.\n\nDelete now?",
                                   icon="warning", parent=self.root):
            return
        self.stop_server()
        failed = []
        for p in (DB_PATH, Path(str(DB_PATH) + "-wal"), Path(str(DB_PATH) + "-shm"), BUILD_PATH,
                  Path(str(BUILD_PATH) + "-journal"), NAMES_PATH, CONFIG_PATH):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                failed.append(p.name)
        self.refresh_status()
        if failed:
            messagebox.showerror("Some files are in use", "Could not delete: " + ", ".join(failed) +
                                 "\nClose other windows of this program and try again.", parent=self.root)
        else:
            self.add_log("Imported data deleted.")

    def on_close(self):
        if self.ingest_proc:
            if not messagebox.askyesno("Import still running", "Stop the import and close?", parent=self.root):
                return
            self.cancelled = True
            self.ingest_proc.terminate()
            try:
                self.ingest_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            for p in (BUILD_PATH, Path(str(BUILD_PATH) + "-journal")):
                try:
                    p.unlink()
                except OSError:
                    pass
        self.stop_server()
        self.root.destroy()


def single_instance():
    """Hold a lock on data/launcher.lock for as long as this window is open."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_PATH, "a+b")
    if os.name == "nt":
        import msvcrt
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            fh.close()
            return None
    return fh


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on high-DPI screens
        except Exception:
            pass
    root = tk.Tk()
    lock = single_instance()
    if lock is None:
        root.withdraw()
        messagebox.showinfo("Discord Data Viewer", "The Discord Data Viewer is already open in another window.")
        root.destroy()
        return 0

    def report(exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            ERROR_LOG.write_text(text, encoding="utf-8")
        except OSError:
            pass
        messagebox.showerror("Something went wrong", f"{val}\n\nDetails were saved to data\\{ERROR_LOG.name}.")
    root.report_callback_exception = report
    Launcher(root)
    root.mainloop()
    lock.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ERROR_LOG.write_text(traceback.format_exc(), encoding="utf-8")
        raise
