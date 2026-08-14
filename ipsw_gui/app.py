import os
import json
import tkinter as tk
import customtkinter as ctk

from .backend import IPSW, IPSWError
from .tabs.download_tab import DownloadTab
from .tabs.extract_tab import ExtractTab
from .tabs.dyld_tab import DyldTab
from .tabs.macho_tab import MachoTab
from .tabs.idev_tab import IdevTab
from .tabs.models_tab import ModelsTab

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".ipsw-gui", "config.json")


def _patch_customtkinter():
    from customtkinter.windows.widgets.ctk_scrollbar import CTkScrollbar

    _orig_draw = CTkScrollbar._draw

    def safe_draw(self, *args, **kwargs):
        if getattr(self, "_ipsw_in_draw", False):
            return
        if getattr(self, "_current_height", 1) < 2 or getattr(self, "_current_width", 1) < 2:
            return
        self._ipsw_in_draw = True
        try:
            return _orig_draw(self, *args, **kwargs)
        finally:
            self._ipsw_in_draw = False

    CTkScrollbar._draw = safe_draw


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("ipsw GUI")
        self.geometry("1150x820")
        self.minsize(900, 650)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self._load_config()
        self.ipsw = IPSW(self.config.get("binary") or "ipsw")

        self._build_header()
        self._build_tabs()
        self._build_footer()

        self.after(300, self._check_binary)

    def _load_config(self):
        self.config = {}
        try:
            if os.path.isfile(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                    self.config = json.load(fh)
        except Exception:
            self.config = {}

    def _save_config(self):
        try:
            os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
                json.dump(self.config, fh, indent=2)
        except Exception:
            pass

    def _build_header(self):
        header = ctk.CTkFrame(self, height=54)
        header.pack(fill="x", padx=10, pady=(10, 0))
        header.pack_propagate(False)

        ctk.CTkLabel(header, text="ipsw GUI", font=("Segoe UI", 20, "bold")).pack(
            side="left", padx=12
        )
        ctk.CTkLabel(
            header, text="iOS/macOS Research Swiss Army Knife", font=("Segoe UI", 12)
        ).pack(side="left", padx=4)

        self.version_label = ctk.CTkLabel(header, text="ipsw: checking...", font=("Segoe UI", 12))
        self.version_label.pack(side="right", padx=8)

        ctk.CTkButton(header, text="Settings", width=90, command=self.open_settings).pack(
            side="right", padx=8
        )

    def _build_tabs(self):
        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_instances = {}
        for cls in (DownloadTab, ModelsTab, ExtractTab, DyldTab, MachoTab, IdevTab):
            frame = self.tabs.add(cls.title)
            tab = cls(frame, app=self)
            tab.pack(fill="both", expand=True)
            self.tab_instances[cls.title] = tab

    def _build_footer(self):
        footer = ctk.CTkFrame(self, height=36)
        footer.pack(fill="x", padx=10, pady=(0, 10))
        footer.pack_propagate(False)
        self.status_label = ctk.CTkLabel(footer, text="Ready", font=("Segoe UI", 12))
        self.status_label.pack(side="left", padx=12)
        ctk.CTkLabel(
            footer, text="Developed by Rasheed", font=("Segoe UI", 11),
            text_color=("#8a8a8a", "#a0a0a0"),
        ).pack(side="right", padx=12)

    def _check_binary(self):
        if not self.ipsw.is_available():
            self.version_label.configure(text="ipsw: NOT FOUND")
            self.status_label.configure(
                text="ipsw binary not found on PATH - use Settings to point to ipsw.exe"
            )
            return
        try:
            version = self.ipsw.version().strip() or "unknown"
            self.version_label.configure(text=version)
        except Exception:
            self.version_label.configure(text="ipsw: error")

    def open_settings(self):
        dialog = ctk.CTkToplevel(self)
        dialog.title("Settings")
        dialog.transient(self)
        dialog.resizable(False, False)
        dialog.grab_set()

        frame = ctk.CTkFrame(dialog, corner_radius=10)
        frame.pack(fill="both", expand=True, padx=16, pady=14)

        ctk.CTkLabel(
            frame, text="ipsw binary path (leave blank for PATH lookup)", anchor="w"
        ).pack(anchor="w", padx=4, pady=(0, 6))

        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=4)
        row.grid_columnconfigure(0, weight=1)

        entry = ctk.CTkEntry(row)
        entry.insert(0, self.config.get("binary") or "")
        entry.grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=6)

        def browse():
            from tkinter import filedialog

            path = filedialog.askopenfilename(
                title="Select ipsw binary",
                filetypes=[("Executable", "*.exe"), ("All files", "*.*")],
            )
            if path:
                entry.delete(0, "end")
                entry.insert(0, path)

        ctk.CTkButton(row, text="Browse", width=80, command=browse).grid(
            row=0, column=1, pady=6
        )

        def save():
            value = entry.get().strip()
            if value:
                self.config["binary"] = value
            else:
                self.config.pop("binary", None)
            self._save_config()
            self.ipsw = IPSW(value or "ipsw")
            self._check_binary()
            dialog.destroy()

        ctk.CTkButton(frame, text="Save", width=90, command=save).pack(
            anchor="e", padx=4, pady=(8, 0)
        )

        # Size the dialog to its content. CTkToplevel clamps its window to the
        # 200x200 default via min/max at scaling time, so we lift that clamp and
        # let Tk auto-size to the requested content, then lock the minimum to
        # the realized size. All sizing is in physical pixels, so it stays
        # correct under Windows display scaling.
        dialog.update_idletasks()
        tk.Toplevel.maxsize(dialog, 100000, 100000)
        tk.Toplevel.minsize(dialog, 0, 0)
        tk.Toplevel.geometry(dialog, "")
        dialog.update_idletasks()
        dialog.update()
        req_w = max(dialog.winfo_width(), 360)
        req_h = dialog.winfo_height()
        tk.Toplevel.minsize(dialog, req_w, req_h)
        tk.Toplevel.geometry(dialog, "%dx%d" % (req_w, req_h))

        def center():
            x = self.winfo_rootx() + (self.winfo_width() - req_w) // 2
            y = self.winfo_rooty() + (self.winfo_height() - req_h) // 2
            tk.Toplevel.geometry(dialog, "+%d+%d" % (max(x, 0), max(y, 0)))

        dialog.after(5, center)

        dialog.after(0, entry.focus_set)


def main():
    _patch_customtkinter()
    app = App()
    app.mainloop()