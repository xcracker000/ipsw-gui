import os
import time

import customtkinter as ctk

from .base import BaseTab
from ..widgets import TerminalBox
from ..device_picker import DeviceField, categorize, CATEGORIES
from ..ipsw_log import IpswProcessOutputParser, K_INFO, K_RUN, K_OK, K_WARN, K_ERROR, K_RAW, K_DIM


def fmt_bytes(n):
    try:
        n = float(n or 0)
    except (TypeError, ValueError):
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0 or unit == "TB":
            if unit == "B":
                return "%d B" % int(n)
            return "%.2f %s" % (n, unit)
        n /= 1024.0


def fmt_duration(sec):
    try:
        sec = int(sec or 0)
    except (TypeError, ValueError):
        sec = 0
    h, m = divmod(sec, 3600)
    m, s = divmod(m, 60)
    if h:
        return "%d:%02d:%02d" % (h, m, s)
    return "%02d:%02d" % (m, s)


def fmt_words(sec):
    try:
        sec = int(round(sec or 0))
    except (TypeError, ValueError):
        sec = 0
    if sec < 60:
        return "%d second%s" % (sec, "" if sec == 1 else "s")
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    parts = []
    if h:
        parts.append("%d hour%s" % (h, "" if h == 1 else "s"))
    if m:
        parts.append("%d minute%s" % (m, "" if m == 1 else "s"))
    if s:
        parts.append("%d second%s" % (s, "" if s == 1 else "s"))
    return " ".join(parts)


class DownloadProgress(ctk.CTkFrame):
    def __init__(self, master, title, on_pause, on_resume, on_cancel, **kwargs):
        super().__init__(master, **kwargs)
        self.state = "downloading"
        self.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(self, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 2))
        title_row.grid_columnconfigure(0, weight=1)
        self.title_lbl = ctk.CTkLabel(
            title_row, text=title, font=("Segoe UI", 13, "bold"), anchor="w"
        )
        self.title_lbl.grid(row=0, column=0, sticky="ew")
        self.percent_lbl = ctk.CTkLabel(
            title_row, text="0.00%", font=("Segoe UI", 13, "bold"), width=80, anchor="e"
        )
        self.percent_lbl.grid(row=0, column=1, sticky="e")

        self.bar = ctk.CTkProgressBar(self, height=18)
        self.bar.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 4))
        self.bar.set(0)

        self.stats_lbl = ctk.CTkLabel(
            self,
            text="Downloaded: 0 B    Speed: --    Elapsed: 00:00    Remaining: --",
            font=("Consolas", 11),
            anchor="w",
        )
        self.stats_lbl.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 4))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 8))
        self.pause_btn = ctk.CTkButton(
            btns, text="Pause", width=80, fg_color="#b8860b", hover_color="#8f6a09",
            command=on_pause,
        )
        self.resume_btn = ctk.CTkButton(btns, text="Resume", width=80, command=on_resume)
        self.cancel_btn = ctk.CTkButton(
            btns, text="Cancel", width=80, fg_color="#b03030", hover_color="#8c2525",
            command=on_cancel,
        )
        self.state_lbl = ctk.CTkLabel(btns, text="Downloading...", font=("Segoe UI", 11), anchor="e")
        self.state_lbl.pack(side="right", fill="x", expand=True, padx=(6, 0))
        self.set_state("downloading")

    def set_stats(self, done, total, speed, elapsed, eta, percent):
        if percent is not None:
            pct = min(1.0, max(0.0, percent))
            self.percent_lbl.configure(text="%5.2f%%" % (pct * 100.0))
            self.bar.set(pct)
        else:
            self.percent_lbl.configure(text="--")
            self.bar.set(0)
        if total:
            dl = "%s / %s" % (fmt_bytes(done), fmt_bytes(total))
        else:
            dl = "%s (size unknown)" % fmt_bytes(done)
        sp = "--" if speed is None else "%s/s" % fmt_bytes(speed)
        el = fmt_duration(elapsed)
        rm = "--" if eta is None else fmt_duration(eta)
        self.stats_lbl.configure(
            text="Downloaded: %s    Speed: %s    Elapsed: %s    Remaining: %s"
            % (dl, sp, el, rm)
        )

    def set_state(self, st):
        self.state = st
        order = {
            "pause": self.pause_btn,
            "resume": self.resume_btn,
            "cancel": self.cancel_btn,
        }
        show = []
        if st in ("downloading", "resuming"):
            show = ["pause", "cancel"]
            self.state_lbl.configure(
                text="Downloading..." if st == "downloading" else "Resuming..."
            )
        elif st == "paused":
            show = ["resume", "cancel"]
            self.state_lbl.configure(text="Paused")
        elif st == "done":
            self.state_lbl.configure(text="Completed")
        elif st == "cancelled":
            self.state_lbl.configure(text="Cancelled")
        else:
            self.state_lbl.configure(text="Error")
        for name, btn in order.items():
            btn.pack_forget()
        for name in show:
            order[name].pack(side="left", padx=(0, 6))


