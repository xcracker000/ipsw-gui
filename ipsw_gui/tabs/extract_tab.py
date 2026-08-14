import os
import platform
import time
import customtkinter as ctk
from .base import BaseTab
from ..widgets import FilePicker
from ..ipsw_log import K_RUN, K_WARN, fmt_hms


class ExtractTab(BaseTab):
    title = "Extract IPSW"

    def __init__(self, master, app, **kwargs):
        super().__init__(master, app, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self.is_windows = platform.system().lower() == "windows"

        form = ctk.CTkFrame(self)
        form.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        form.grid_columnconfigure(1, weight=1)

        self.ipsw = FilePicker(
            form,
            "IPSW / OTA file",
            filetypes=[("Firmware", "*.ipsw *.zip *.ipsw"), ("All files", "*.*")],
        )
        self.ipsw.grid(row=0, column=0, columnspan=2, sticky="ew", padx=4, pady=4)

        self.output = FilePicker(form, "Output folder", directory=True)
        self.output.grid(row=1, column=0, columnspan=2, sticky="ew", padx=4, pady=4)

        options = ctk.CTkFrame(self)
        options.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        for i, (label, key) in enumerate(
            [
                ("Kernelcache", "kernel"),
                ("dyld_shared_cache", "dyld"),
                ("DeviceTree", "dtree"),
                ("SEP firmware", "sep"),
                ("iBoot", "iboot"),
                ("SPTM/TXM", "sptm"),
                ("System version", "sys-ver"),
            ]
        ):
            chk = ctk.CTkCheckBox(options, text=label)
            chk.grid(row=i // 4, column=i % 4, padx=8, pady=6, sticky="w")
            setattr(self, "opt_%s" % key, chk)
            if key == "dyld" and self.is_windows:
                chk.configure(state="disabled")

        self.note = ctk.CTkLabel(
            self,
            text="",
            text_color="orange",
            font=("Segoe UI", 12),
            wraplength=900,
            justify="left",
        )
        self.note.grid(row=2, column=0, padx=10, pady=(0, 4), sticky="w")
        if self.is_windows:
            self.note.configure(
                text="Note: dyld_shared_cache extraction is not supported on Windows "
                "(go-apfs limitation). Use macOS/Linux for that, or extract dyld "
                "from a local cache file via the dyld_shared_cache tab."
            )

        self.run_btn = ctk.CTkButton(self, text="Extract", command=self.extract)
        self.run_btn.grid(row=4, column=0, padx=10, pady=(0, 10), sticky="w")

        self.build_terminal(row=3)
        self._status_lbl = ctk.CTkLabel(
            self._terminal_frame,
            text="",
            font=("Segoe UI", 11),
            text_color="gray",
            anchor="w",
        )
        self._status_lbl.grid(row=2, column=0, sticky="ew", padx=8, pady=(0, 6))

    def _set_status(self, text):
        self._status_lbl.configure(text=text)

    def _render_event(self, ev):
        super()._render_event(ev)
        if ev.kind == K_RUN:
            self._set_status(ev.text)

    def extract(self):
        args = ["extract"]
        for key in ["kernel", "dyld", "dtree", "sep", "iboot", "sptm", "sys-ver"]:
            checkbox = getattr(self, "opt_%s" % key)
            if key == "dyld" and self.is_windows:
                continue
            if checkbox.get():
                args += ["--%s" % key]

        path = self.ipsw.get()
        if not path:
            self.log("Select an IPSW/OTA file first", K_WARN)
            return
        if not os.path.isfile(path):
            self.log("IPSW file not found: %s" % path, K_WARN)
            return
        args += [path]

        output = self.output.get()
        if output:
            args += ["--output", output]

        self._extract_start = time.time()
        self.run_btn.configure(state="disabled")
        self._set_status("Starting extraction...")
        self.parser = self.run_command(
            args,
            cwd=output or None,
            operation="extract",
            start_text="Starting IPSW extraction",
            on_done=self._extract_done,
            output=output or os.getcwd(),
        )

    def _extract_done(self, rc, parser):
        elapsed = time.time() - self._extract_start
        for ev in parser.extract_completion(rc):
            self._render_event(ev)
        state = parser.extract_state(rc)
        if state == "ok":
            self._set_status("Completed in %s" % fmt_hms(elapsed))
        elif state == "warn":
            self._set_status("Completed with warnings in %s" % fmt_hms(elapsed))
        else:
            self._set_status("Failed in %s" % fmt_hms(elapsed))
        self.run_btn.configure(state="normal")
