"""Centralized output-processing layer for the ipsw CLI GUI.

Every command that runs the ``ipsw`` binary pipes its stdout/stderr through
``IpswProcessOutputParser`` before anything is shown in the GUI log::

    ipsw CLI process
         |
    stdout / stderr
         |
    ANSI cleanup
         |
    CLI help/usage filtering
         |
    error/warning classification
         |
    operation-specific parsing
         |
    structured LogEvent
         |
    GUI Log / Console

Raw stdout/stderr are preserved internally for diagnostics; the GUI only ever
renders the cleaned, classified ``LogEvent`` stream.
"""

import os
import re
import time
from dataclasses import dataclass, field

# event kinds
K_INFO = "info"
K_RUN = "run"
K_OK = "ok"
K_WARN = "warn"
K_ERROR = "error"
K_RAW = "raw"
K_DIM = "dim"

_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_ANSI_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_HELP_HEADS = (
    "Usage:",
    "Incorrect Usage:",
    "Aliases:",
    "Examples:",
    "Flags:",
    "Global Flags:",
    "Options:",
    "Commands:",
    "Available Commands:",
)

_MISSING_OPTIONAL_RE = re.compile(
    r"(no files found matching .*sptm.*im4p|no files found matching .*txm.*im4p"
    r"|no (SPTM|TXM) firmware found)",
    re.IGNORECASE,
)

# raw error text -> (kind, friendly message)
_ERROR_RULES = [
    (
        re.compile(r"failed to pick usb connected devices.*no devices found", re.IGNORECASE),
        K_WARN,
        "No USB-connected device found",
    ),
    (re.compile(r"no usb[- ]?connected devices", re.IGNORECASE), K_WARN, "No USB-connected device found"),
    (re.compile(r"no devices found", re.IGNORECASE), K_WARN, "No USB-connected device found"),
    (re.compile(r"device not connected", re.IGNORECASE), K_WARN, "Device not connected"),
    (re.compile(r"device .*not found", re.IGNORECASE), K_WARN, "Device not found"),
    (re.compile(r"no versions found", re.IGNORECASE), K_WARN, "No builds available for the selected device"),
    (re.compile(r"no builds found", re.IGNORECASE), K_WARN, "No builds available for the selected device"),
    (re.compile(r"failed to open file", re.IGNORECASE), K_ERROR, "Unable to open the requested file"),
    (re.compile(r"no such file or directory", re.IGNORECASE), K_ERROR, "File not found"),
    (re.compile(r"permission denied", re.IGNORECASE), K_ERROR, "Permission denied"),
    (re.compile(r"failed to connect to device", re.IGNORECASE), K_ERROR, "Failed to connect to device"),
]

_SUCCESS_TEXT = {
    "idev:list": "Device list retrieved",
    "idev:apps": "Installed applications retrieved",
    "idev:ps": "Process list retrieved",
    "idev:afc": "File list retrieved",
    "idev:diag": "Diagnostics retrieved",
    "idev:screen": "Screenshot saved",
    "idev:crash": "Crash logs retrieved",
    "idev:pcap": "Packet capture started",
    "idev:syslog": "Syslog stream stopped",
    "download": "Download completed successfully",
    "extract": "Extraction completed successfully",
}

_LIST_OPS = ("idev:list", "idev:apps", "idev:ps", "idev:afc", "idev:diag", "idev:crash")
_COUNT_LABELS = {
    "idev:list": "device",
    "idev:apps": "application",
    "idev:ps": "process",
    "idev:afc": "file",
    "idev:diag": "entry",
    "idev:crash": "crash log",
}
_PLURAL_OVERRIDE = {"process": "processes"}

_GLYPHS = "\u2a2f\u2713\u2022\u26a0"  # x / check / bullet / warning

_EXTRACT_CANONICAL = {
    "kernelcache": "KernelCache",
    "kernel cache": "KernelCache",
    "dyld_shared_cache": "dyld_shared_cache",
    "devicetree": "DeviceTree",
    "sep-firmware": "SEP firmware",
    "sep firmware": "SEP firmware",
    "iboot": "iBoot",
    "sptm firmware": "SPTM/TXM",
    "sptm": "SPTM/TXM",
    "txm firmware": "SPTM/TXM",
    "systemversion": "SystemVersion",
    "system version": "SystemVersion",
    "exclave": "Exclave",
}


def strip_ansi(text):
    """Remove all ANSI/VT escape and control sequences from ``text``."""
    return _ANSI_CTRL_RE.sub("", _ANSI_CSI_RE.sub("", text or ""))


