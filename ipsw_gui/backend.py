import glob
import os
import shutil
import subprocess
import sys
import threading
import time
import json
import urllib.request
from dataclasses import dataclass


@dataclass
class CommandResult:
    returncode: int
    output: str


class IPSWError(RuntimeError):
    pass


def _urls_preflight(binary, args, timeout=120):
    """Run `ipsw download ipsw ... --urls` and return the list of remote URLs."""
    try:
        proc = subprocess.run(
            [binary] + [str(a) for a in args] + ["--urls"],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
    except Exception:
        return []
    urls = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("http://") or line.startswith("https://"):
            urls.append(line)
    return urls


def _head_size(url, timeout=30):
    """Return the Content-Length of a remote URL, or None on failure."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            length = resp.headers.get("Content-Length")
            return int(length) if length else None
    except Exception:
        return None


def _scan_partials(scan_dir):
    """Return {path: size} for every *.download partial file under scan_dir."""
    candidates = {}
    try:
        for path in glob.glob(os.path.join(scan_dir, "**", "*.download"), recursive=True):
            if os.path.isfile(path):
                try:
                    candidates[path] = os.path.getsize(path)
                except OSError:
                    pass
    except Exception:
        pass
    return candidates


class IPSW:
    def __init__(self, binary=None):
        self.binary = binary or "ipsw"
        self.path = self._resolve()

    def _resolve(self):
        if os.path.isfile(self.binary):
            return self.binary
        found = shutil.which(self.binary)
        if found:
            return found
        bundled = self._bundled_binary()
        if bundled:
            return bundled
        here = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(here, "..", "bin", "ipsw.exe"),
            os.path.expanduser("~/.local/bin/ipsw"),
            os.path.expanduser("~/go/bin/ipsw"),
            os.path.expanduser("~/bin/ipsw"),
            "C:\\Program Files\\ipsw\\ipsw.exe",
            "C:\\Program Files (x86)\\ipsw\\ipsw.exe",
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return candidate
        return self.binary

    def is_available(self):
        if os.path.isfile(self.path):
            return True
        return shutil.which(self.path) is not None

    def _bundled_binary(self):
        base = getattr(sys, "_MEIPASS", None)
        if not base:
            return None
        candidate = os.path.join(base, "bin", "ipsw.exe")
        if os.path.isfile(candidate):
            return candidate
        return None

    def _cmd(self, args):
        return [self.path] + [str(a) for a in args]

    def run_sync(self, args, timeout=None):
        try:
            proc = subprocess.run(
                self._cmd(args),
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )
        except FileNotFoundError:
            raise IPSWError(
                "ipsw binary not found. Install it or set the binary path in Settings."
            )
        return CommandResult(proc.returncode, proc.stdout + proc.stderr)

    def run_async(self, args, on_output=None, on_done=None, cwd=None, scheduler=None, on_start=None):
        def emit(cb, *payload):
            if cb is None:
                return
            if scheduler:
                scheduler(lambda: cb(*payload))
            else:
                cb(*payload)

        def worker():
            try:
                proc = subprocess.Popen(
                    self._cmd(args),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    cwd=cwd,
                    encoding="utf-8",
                    errors="replace",
                )
                emit(on_start, proc)
                for line in proc.stdout or []:
                    emit(on_output, line.rstrip("\n"))
                proc.wait()
                emit(on_output, "")
                emit(on_done, proc.returncode)
            except FileNotFoundError:
                msg = "[ERROR] ipsw binary not found. Check Settings -> ipsw binary path."
                emit(on_output, msg)
                emit(on_done, -1)
            except Exception as exc:
                emit(on_output, "[ERROR] %s" % exc)
                emit(on_done, -1)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        return thread

    def download_async(
        self,
        args,
        scan_dir,
        cwd=None,
        on_start=None,
        on_tick=None,
        on_output=None,
        on_done=None,
        scheduler=None,
    ):
        """Download with real progress.

        ipsw renders its progress bar only on a TTY, so there is nothing to
        parse from stdout/stderr when spawned from a GUI. Instead we report
        progress by polling the growing ``*.download`` partial file on disk.
        The expected total is obtained from a HEAD request on the URL(s) that
        ``ipsw download ipsw ... --urls`` resolves.

        Callbacks (all marshalled to the scheduler thread when provided):
          on_start(proc)  - the running Popen, so the UI can kill it (pause/cancel)
          on_tick(stats)  - {"done","total","speed","elapsed","eta","path",...}
          on_output(line) - ipsw stdout/stderr lines
          on_done({"rc": rc})
        """
        binary = self.path

        def emit(cb, *payload):
            if cb is None:
                return
            if scheduler:
                scheduler(lambda: cb(*payload))
            else:
                cb(*payload)

        @staticmethod
        def _read_lines(proc, on_output, emit):
            try:
                for line in proc.stdout or []:
                    emit(on_output, line.rstrip("\n"))
            except Exception:
                pass

        def worker():
            try:
                urls = _urls_preflight(binary, args)
                total = 0
                known = True
                for url in urls[:10]:
                    size = _head_size(url)
                    if size is None:
                        known = False
                        break
                    total += size
                total = total if known else None
                emit(on_tick, {"phase": "start", "total": total})

                proc = subprocess.Popen(
                    [binary] + [str(a) for a in args],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    cwd=cwd,
                    encoding="utf-8",
                    errors="replace",
                )
                emit(on_start, proc)

                reader = threading.Thread(
                    target=_read_lines, args=(proc, on_output, emit), daemon=True
                )
                reader.start()

                start = time.time()
                prev_time = None
                prev = {}
                completed = 0
                last_active_size = 0
                speed = 0.0
                active = None

                while proc.poll() is None:
                    now = time.time()
                    candidates = _scan_partials(scan_dir)

                    if active is not None and active not in candidates:
                        completed += last_active_size
                        active = None
                    if active is None and candidates:
                        active = max(
                            candidates, key=lambda p: (candidates[p], os.path.getmtime(p))
                        )
                        last_active_size = candidates.get(active, 0)

                    done = completed + (candidates.get(active, 0) if active else 0)

                    inst = 0.0
                    if prev_time and active and prev.get(active) is not None:
                        dt = now - prev_time
                        if dt > 0:
                            inst = (candidates.get(active, 0) - prev.get(active, 0)) / dt
                    speed = (0.7 * speed + 0.3 * inst) if prev_time else inst

                    elapsed = now - start
                    eta = None
                    if total and speed > 0 and total > done:
                        eta = (total - done) / speed

                    emit(
                        on_tick,
                        {
                            "done": done,
                            "total": total,
                            "speed": speed,
                            "elapsed": elapsed,
                            "eta": eta,
                            "path": active,
                        },
                    )

                    prev = candidates
                    prev_time = now
                    time.sleep(0.25)

                reader.join(timeout=5)
                emit(on_done, {"rc": proc.returncode})
            except Exception as exc:
                emit(on_output, "[ERROR] %s" % exc)
                emit(on_done, {"rc": -1})

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        return thread

    def version(self):
        result = self.run_sync(["version"], timeout=30)
        return result.output.strip()

    def device_list(self):
        result = self.run_sync(["device-list", "--json"], timeout=60)
        if result.returncode != 0:
            raise IPSWError(result.output)
        try:
            return json.loads(result.output)
        except json.JSONDecodeError:
            return result.output

    def device_info(self, identifier):
        result = self.run_sync(["device-info", "--json", identifier], timeout=60)
        if result.returncode != 0:
            raise IPSWError(result.output)
        try:
            return json.loads(result.output)
        except json.JSONDecodeError:
            return result.output
