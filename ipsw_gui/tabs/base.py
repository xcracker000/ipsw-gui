import queue
import time
import customtkinter as ctk
from ..widgets import TerminalBox
from ..ipsw_log import (
    IpswProcessOutputParser,
    K_INFO,
    K_RUN,
    K_OK,
    K_WARN,
    K_ERROR,
    K_RAW,
    K_DIM,
)

_SYMBOLS = {
    K_INFO: "\u2139",
    K_RUN: "\u2192",
    K_OK: "\u2713",
    K_WARN: "\u26a0",
    K_ERROR: "\u2717",
    K_RAW: "",
    K_DIM: "",
}


class BaseTab(ctk.CTkFrame):
    title = ""

    def __init__(self, master, app, **kwargs):
        super().__init__(master, **kwargs)
        self.app = app
        self._ui_queue = queue.Queue()
        self._proc = None
        self._stopped = False
        self.after(50, self._poll_ui)

    def _poll_ui(self):
        try:
            while True:
                fn = self._ui_queue.get_nowait()
                fn()
        except queue.Empty:
            pass
        self.after(50, self._poll_ui)

    def _sched(self, fn):
        self._ui_queue.put(fn)

    # -- log rendering ------------------------------------------------------ #

    def _log_box(self):
        return getattr(self, "terminal", None) or getattr(self, "log_panel", None)

    def log(self, text, kind=K_INFO, ts=True):
        box = self._log_box()
        if box is None:
            return
        sym = _SYMBOLS.get(kind, "")
        if sym:
            text = "%s %s" % (sym, text)
        elif kind == K_DIM:
            text = "  %s" % text
        if ts:
            text = "%s %s" % (time.strftime("[%H:%M:%S]"), text)
        box.append(text, kind=kind)

    def clear_terminal(self):
        box = self._log_box()
        if box is not None:
            box.clear()

    def build_terminal(self, row=2, min_height=240):
        frame = ctk.CTkFrame(self)
        frame.grid(row=row, column=0, sticky="nsew", padx=10, pady=(0, 10))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=8, pady=(6, 0))
        ctk.CTkLabel(header, text="Log / Console", font=("Segoe UI", 13, "bold")).pack(side="left")
        ctk.CTkButton(header, text="Clear", width=70, command=self.clear_terminal).pack(side="right")

        self.terminal = TerminalBox(frame, height=min_height)
        self.terminal.grid(row=1, column=0, sticky="nsew", padx=8, pady=6)

        self.grid_rowconfigure(row, weight=1)
        self._terminal_frame = frame

    # -- command execution through the central parser ---------------------- #

    def run_command(self, args, cwd=None, operation=None, start_text=None, on_done=None, **meta):
        """Run ``ipsw <args>`` and route every output line through the central
        ``IpswProcessOutputParser`` before it reaches the GUI log.

        Returns the parser instance (for diagnostics / late meta).
        """
        if start_text:
            self.log(start_text, K_RUN)
        parser = IpswProcessOutputParser(operation)
        parser.command = " ".join(args)
        parser.meta.update(meta)
        self._parser = parser
        self._stopped = False
        self._proc = None

        def on_line(line):
            for ev in parser.feed(line):
                self._render_event(ev)

        def done(rc):
            parser.exit_code = rc
            self._proc = None
            if on_done is not None:
                on_done(rc, parser)
            else:
                self._render_completion(parser, rc)

        self.app.ipsw.run_async(
            args,
            on_output=on_line,
            on_done=done,
            cwd=cwd,
            scheduler=self._sched,
            on_start=self._on_proc_start,
        )
        return parser

    def _on_proc_start(self, proc):
        self._proc = proc

    def _render_event(self, ev):
        self.log(ev.text, ev.kind, ts=ev.ts)

    def _render_completion(self, parser, rc):
        for ev in parser.completion_events(rc, stopped=self._stopped):
            self._render_event(ev)

    def stop(self):
        if self._proc is not None:
            self._stopped = True
            try:
                self._proc.kill()
            except Exception:
                pass