class ProgressPanel(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.rows = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(6, 0))
        ctk.CTkLabel(header, text="Downloads", font=("Segoe UI", 13, "bold")).pack(side="left")
        self.count_lbl = ctk.CTkLabel(header, text="", font=("Segoe UI", 12))
        self.count_lbl.pack(side="right")

        self.content = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.content.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        self.content.grid_columnconfigure(0, weight=1)

    def add_row(self, title, on_pause, on_resume, on_cancel):
        row = DownloadProgress(self.content, title, on_pause, on_resume, on_cancel)
        row.grid(row=len(self.rows), column=0, sticky="ew", padx=6, pady=4)
        self.rows.append(row)
        return row

    def remove_row(self, row):
        if row in self.rows:
            self.rows.remove(row)
            row.grid_forget()
            row.destroy()
            for i, r in enumerate(self.rows):
                r.grid(row=i, column=0, sticky="ew", padx=6, pady=4)


class DeviceCard(ctk.CTkFrame):
    def __init__(self, master, app, tab, index, **kwargs):
        super().__init__(master, **kwargs)
        self.app = app
        self.tab = tab
        self.index = index
        self.grid_columnconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(6, 0))
        ctk.CTkLabel(header, text="Device %d" % (index + 1), font=("Segoe UI", 14, "bold")).pack(side="left")
        ctk.CTkButton(
            header, text="Remove", width=70, fg_color="#b03030", hover_color="#8c2525",
            command=self.remove,
        ).pack(side="right")

        self.category = ctk.CTkComboBox(self, values=list(CATEGORIES), state="readonly")
        self.category.grid(row=1, column=0, padx=(8, 4), pady=4, sticky="ew")
        self.category.bind("<<ComboboxSelected>>", lambda _e: self.on_category())
        self.category.set("iPhone")

        self.device = DeviceField(
            self,
            app=self.app,
            tab=self.tab,
            initial_category=lambda: self.category.get(),
            on_select=self.on_device_picked,
        )
        self.device.grid(row=1, column=1, padx=(4, 8), pady=4, sticky="ew")

        self.version = ctk.CTkEntry(self, placeholder_text="Version (e.g. 18.2)")
        self.version.grid(row=2, column=0, padx=(8, 4), pady=4, sticky="ew")

        self.build = ctk.CTkEntry(self, placeholder_text="Build (e.g. 22C150)")
        self.build.grid(row=2, column=1, padx=(4, 8), pady=4, sticky="ew")

        self.output = ctk.CTkFrame(self, fg_color="transparent")
        self.output.grid(row=3, column=0, columnspan=2, padx=(8, 8), pady=4, sticky="ew")
        self.output.grid_columnconfigure(0, weight=1)
        self.out_entry = ctk.CTkEntry(self.output, placeholder_text="Output folder")
        self.out_entry.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(self.output, text="Browse", width=70, command=self._browse).grid(row=0, column=1)

        options = ctk.CTkFrame(self, fg_color="transparent")
        options.grid(row=4, column=0, columnspan=2, sticky="ew", padx=8, pady=4)
        self.opt_latest = ctk.CTkCheckBox(options, text="Latest")
        self.opt_latest.grid(row=0, column=0, padx=6, pady=4)
        self.opt_macos = ctk.CTkCheckBox(options, text="macOS IPSW")
        self.opt_macos.grid(row=0, column=1, padx=6, pady=4)
        self.opt_kernel = ctk.CTkCheckBox(options, text="Remote kernel")
        self.opt_kernel.grid(row=0, column=2, padx=6, pady=4)
        self.opt_dyld = ctk.CTkCheckBox(options, text="Remote dyld")
        self.opt_dyld.grid(row=0, column=3, padx=6, pady=4)

        self.download_btn = ctk.CTkButton(self, text="Download", width=120, command=self.download)
        self.download_btn.grid(row=5, column=0, columnspan=2, padx=8, pady=(4, 0), sticky="w")

        self._proc = None
        self._row = None
        self._action = None
        self._args = []
        self._scan_dir = os.getcwd()
        self._partials = set()
        self._created_path = None
        self._already_exists = False
        self._lines = []
        self._parser = None
        self._start_time = 0.0
        self._last_pct = -1.0
        self._last_progress_log = 0.0
        self._last_done = 0
        self._last_total = None

    def _browse(self):
        from tkinter import filedialog

        path = filedialog.askdirectory(title="Select output folder")
        if path:
            self.out_entry.delete(0, "end")
            self.out_entry.insert(0, path)
            ok, title, message = self.tab._check_output_folder(path)
            if not ok:
                self.tab._flash_entry(self.out_entry)
                self.tab._show_warning(title, message)

    def on_category(self):
        cat = self.category.get()
        ids = self.tab._by_category.get(cat, [])
        self.device.configure(values=ids)
        if ids:
            self.device.set(ids[0])
        else:
            self.device.set("")
        self.tab.log("%s: %d devices" % (cat, len(ids)), K_INFO)

    def on_device_picked(self, identifier):
        cat = categorize(identifier)
        self.category.set(cat)
        self.show_device_info()

    def show_device_info(self):
        device = self.device.get().strip()
        if device in self.tab._device_info:
            self.tab.log("%s -> %s" % (device, self.tab._device_info[device]), K_INFO)

    def remove(self):
        self.tab.remove_card(self)

    def set_devices(self, ids):
        cat = self.category.get()
        matches = [d for d in ids if categorize(d) == cat]
        self.device.configure(values=matches)
        if matches:
            self.device.set(matches[0])

    def download(self, from_queue=False):
        if not self.tab.validate_output_folder(
            self.out_entry.get().strip(), entry=self.out_entry, card=self
        ):
            if from_queue:
                self.tab._next_in_queue()
            return
        device = self.device.get().strip()
        version = self.version.get().strip()
        build = self.build.get().strip()

        if version and build:
            self.tab.log(
                "ipsw: --version and --build are mutually exclusive - using --build %s" % build,
                K_WARN,
            )
            version = ""

        if not (device or version or build or self.opt_latest.get()):
            self.tab.log("Supply a device/version/build or check --latest", K_WARN)
            if from_queue:
                self.tab._next_in_queue()
            return

        args = ["download", "ipsw", "--confirm", "--resume-all"]
        if device:
            args += ["--device", device]
        if version:
            args += ["--version", version]
        elif build:
            args += ["--build", build]
        if self.opt_latest.get():
            args += ["--latest"]
        if self.opt_macos.get():
            args += ["--macos"]
        if self.opt_kernel.get():
            args += ["--kernel"]
        if self.opt_dyld.get():
            args += ["--dyld"]

        output = self.out_entry.get().strip()
        if output:
            args += ["--output", output]

        self._args = args
        self._scan_dir = output or os.getcwd()
        self._action = "download"
        self._proc = None
        self._partials = set()
        self._created_path = None
        self._already_exists = False
        self._lines = []
        self._start_time = time.time()
        self._last_pct = -1.0
        self._last_progress_log = 0.0
        self._last_done = 0
        self._last_total = None

        if device:
            title = "Downloading IPSW for %s" % device
        else:
            title = "Downloading IPSW"
        if version or build or self.opt_latest.get():
            parts = []
            if version:
                parts.append(version)
            if build:
                parts.append(build)
            if self.opt_latest.get():
                parts.append("latest")
            title += " (%s)" % " - ".join(parts)

        self.download_btn.configure(state="disabled")
        self._parser = IpswProcessOutputParser("download")
        row = self.tab.progress_panel.add_row(
            title, on_pause=self.pause, on_resume=self.resume, on_cancel=self.cancel
        )
        self._row = row
        self.tab.log("Getting IPSW for %s..." % (device or "selected device"), K_RUN)
        self.tab._refresh_progress_visibility()
        self.tab._update_status()
        if from_queue:
            self.tab._queue_active = True

        self._start_worker()

    def _start_worker(self):
        row = self._row
        if row is None:
            return
        args = list(self._args)
        scan_dir = self._scan_dir
        cwd = self.out_entry.get().strip() or None

        def on_start(proc):
            self._proc = proc
            row.set_state("downloading")

        def on_tick(stats):
            if stats.get("phase") == "start":
                return
            if stats.get("path"):
                self._partials.add(stats["path"])
            done = stats.get("done") or 0
            total = stats.get("total")
            speed = stats.get("speed")
            elapsed = stats.get("elapsed") or 0
            eta = stats.get("eta")
            self._last_done = done
            self._last_total = total
            pct = (done / total) if total else None
            if pct is not None:
                pct = min(1.0, pct)
            row.set_stats(done, total, speed, elapsed, eta, pct)
            now = time.time()
            big = pct is not None and (self._last_pct < 0 or abs(pct - self._last_pct) >= 0.05)
            if now - self._last_progress_log >= 2.0 or big:
                self._last_progress_log = now
                if pct is not None:
                    self._last_pct = pct
                    self.tab.log(
                        "%s%% | %s / %s | %s/s" % (
                            "%.2f" % (pct * 100.0),
                            fmt_bytes(done),
                            fmt_bytes(total),
                            fmt_bytes(speed),
                        ),
                        K_RAW,
                    )
                else:
                    self.tab.log("Downloaded %s @ %s/s" % (fmt_bytes(done), fmt_bytes(speed)), K_RAW)

        def on_line(line):
            self._lines.append(line)
            if self._parser is not None:
                self._parser.feed(line)
            low = line.lower()
            if "created:" in low:
                idx = line.find("Created:")
                if idx >= 0:
                    self._created_path = line[idx + len("Created:"):].strip()
            elif "already exists" in low:
                self._already_exists = True
            if "no versions found" in low or "no builds found" in low:
                self.tab.log(
                    "Hint: this device has no latest build. "
                    "Specify an older --version or --build (or it may be a "
                    "simulator variant / discontinued device).",
                    K_WARN,
                )

        def on_done(result):
            rc = result.get("rc", -1)
            if self._action == "cancel":
                self._cleanup_partials()
                self.tab.progress_panel.remove_row(row)
                self.tab.log("Download cancelled.", K_OK)
                self._reset_card()
                self.tab._on_card_done(rc)
            elif rc == 0:
                if self._already_exists:
                    row.set_state("done")
                    self.tab.log(
                        "IPSW already exists: %s" % (self._created_path or self._scan_dir),
                        K_WARN,
                    )
                else:
                    self._finish_success(row)
                self._reset_card()
                self.tab._on_card_done(0)
            elif self._action == "pause":
                row.set_state("paused")
                self.tab.log("Download paused - partial file kept. Click Resume to continue.", K_WARN)
                self.tab._update_status()
            else:
                row.set_state("error")
                primary = self._parser.primary_error() if self._parser else None
                if primary is not None:
                    self.tab.log(primary.text, primary.kind)
                else:
                    self.tab.log("Download failed (exit code %s)" % rc, K_ERROR)
                self._reset_card()
                self.tab._on_card_done(rc)

        self.app.ipsw.download_async(
            args,
            scan_dir=scan_dir,
            cwd=cwd,
            on_start=on_start,
            on_tick=on_tick,
            on_output=on_line,
            on_done=on_done,
            scheduler=self.tab._sched,
        )

    def _finish_success(self, row):
        total = self._last_total
        done = self._last_done or total
        elapsed = time.time() - self._start_time
        row.set_stats(done, total, None, elapsed, 0, 1.0)
        row.set_state("done")
        self.tab.log("Download completed successfully", K_OK)
        self.tab.log("\u2192 %s" % (self._created_path or self._scan_dir), K_DIM)
        self.tab.log("Total time: %s" % fmt_words(elapsed), K_DIM)

    def pause(self):
        if self._action != "download":
            return
        self._action = "pause"
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:
                pass
        self.tab.log("Pausing download...", K_RUN)

    def resume(self):
        if self._action != "pause":
            return
        self._action = "download"
        self._start_time = time.time()
        self._last_pct = -1.0
        self._last_progress_log = 0.0
        if self._row is not None:
            self._row.set_state("resuming")
        self.tab.log("Resuming download...", K_RUN)
        self._start_worker()

    def cancel(self):
        if self._action not in ("download", "pause"):
            return
        self._action = "cancel"
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:
                pass
            self.tab.log("Cancelling download...", K_RUN)
        else:
            self._cleanup_partials()
            self.tab.progress_panel.remove_row(self._row)
            self.tab.log("Download cancelled.", K_OK)
            self._reset_card()
            self.tab._on_card_done(-1)

    def _cleanup_partials(self):
        for path in list(self._partials):
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
        self._partials.clear()

    def _reset_card(self):
        self._proc = None
        self._action = None
        self.download_btn.configure(state="normal")
        self.tab._refresh_progress_visibility()
        self.tab._update_status()