def fmt_hms(sec):
    sec = max(0, int(sec or 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return "%02d:%02d:%02d" % (h, m, s)


@dataclass
class LogEvent:
    kind: str
    text: str
    raw: str = ""
    ts: bool = True
    command: str = ""
    exit_code: int = 0
    timestamp: float = field(default_factory=time.time)
    meta: dict = field(default_factory=dict)


def _is_help_header(line):
    for head in _HELP_HEADS:
        if line == head or line.startswith(head + " "):
            return True
    return False


def _friendly_error(line):
    for rx, kind, text in _ERROR_RULES:
        if rx.search(line):
            return kind, text
    return None


class IpswProcessOutputParser:
    """Cleans, filters and classifies raw CLI output into ``LogEvent``s.

    ``operation`` selects the operation-specific line classifier:

    * ``extract``       - stage/component parsing (``Extracting``, ``Created``)
    * ``idev:*``        - device-tool operations (count/summarize, syslog raw)
    * ``dyld``/``macho``- clean passthrough of useful data
    * ``download``      - clean classification only (progress lives elsewhere)
    * ``None``          - generic clean passthrough
    """

    def __init__(self, operation=None):
        self.operation = operation
        self.meta = {}
        self.reset()

    def reset(self):
        self.raw_lines = []
        self.clean_lines = []
        self.events = []
        self.warnings = []
        self.errors = []
        self.stages = []
        self.created = []
        self.exit_code = None
        self.command = ""
        self.started = time.time()
        self._in_help = False
        self._current_stage = None
        self._extract_errors = []

    @property
    def count(self):
        return len(self.clean_lines)

    # ------------------------------------------------------------------ #

    def feed(self, raw_line):
        """Process one raw CLI line; returns the ``LogEvent``s to display."""
        self.raw_lines.append(raw_line)
        raw_clean = strip_ansi(raw_line).rstrip()
        line = raw_clean.strip()
        if not line:
            return []

        if _is_help_header(line):
            self._in_help = True
            return []
        if self._in_help:
            if line and line[0] in _GLYPHS:
                self._in_help = False
            elif raw_clean[:1] in (" ", "\t") or line[:1] in ("#", "$"):
                return []
            else:
                self._in_help = False

        events = self._classify(line, raw_clean)
        self.events.extend(events)
        return events

    # ------------------------------------------------------------------ #

    def _classify(self, line, raw):
        c = line[0]
        if c == "\u2a2f":  # x mark
            stage = self._current_stage if self.operation == "extract" else None
            return self._classify_error(line[1:].strip(), stage, raw)
        if c == "\u26a0":  # warning sign
            msg = line[1:].strip()
            friendly = _friendly_error(msg)
            if friendly and friendly[0] == K_WARN:
                self.warnings.append(friendly[1])
                return [LogEvent(K_WARN, friendly[1], raw=msg)]
            self.warnings.append(msg)
            return [LogEvent(K_WARN, msg, raw=msg)]
        if c == "\u2713":  # check mark
            return [LogEvent(K_OK, line[1:].strip(), raw=raw)]
        if c == "\u2022":  # bullet
            return self._classify_bullet(line[1:].strip(), raw)
        return self._classify_plain(line, raw)

    def _classify_bullet(self, body, raw):
        if self.operation == "extract":
            return self._extract_bullet(body, raw)
        if body.startswith("Created "):
            path = body[len("Created "):].strip()
            self.created.append(path)
            return [
                LogEvent(K_OK, "File created", raw=raw),
                LogEvent(K_DIM, "\u2192 %s" % path, raw=raw, ts=False),
            ]
        return [LogEvent(K_INFO, body, raw=raw)]

    def _classify_plain(self, line, raw):
        op = self.operation or ""
        if line.startswith("Error:"):
            msg = line[len("Error:"):].strip()
            stage = self._current_stage if op == "extract" else None
            return self._classify_error(msg, stage, raw)
        friendly = _friendly_error(line)
        if friendly:
            kind, text = friendly
            if kind == K_WARN:
                self.warnings.append(text)
            else:
                self.errors.append(LogEvent(kind, text, raw=line, meta={"detail": line}))
            return []
        self.clean_lines.append(line)
        if op == "idev:syslog":
            return [LogEvent(K_RAW, line, raw=raw)]
        if op in _LIST_OPS:
            return []
        return [LogEvent(K_INFO, line, raw=raw)]

    def _classify_error(self, msg, stage, raw):
        if not msg:
            return []
        if self.operation == "extract":
            return self._extract_error(msg, stage, raw)
        friendly = _friendly_error(msg)
        if friendly:
            kind, text = friendly
            if kind == K_WARN:
                self.warnings.append(text)
            else:
                self.errors.append(LogEvent(kind, text, raw=msg, meta={"detail": msg}))
            return []
        ev = LogEvent(K_ERROR, msg, raw=msg)
        self.errors.append(ev)
        return []

    # -- extract operation ------------------------------------------------ #

    def _extract_bullet(self, body, raw):
        if body.startswith("Extracting "):
            name = body[len("Extracting "):].strip()
            name = _EXTRACT_CANONICAL.get(name.lower(), name)
            self._current_stage = name
            self.stages.append({"name": name, "status": "pending"})
            return [LogEvent(K_RUN, "Extracting %s" % name, raw=raw)]
        if body.startswith("Created "):
            path = body[len("Created "):].strip()
            self.created.append(path)
            name = self._current_stage or os.path.basename(path)
            self._mark_stage("ok")
            return [
                LogEvent(K_OK, "%s extracted" % name, raw=raw),
                LogEvent(K_DIM, "\u2192 %s" % path, raw=raw, ts=False),
            ]
        return [LogEvent(K_INFO, body, raw=raw)]

    def _extract_error(self, msg, stage, raw):
        if _MISSING_OPTIONAL_RE.search(msg):
            friendly = "SPTM/TXM firmware not found in this IPSW"
            self.warnings.append(friendly)
            self._mark_stage("warn")
            return [LogEvent(K_WARN, friendly, raw=msg)]
        self._extract_errors.append({"stage": stage, "message": msg})
        self._mark_stage("fail")
        if stage:
            return [LogEvent(K_ERROR, "%s failed" % stage, raw=msg, meta={"detail": msg})]
        self.warnings.append(msg)
        return []

    def _mark_stage(self, status):
        if self._current_stage is None:
            return
        for st in reversed(self.stages):
            if st["name"] == self._current_stage and st["status"] == "pending":
                st["status"] = status
                return

    def extract_state(self, rc):
        stage_errors = [e for e in self._extract_errors if e["stage"]]
        if stage_errors or (rc != 0 and not self.warnings):
            return "failed"
        if self.warnings:
            return "warn"
        return "ok"

    def extract_completion(self, rc):
        evs = []
        stage_errors = [e for e in self._extract_errors if e["stage"]]
        if stage_errors:
            reason = stage_errors[-1]["message"]
            evs.append(LogEvent(K_ERROR, "Extraction failed", meta={"detail": reason}))
            evs.append(LogEvent(K_DIM, "Reason: %s" % reason, ts=False))
        elif rc != 0 and not self.warnings:
            if self._extract_errors:
                reason = self._extract_errors[-1]["message"]
                evs.append(LogEvent(K_ERROR, "Extraction failed", meta={"detail": reason}))
                evs.append(LogEvent(K_DIM, "Reason: %s" % reason, ts=False))
            else:
                evs.append(LogEvent(K_ERROR, "Extraction failed (exit code %d)" % rc))
        elif self.warnings:
            evs.append(LogEvent(K_WARN, "Extraction completed with warnings"))
            for w in self.warnings:
                evs.append(LogEvent(K_DIM, "\u26a0 %s" % w, ts=False))
        else:
            evs.append(LogEvent(K_OK, "Extraction completed successfully"))
        out = self.meta.get("output") or os.getcwd()
        evs.append(LogEvent(K_DIM, "Output: %s" % out, ts=False))
        evs.append(LogEvent(K_DIM, "Total time: %s" % fmt_hms(time.time() - self.started), ts=False))
        return evs

    # -- completion ------------------------------------------------------- #

    def primary_error(self):
        if self.errors:
            return self.errors[0]
        if self.warnings:
            return LogEvent(K_WARN, self.warnings[0])
        return None

    def completion_events(self, rc, stopped=False):
        op = self.operation or ""
        if stopped:
            if op == "idev:syslog":
                return [LogEvent(K_OK, "Syslog stream stopped")]
            if op == "idev:pcap":
                evs = [LogEvent(K_OK, "Packet capture stopped")]
                evs += self._output_events()
                return evs
            return [LogEvent(K_OK, "Operation stopped")]
        if op == "extract":
            return self.extract_completion(rc)
        if rc == 0:
            return self._success_events(op)
        primary = self.primary_error()
        if primary is not None:
            return [primary]
        return [LogEvent(K_ERROR, "Command failed (exit code %d)" % rc)]

    def _success_events(self, op):
        if op in _LIST_OPS:
            n = self.count
            label = _COUNT_LABELS.get(op, "item")
            word = _PLURAL_OVERRIDE.get(label, label + "s") if n != 1 else label
            evs = [LogEvent(K_OK, _SUCCESS_TEXT.get(op, "Completed successfully"))]
            if n:
                evs.append(LogEvent(K_DIM, "%d %s found" % (n, word), ts=False))
            if op == "idev:list":
                for line in self.clean_lines[:15]:
                    evs.append(LogEvent(K_DIM, line, ts=False))
            return evs
        if op in ("idev:screen", "idev:pcap"):
            evs = [LogEvent(K_OK, _SUCCESS_TEXT.get(op, "Completed successfully"))]
            evs += self._output_events()
            return evs
        return [LogEvent(K_OK, _SUCCESS_TEXT.get(op, "Completed successfully"))]

    def _output_events(self):
        path = self.meta.get("output_path")
        if path:
            return [LogEvent(K_DIM, "\u2192 %s" % path, ts=False)]
        return []

    def diagnostics(self):
        return {
            "command": self.command,
            "operation": self.operation,
            "exit_code": self.exit_code,
            "duration": time.time() - self.started,
            "raw_lines": list(self.raw_lines),
            "events": [(e.kind, e.text) for e in self.events],
        }
