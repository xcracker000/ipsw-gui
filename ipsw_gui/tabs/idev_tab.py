import os
import customtkinter as ctk
from .base import BaseTab

_OP_START = {
    "list": "Detecting connected devices",
    "syslog": "Starting syslog stream",
    "apps": "Reading installed applications",
    "ps": "Reading process list",
    "afc": "Reading AFC file system",
    "diag": "Reading device diagnostics",
    "screen": "Capturing screenshot",
    "crash": "Reading crash logs",
    "pcap": "Starting packet capture",
}


class IdevTab(BaseTab):
    title = "Device (idev)"

    def __init__(self, master, app, **kwargs):
        super().__init__(master, app, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        form = ctk.CTkFrame(self)
        form.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="UDID").grid(row=0, column=0, padx=8, pady=6, sticky="w")
        self.udid = ctk.CTkEntry(form, placeholder_text="Leave empty for first connected device")
        self.udid.grid(row=0, column=1, padx=8, pady=6, sticky="ew")

        actions = ctk.CTkFrame(self)
        actions.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        for i, (label, key) in enumerate(
            [
                ("List devices", "list"),
                ("Syslog", "syslog"),
                ("Installed apps", "apps"),
                ("Process list", "ps"),
                ("File list (AFC /)", "afc"),
                ("Battery/diag", "diag"),
                ("Screenshot", "screen"),
                ("Crash logs", "crash"),
                ("Network pcap", "pcap"),
            ]
        ):
            btn = ctk.CTkButton(actions, text=label, width=120, command=lambda k=key: self.action(k))
            btn.grid(row=i // 5, column=i % 5, padx=6, pady=6, sticky="w")

        self.stop_btn = ctk.CTkButton(self, text="Stop long-running command", command=self.stop)
        self.stop_btn.grid(row=3, column=0, padx=10, pady=(0, 10), sticky="w")

        self.build_terminal()

    def _udid_args(self):
        udid = self.udid.get()
        return ["--udid", udid] if udid else []

    def action(self, key):
        op = "idev:%s" % key
        udid = self._udid_args()
        start = _OP_START.get(key, "Running %s" % key)

        if key == "list":
            self.run_command(["idev", "list"], operation=op, start_text=start)
        elif key == "syslog":
            self.run_command(["idev", "syslog"] + udid, operation=op, start_text=start)
        elif key == "apps":
            self.run_command(["idev", "apps", "ls"] + udid, operation=op, start_text=start)
        elif key == "ps":
            self.run_command(["idev", "ps"] + udid, operation=op, start_text=start)
        elif key == "afc":
            self.run_command(["idev", "afc", "ls", "/"] + udid, operation=op, start_text=start)
        elif key == "diag":
            self.run_command(["idev", "diag", "battery"] + udid, operation=op, start_text=start)
        elif key == "screen":
            out = os.path.abspath("screenshot.png")
            self.run_command(
                ["idev", "screen", "dump", "-o", out] + udid,
                operation=op, start_text=start, output_path=out,
            )
        elif key == "crash":
            self.run_command(["idev", "crash", "list"] + udid, operation=op, start_text=start)
        elif key == "pcap":
            out = os.path.abspath("capture.pcapng")
            self.run_command(
                ["idev", "pcap", "-o", out] + udid,
                operation=op, start_text=start, output_path=out,
            )