class DownloadTab(BaseTab):
    title = "Download IPSW"

    def __init__(self, master, app, **kwargs):
        super().__init__(master, app, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=0)
        self.grid_rowconfigure(2, weight=0)
        self.grid_rowconfigure(3, weight=1)

        toolbar = ctk.CTkFrame(self)
        toolbar.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        toolbar.grid_columnconfigure(3, weight=1)

        ctk.CTkButton(toolbar, text="+ Add device", width=120, command=self.add_card).grid(
            row=0, column=0, padx=6, pady=6
        )
        self.refresh_btn = ctk.CTkButton(toolbar, text="Fetch device list", width=140, command=self.fetch_devices)
        self.refresh_btn.grid(row=0, column=1, padx=6, pady=6)
        self.download_all_btn = ctk.CTkButton(toolbar, text="Download all", width=120, command=self.download_all)
        self.download_all_btn.grid(row=0, column=2, padx=6, pady=6)

        self.filter_entry = ctk.CTkEntry(toolbar, placeholder_text="Filter device dropdowns (e.g. iPhone16)...")
        self.filter_entry.grid(row=0, column=3, padx=6, pady=6, sticky="ew")
        self.filter_entry.bind("<KeyRelease>", lambda _e: self.apply_filter())
        self.toolbar = toolbar

        self.cards_frame = ctk.CTkScrollableFrame(self)
        self.cards_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.cards_frame.grid_columnconfigure(0, weight=1)

        self.progress_panel = ProgressPanel(self)
        self.progress_panel.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.progress_panel.grid_remove()

        self._devices = []
        self._device_info = {}
        self._device_meta = {}
        self._by_category = {c: [] for c in CATEGORIES}
        self._cards = []
        self._download_queue = []
        self._queue_active = False
        self._cards_h = 0
        self._resize_job = None
        self.bind("<Configure>", self._on_tab_resize)
        self.add_card()

        self.build_log_panel()
        self.after(200, self._resize_cards)

    def build_log_panel(self):
        frame = ctk.CTkFrame(self)
        frame.grid(row=3, column=0, sticky="nsew", padx=10, pady=(0, 10))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=8, pady=(6, 0))
        ctk.CTkLabel(header, text="Log / Console", font=("Segoe UI", 13, "bold")).pack(side="left")
        ctk.CTkButton(header, text="Clear", width=70, command=self.clear_terminal).pack(side="right")

        self.log_panel = TerminalBox(frame, height=240)
        self.log_panel.grid(row=1, column=0, sticky="nsew", padx=8, pady=6)

    def add_card(self):
        card = DeviceCard(self.cards_frame, self.app, self, len(self._cards))
        card.grid(row=len(self._cards), column=0, sticky="ew", padx=6, pady=6)
        if self._devices:
            card.set_devices(self._devices)
        self._cards.append(card)
        self._resize_cards()
        return card

    def remove_card(self, card):
        card.grid_forget()
        card.destroy()
        self._cards.remove(card)
        if not self._cards:
            self.add_card()
        self._resize_cards()

    def fetch_devices(self):
        buffer = []
        self.log("Fetching device list...", K_RUN)

        def on_line(line):
            buffer.append(line)

        def on_done(rc):
            import json

            raw = "\n".join(buffer)
            start = raw.find("[")
            end = raw.rfind("]")
            if start == -1 or end == -1 or end <= start:
                self.log("Could not parse device-list JSON output", K_WARN)
                return
            try:
                data = json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                self.log("Could not parse device-list JSON output", K_WARN)
                return
            self._populate_devices(data)

        self.app.ipsw.run_async(
            ["device-list", "--json"],
            on_output=on_line,
            on_done=on_done,
            scheduler=self._sched,
        )

    def _populate_devices(self, data):
        ids = []
        info = {}
        meta = {}
        if isinstance(data, list):
            for item in data:
                identifier = (
                    item.get("product_type")
                    or item.get("identifier")
                    or item.get("Identifier")
                    or item.get("ProductType")
                )
                if not identifier:
                    continue
                identifier = str(identifier)
                if identifier.endswith("-A") or identifier.endswith("-B"):
                    continue
                ids.append(identifier)
                desc = item.get("product_description") or item.get("ProductDescription")
                if desc:
                    info[identifier] = str(desc)
                m = {}
                target = item.get("target") or item.get("Target")
                if target:
                    m["target"] = str(target)
                if item.get("platform"):
                    m["platform"] = str(item["platform"])
                if m:
                    meta[identifier] = m
        ids = sorted(set(ids))
        if not ids:
            self.log("No devices parsed from device-list output", K_WARN)
            return
        self._devices = ids
        self._device_info = info
        self._device_meta = meta
        self._by_category = {c: [] for c in CATEGORIES}
        for device in ids:
            self._by_category[categorize(device)].append(device)
        for card in self._cards:
            card.set_devices(ids)
        summary = ", ".join("%s(%d)" % (c, len(self._by_category[c])) for c in CATEGORIES if self._by_category[c])
        self.log("Device list loaded: %d devices" % len(ids), K_OK)
        self.log(summary, K_DIM)

    def apply_filter(self):
        term = self.filter_entry.get().strip().lower()
        if not self._devices:
            return
        ids = self._devices
        if term:
            ids = [d for d in ids if term in d.lower()]
        for card in self._cards:
            card.set_devices(ids)
        self.log("%d devices in dropdowns%s" % (len(ids), "" if term else " (full list)"), K_INFO)

    def download_all(self):
        cards = [c for c in self._cards if c.device.get().strip() or c.version.get().strip()]
        if not cards:
            self.log("No device sections configured", K_WARN)
            return
        for card in cards:
            if not self.validate_output_folder(
                card.out_entry.get().strip(), entry=card.out_entry, card=card
            ):
                return
        self._download_queue = list(cards)
        self._queue_active = False
        self._next_in_queue()

    def _next_in_queue(self):
        if not self._download_queue:
            if self._queue_active:
                self.log("All downloads finished", K_OK)
                self._queue_active = False
            return
        card = self._download_queue.pop(0)
        self._current_card = card
        card.download(from_queue=True)

    # -- output folder validation ------------------------------------------- #

    def _folder_is_writable(self, path):
        probe = os.path.join(path, ".ipsw_gui_write_probe")
        try:
            with open(probe, "wb") as fh:
                fh.write(b"")
            os.remove(probe)
            return True
        except OSError:
            try:
                if os.path.exists(probe):
                    os.remove(probe)
            except OSError:
                pass
            return False

    def _check_output_folder(self, path):
        path = (path or "").strip()
        if not path:
            return False, "Output folder required", "Please select an output folder before starting the download."
        if not os.path.isdir(path):
            return False, "Invalid output folder", "Please select a valid folder with write permission."
        if not self._folder_is_writable(path):
            return False, "Invalid output folder", "Please select a valid folder with write permission."
        return True, None, None

    def _flash_entry(self, entry):
        try:
            original = entry.cget("border_color")
        except Exception:
            original = None
        entry.focus_set()
        try:
            entry.configure(border_color="#d9534f")
        except Exception:
            return

        def reset():
            try:
                if entry.winfo_exists():
                    entry.configure(border_color=original or ("gray70", "gray30"))
            except Exception:
                pass

        entry.after(3000, reset)

    def _show_warning(self, title, message):
        dialog = ctk.CTkToplevel(self)
        dialog.title(title)
        dialog.configure(fg_color="#20202a")
        dialog.resizable(False, False)
        dialog.transient(self.winfo_toplevel())
        frame = ctk.CTkFrame(dialog, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=18, pady=18)
        ctk.CTkLabel(
            frame, text=title, font=("Segoe UI", 15, "bold"), anchor="w"
        ).pack(anchor="w", pady=(0, 6))
        ctk.CTkLabel(
            frame, text=message, font=("Segoe UI", 12), anchor="w",
            wraplength=420, justify="left", text_color=("#c8c8c8", "#dcdcdc"),
        ).pack(anchor="w", pady=(0, 16))
        ok = ctk.CTkButton(frame, text="OK", width=90, command=dialog.destroy)
        ok.pack(anchor="e")
        dialog.after(100, lambda: (ok.focus_set(), dialog.grab_set()))

    def validate_output_folder(self, path, entry=None, card=None):
        ok, title, message = self._check_output_folder(path)
        if ok:
            return True
        if title == "Output folder required":
            detail = "Output folder is not selected."
        else:
            detail = "Output folder is invalid."
        if card is not None:
            try:
                label = self._cards.index(card) + 1
            except ValueError:
                label = None
            if label is not None:
                detail = "Device %d: %s" % (label, detail)
        self.log("Download blocked: %s" % detail, K_WARN)
        if entry is not None:
            self._flash_entry(entry)
        self._show_warning(title, message)
        return False

    def _on_card_done(self, rc):
        if self._queue_active:
            self._next_in_queue()

    def _refresh_progress_visibility(self):
        if self.progress_panel.rows:
            self.progress_panel.grid()
        else:
            self.progress_panel.grid_remove()
        self._resize_cards()

    # -- responsive device-sections layout ---------------------------------- #

    def _on_tab_resize(self, _event):
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(40, self._resize_cards)

    def _cards_content_height(self):
        total = sum(card.winfo_reqheight() for card in self._cards)
        return total + 12 * len(self._cards)

    def _resize_cards(self):
        self._resize_job = None
        if not self._cards:
            return
        content = self._cards_content_height()
        try:
            avail = self.winfo_height()
        except Exception:
            avail = 600
        reserve = 20
        try:
            reserve += self.toolbar.winfo_reqheight()
        except Exception:
            reserve += 60
        if self.progress_panel.rows:
            try:
                reserve += self.progress_panel.winfo_reqheight() + 10
            except Exception:
                reserve += 200
        reserve += 120
        max_h = max(100, avail - reserve)
        h = int(min(content, max_h))
        h = min(h, max(100, avail))
        try:
            if abs(h - self._cards_h) > 1:
                self._cards_h = h
                self.cards_frame.configure(height=h)
        except Exception:
            pass

    def _update_status(self):
        rows = self.progress_panel.rows
        active = sum(1 for r in rows if r.state in ("downloading", "resuming", "paused"))
        self.progress_panel.count_lbl.configure(text="%d total, %d active" % (len(rows), active))
        if rows:
            self.app.status_label.configure(text="Downloads: %d (%d active)" % (len(rows), active))
        else:
            self.app.status_label.configure(text="Ready")