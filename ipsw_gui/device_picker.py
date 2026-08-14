"""Searchable device picker for the ipsw GUI.

Replaces the huge native CTkComboBox dropdown with a compact, searchable
popup that reuses the application's existing device data (loaded via the
existing ``ipsw device-list --json`` flow).

* DeviceField - the selector widget that opens the popup (drop-in replacement
  for CTkComboBox: implements get/set/configure(values=...)).
* DevicePickerPopup - the popup with a search box, category rail, device list,
  recent-devices, total count and a refresh button.
"""

import json
import os
import queue
import threading
import time

import customtkinter as ctk

# --------------------------------------------------------------------------- #
# Shared device metadata helpers (single source of truth for the GUI)
# --------------------------------------------------------------------------- #

def categorize(pid):
    p = (pid or "").lower()
    if p.startswith("iphone"):
        return "iPhone"
    if p.startswith("ipad"):
        return "iPad"
    if p.startswith("watch"):
        return "Apple Watch"
    if p.startswith("appletv"):
        return "Apple TV"
    if p.startswith("vision"):
        return "Vision Pro"
    if p.startswith("mac") or p.startswith("ibridge") or p.startswith("armp"):
        return "Mac"
    if p.startswith("audioaccessory") or "homepod" in p:
        return "Audio / HomePod"
    if "accessory" in p:
        return "Accessories"
    return "Other"


CATEGORIES = [
    "iPhone",
    "iPad",
    "Mac",
    "Apple Watch",
    "Apple TV",
    "Vision Pro",
    "Audio / HomePod",
    "Accessories",
    "Other",
]

# --------------------------------------------------------------------------- #
# Local persistence (recent devices + cached model numbers)
# --------------------------------------------------------------------------- #

_DATA_DIR = os.path.join(os.path.expanduser("~"), ".ipsw-gui")
RECENT_FILE = os.path.join(_DATA_DIR, "recent_devices.json")
MODEL_FILE = os.path.join(_DATA_DIR, "models.json")
_RECENT_MAX = 8


def _load_json(path, default):
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
    except Exception:
        pass
    return default


def _save_json(path, value):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(value, fh, indent=2)
    except Exception:
        pass


def load_recent():
    data = _load_json(RECENT_FILE, [])
    if isinstance(data, list):
        return [str(x) for x in data][:_RECENT_MAX]
    return []


def add_recent(identifier):
    items = load_recent()
    if identifier in items:
        items.remove(identifier)
    items.insert(0, identifier)
    _save_json(RECENT_FILE, items[:_RECENT_MAX])


_MODEL_CACHE = _load_json(MODEL_FILE, {})
_MODEL_LOCK = threading.Lock()


def load_model_cache():
    return _MODEL_CACHE


def _save_model_cache():
    with _MODEL_LOCK:
        _save_json(MODEL_FILE, _MODEL_CACHE)


def _fetch_models(ipsw, identifiers, on_result, on_done):
    """Fetch board/model codes via the existing device-info command.

    Runs in a background thread; calls ``on_result(identifier, models)`` per
    lookup and ``on_done(identifiers)`` when the batch finishes. Results are
    cached to ``~/.ipsw-gui/models.json`` so repeat opens are instant.
    """
    def worker():
        for ident in identifiers:
            models = []
            try:
                res = ipsw.run_sync(["device-info", "--prod", ident, "--json"], timeout=60)
                if res.returncode == 0:
                    raw = res.output.strip()
                    start = raw.find("{")
                    end = raw.rfind("}")
                    if start != -1 and end > start:
                        try:
                            data = json.loads(raw[start:end + 1])
                        except Exception:
                            data = None
                        if isinstance(data, dict):
                            entry = data.get(ident)
                            if isinstance(entry, dict):
                                boards = entry.get("boards") or {}
                                models = sorted(str(b) for b in boards.keys())
            except Exception:
                pass
            if models:
                with _MODEL_LOCK:
                    _MODEL_CACHE[ident] = models
                if on_result:
                    on_result(ident, models)
            time.sleep(0.04)
        _save_model_cache()
        if on_done:
            on_done(identifiers)

    threading.Thread(target=worker, daemon=True).start()


# --------------------------------------------------------------------------- #
# DeviceField - the selector widget shown on the card
# --------------------------------------------------------------------------- #

class DeviceField(ctk.CTkFrame):
    """Entry-like selector that opens the DevicePickerPopup on click.

    Implements the small API the rest of the app uses on a CTkComboBox:
    ``get()``, ``set(value)`` and ``configure(values=[...])``.
    """

    def __init__(self, master, app, tab, initial_category=None, on_select=None, **kwargs):
        super().__init__(
            master,
            corner_radius=8,
            border_width=1,
            border_color=("#4a4d50", "#5b5f66"),
            fg_color=("#343638", "#3a3d42"),
            **kwargs
        )
        self.app = app
        self.tab = tab
        self._initial_category = initial_category or (lambda: "iPhone")
        self._on_select = on_select
        self._value = ""
        self._values = []
        self.grid_columnconfigure(0, weight=1)

        self._label = ctk.CTkLabel(
            self,
            text="Select device...",
            anchor="w",
            font=("Segoe UI", 12),
            text_color=("#7a7a7a", "#9a9a9a"),
        )
        self._label.grid(row=0, column=0, sticky="ew", padx=(10, 4), pady=5)
        self._arrow = ctk.CTkLabel(
            self, text="\u25be", width=22, text_color=("#7a7a7a", "#9a9a9a")
        )
        self._arrow.grid(row=0, column=1, padx=(0, 8))

        for widget in (self, self._label, self._arrow):
            widget.bind("<Button-1>", self._open_picker)
            widget.bind("<Return>", self._open_picker)
            widget.bind("<space>", self._open_picker)

        self._bind_enter_leave()

    def _bind_enter_leave(self):
        def on_enter(_e):
            self.configure(border_color=("#3f7fb0", "#3f7fb0"))
        def on_leave(_e):
            self.configure(border_color=("#4a4d50", "#5b5f66"))
        for widget in (self, self._label, self._arrow):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)

    # -- public API --------------------------------------------------------- #

    def get(self):
        return self._value

    def set(self, value):
        self._value = value or ""
        if self._value:
            self._label.configure(text=self._value, text_color=("#e8e8e8", "#f0f0f0"))
        else:
            self._label.configure(text="Select device...", text_color=("#7a7a7a", "#9a9a9a"))

    def configure(self, require_redraw=True, **kwargs):
        values = kwargs.pop("values", None)
        if values is not None:
            self._values = list(values)
        return super().configure(require_redraw=require_redraw, **kwargs)

    # -- popup -------------------------------------------------------------- #

    def _open_picker(self, _event=None):
        _close_active_picker()
        popup = DevicePickerPopup(
            self.app,
            self.tab,
            self.app,
            anchor_widget=self,
            initial_category=self._initial_category(),
            on_select=self._handle_select,
        )
        _set_active_picker(popup)

    def _handle_select(self, identifier):
        self.set(identifier)
        if self._on_select:
            self._on_select(identifier)


# --------------------------------------------------------------------------- #
# Picker popup
# --------------------------------------------------------------------------- #

_ACTIVE_PICKER = None


def _set_active_picker(popup):
    global _ACTIVE_PICKER
    _ACTIVE_PICKER = popup


def _close_active_picker():
    global _ACTIVE_PICKER
    if _ACTIVE_PICKER is not None:
        try:
            if _ACTIVE_PICKER.winfo_exists():
                _ACTIVE_PICKER.destroy()
        except Exception:
            pass
    _ACTIVE_PICKER = None


class _DeviceRow(ctk.CTkFrame):
    _ROW_H = 44

    def __init__(self, master, identifier, name, model, highlighted=False, command=None):
        super().__init__(master, corner_radius=6, fg_color="transparent")
        self._highlighted = False
        self._command = command
        self.grid_columnconfigure(0, weight=1)

        self._id_lbl = ctk.CTkLabel(
            self, text=identifier, font=("Consolas", 12, "bold"), anchor="w"
        )
        self._id_lbl.grid(row=0, column=0, sticky="ew", padx=(8, 4), pady=(3, 0))
        self._name_lbl = ctk.CTkLabel(
            self, text=name or "", font=("Segoe UI", 10), anchor="w",
            text_color=("#8a8a8a", "#a6a6a6"),
        )
        self._name_lbl.grid(row=1, column=0, sticky="ew", padx=(8, 4), pady=(0, 3))
        self._model_lbl = ctk.CTkLabel(
            self, text=model, font=("Consolas", 11), anchor="e", width=90,
            text_color=("#7a7a7a", "#9a9a9a"),
        )
        self._model_lbl.grid(row=0, column=1, rowspan=2, sticky="e", padx=(4, 8))

        self.set_highlight(highlighted)
        for widget in (self, self._id_lbl, self._name_lbl, self._model_lbl):
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def _on_click(self, _event):
        if self._command:
            self._command()

    def _on_enter(self, _event):
        if not self._highlighted:
            self.configure(fg_color="#2a2d3a")

    def _on_leave(self, _event):
        if not self._highlighted:
            self.configure(fg_color="transparent")

    def set_highlight(self, on):
        self._highlighted = bool(on)
        self.configure(fg_color="#24527a" if on else "transparent")
        self._id_lbl.configure(text_color="#ffffff" if on else ("#e8e8e8", "#f0f0f0"))

    def set_model(self, text):
        self._model_lbl.configure(text=text)


class _CategoryButton(ctk.CTkFrame):
    def __init__(self, master, text, count, active, command):
        super().__init__(master, corner_radius=6, fg_color="#24527a" if active else "transparent")
        self.grid_columnconfigure(0, weight=1)
        self._active = active
        self._command = command

        self._lbl = ctk.CTkLabel(
            self, text=text, font=("Segoe UI", 12, "bold" if active else "normal"),
            anchor="w", text_color="#ffffff" if active else ("#d8d8d8", "#e8e8e8"),
        )
        self._lbl.grid(row=0, column=0, sticky="ew", padx=(10, 4), pady=5)
        self._count_lbl = ctk.CTkLabel(
            self, text=str(count), font=("Segoe UI", 10),
            anchor="e", text_color=("#7a7a7a", "#9a9a9a"),
        )
        self._count_lbl.grid(row=0, column=1, padx=(0, 8))

        for widget in (self, self._lbl, self._count_lbl):
            widget.bind("<Button-1>", lambda _e: self._activate())

    def _activate(self):
        if self._command:
            self._command()

    def set_active(self, active):
        self._active = active
        self.configure(fg_color="#24527a" if active else "transparent")
        self._lbl.configure(
            font=("Segoe UI", 12, "bold" if active else "normal"),
            text_color="#ffffff" if active else ("#d8d8d8", "#e8e8e8"),
        )


class DevicePickerPopup(ctk.CTkToplevel):
    WIDTH = 470
    HEIGHT = 440

    def __init__(self, master, tab, app, anchor_widget, initial_category, on_select):
        super().__init__(master)
        self.tab = tab
        self.app = app
        self.on_select_cb = on_select
        self._queue = queue.Queue()
        self._refresh_job = None
        self._fetching = set()
        self._row_widgets = {}
        self._reload_tries = 0
        self._term = ""
        self._category = initial_category if initial_category in ("Recent",) + tuple(CATEGORIES) else "iPhone"
        self._highlight = 0
        self._results = []
        self._devices_snapshot = list(self.tab._devices)

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(fg_color="#20202a")

        outer = ctk.CTkFrame(
            self, corner_radius=12, border_width=1,
            border_color=("#3a3e46", "#4a4d55"), fg_color="#20202a",
        )
        outer.pack(fill="both", expand=True)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(1, weight=1)

        self._build_search(outer)
        self._build_body(outer)
        self._build_footer(outer)

        self._position(anchor_widget)
        self.geometry("%dx%d" % (self.WIDTH, self.HEIGHT))

        # keyboard: navigation works regardless of focus target
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Down>", lambda _e: self._move_highlight(1))
        self.bind("<Up>", lambda _e: self._move_highlight(-1))
        self.bind("<Return>", lambda _e: self._choose_highlight())
        self.bind("<KP_Enter>", lambda _e: self._choose_highlight())
        self.bind("<Key>", self._on_global_key)
        self.bind("<Button-1>", self._on_click_outside)

        # clicking anywhere on the main app closes the popup
        self._root_bind_id = self.app.bind("<Button-1>", lambda _e: self.destroy(), add="+")

        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.focus_force()
        self.after(50, self._poll_queue)
        self._refresh()
        self.search_entry.focus_set()

    # -- construction ------------------------------------------------------- #

    def _build_search(self, parent):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))
        row.grid_columnconfigure(0, weight=1)

        icon = ctk.CTkLabel(row, text="\U0001f50d", font=("Segoe UI", 14), width=24)
        icon.grid(row=0, column=0, padx=(0, 6))

        self.search_entry = ctk.CTkEntry(
            row, placeholder_text="Search device...", font=("Segoe UI", 13),
            corner_radius=8, height=34,
        )
        self.search_entry.grid(row=0, column=1, sticky="ew")

        self.search_entry.bind("<KeyRelease>", self._on_search_key)
        self.search_entry.bind("<Down>", lambda _e: self._move_highlight(1) or "break")
        self.search_entry.bind("<Up>", lambda _e: self._move_highlight(-1) or "break")
        self.search_entry.bind("<Return>", lambda _e: self._choose_highlight() or "break")
        self.search_entry.bind("<KP_Enter>", lambda _e: self._choose_highlight() or "break")
        self.search_entry.bind("<Escape>", lambda _e: self.destroy() or "break")

    def _build_body(self, parent):
        body = ctk.CTkFrame(parent, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=12)
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self.cat_rail = ctk.CTkScrollableFrame(
            body, width=150, fg_color="#23262f", corner_radius=8,
        )
        self.cat_rail.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.cat_rail.grid_columnconfigure(0, weight=1)

        self._category_buttons = {}
        cats = ["Recent"] + CATEGORIES
        for i, cat in enumerate(cats):
            if cat == "Recent":
                count = len(load_recent())
            else:
                count = len(self.tab._by_category.get(cat, []))
            btn = _CategoryButton(
                self.cat_rail, cat, count, cat == self._category,
                command=lambda c=cat: self._set_category(c),
            )
            btn.grid(row=i, column=0, sticky="ew", padx=4, pady=2)
            self._category_buttons[cat] = btn

        self.list_frame = ctk.CTkScrollableFrame(
            body, fg_color="#23262f", corner_radius=8,
        )
        self.list_frame.grid(row=0, column=1, sticky="nsew")
        self.list_frame.grid_columnconfigure(0, weight=1)

    def _build_footer(self, parent):
        footer = ctk.CTkFrame(parent, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=12, pady=(8, 10))
        footer.grid_columnconfigure(0, weight=1)

        self.total_lbl = ctk.CTkLabel(
            footer, text="", font=("Segoe UI", 11), anchor="w",
            text_color=("#8a8a8a", "#a0a0a0"),
        )
        self.total_lbl.grid(row=0, column=0, sticky="ew")

        self.refresh_btn = ctk.CTkButton(
            footer, text="\u21bb Refresh", width=92, height=26, font=("Segoe UI", 11),
            fg_color="#1f6aa5", hover_color="#2b7cc2", command=self._refresh_devices,
        )
        self.refresh_btn.grid(row=0, column=1)

    def _position(self, anchor_widget):
        self.update_idletasks()
        try:
            ax = anchor_widget.winfo_rootx()
            ay = anchor_widget.winfo_rooty()
            ah = anchor_widget.winfo_height()
        except Exception:
            ax, ay, ah = 20, 20, 30
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = ax
        y = ay + ah + 2
        if x + self.WIDTH > sw - 8:
            x = max(8, sw - self.WIDTH - 8)
        if y + self.HEIGHT > sh - 8:
            y = max(8, ay - self.HEIGHT - 2)
        self.geometry("+%d+%d" % (x, y))

    # -- behaviour ---------------------------------------------------------- #

    def _on_click_outside(self, event):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        x, y = self.winfo_rootx(), self.winfo_rooty()
        w, h = self.winfo_width(), self.winfo_height()
        if not (x <= event.x_root <= x + w and y <= event.y_root <= y + h):
            self.destroy()

    def _on_global_key(self, event):
        if event.char and event.char.isprintable():
            search_widget = getattr(self.search_entry, "_entry", None)
            if event.widget is not search_widget:
                self.search_entry.focus_set()
                self.search_entry.insert("end", event.char)
                self._on_search_key(event)
                return "break"
        return None

    def _on_search_key(self, _event=None):
        self._term = self.search_entry.get().strip().lower()
        self._highlight = 0
        self._debounce_refresh()

    def _set_category(self, cat):
        self._category = cat
        self.search_entry.delete(0, "end")
        self._term = ""
        self._highlight = 0
        for name, btn in self._category_buttons.items():
            btn.set_active(name == cat)
        self._refresh()

    def _debounce_refresh(self):
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
        self._refresh_job = self.after(60, self._refresh)

    # -- data --------------------------------------------------------------- #

    def _model_text(self, ident):
        models = load_model_cache().get(ident) or []
        return ", ".join(models)

    def _match(self, ident, term):
        parts = [ident, self.tab._device_info.get(ident, "")]
        meta = getattr(self.tab, "_device_meta", {}).get(ident) or {}
        if meta.get("target"):
            parts.append(meta["target"])
        if meta.get("platform"):
            parts.append(meta["platform"])
        for model in load_model_cache().get(ident) or []:
            parts.append(model)
        return term in " ".join(parts).lower()

    def _get_results(self):
        term = self._term
        if term:
            return sorted(
                ident for ident in self.tab._devices if self._match(ident, term)
            )
        if self._category == "Recent":
            known = set(self.tab._devices)
            return [d for d in load_recent() if d in known]
        return list(self.tab._by_category.get(self._category, []))

    def _refresh(self):
        self._refresh_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        for child in self.list_frame.winfo_children():
            child.destroy()
        self._row_widgets = {}

        ids = self._get_results()
        self._results = ids

        if not ids:
            self._empty_lbl = ctk.CTkLabel(
                self.list_frame, text="", font=("Segoe UI", 12),
                text_color=("#8a8a8a", "#a0a0a0"),
            )
            self._empty_lbl.grid(row=0, column=0, sticky="ew", padx=10, pady=20)
            if not self.tab._devices:
                self._empty_lbl.configure(text="No devices loaded.\nClick \u21bb Refresh to load them.")
            elif self._term:
                self._empty_lbl.configure(text="No devices match \u201c%s\u201d" % self._term)
            else:
                self._empty_lbl.configure(text="No devices in this category.")
            self._update_footer()
            return

        lbl = getattr(self, "_empty_lbl", None)
        if lbl is not None:
            lbl.grid_forget()
            self._empty_lbl = None
        self._highlight = min(self._highlight, len(ids) - 1)
        for i, ident in enumerate(ids):
            row = _DeviceRow(
                self.list_frame,
                ident,
                self.tab._device_info.get(ident, ""),
                self._model_text(ident),
                highlighted=(i == self._highlight),
                command=lambda d=ident: self._pick(d),
            )
            row.grid(row=i, column=0, sticky="ew", padx=3, pady=1)
            self._row_widgets[ident] = row

        self._update_footer()
        self._maybe_fetch_models(ids)

    def _maybe_fetch_models(self, ids):
        missing = [
            ident for ident in ids
            if ident not in load_model_cache() and ident not in self._fetching
        ]
        if not missing:
            return
        self._fetching.update(missing)

        def on_result(ident, models):
            self._queue.put(("models", ident, models))

        def on_done(batch):
            self._queue.put(("fetch_done", batch))

        _fetch_models(self.app.ipsw, missing, on_result, on_done)

    def _update_footer(self):
        total = len(self.tab._devices)
        shown = len(self._results)
        if self._term:
            self.total_lbl.configure(text="%d results / %d devices" % (shown, total))
        else:
            self.total_lbl.configure(text="Total: %d devices" % total)

    # -- selection / navigation --------------------------------------------- #

    def _pick(self, ident):
        add_recent(ident)
        cb = self.on_select_cb
        self.destroy()
        if cb:
            cb(ident)

    def _choose_highlight(self):
        if self._results and 0 <= self._highlight < len(self._results):
            self._pick(self._results[self._highlight])

    def _move_highlight(self, delta):
        if not self._results:
            return
        n = len(self._results)
        self._highlight = (self._highlight + delta) % n
        for i, ident in enumerate(self._results):
            row = self._row_widgets.get(ident)
            if row is not None:
                row.set_highlight(i == self._highlight)
        self._ensure_visible(self._highlight)

    def _ensure_visible(self, index):
        canvas = getattr(self.list_frame, "_parent_canvas", None)
        if canvas is None or not self._results:
            return
        row_h = _DeviceRow._ROW_H
        total_h = len(self._results) * row_h
        if total_h <= 0:
            return
        view = canvas.yview()
        top_needed = (index * row_h) / total_h
        bottom_needed = ((index + 1) * row_h) / total_h
        if bottom_needed > view[1] or top_needed < view[0]:
            canvas.yview_moveto(top_needed)

    # -- background queue --------------------------------------------------- #

    def _poll_queue(self):
        try:
            while True:
                item = self._queue.get_nowait()
                kind = item[0]
                if kind == "models":
                    _, ident, models = item
                    row = self._row_widgets.get(ident)
                    if row is not None:
                        row.set_model(", ".join(models))
                    if self._term:
                        self._debounce_refresh()
                elif kind == "fetch_done":
                    self._fetching.difference_update(item[1])
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(50, self._poll_queue)
        except Exception:
            pass

    # -- refresh ------------------------------------------------------------ #

    def _refresh_devices(self):
        self._reload_tries = 0
        self._devices_snapshot = list(self.tab._devices)
        self.tab.fetch_devices()
        self.after(250, self._poll_reload)

    def _poll_reload(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        if list(self.tab._devices) != self._devices_snapshot:
            self._devices_snapshot = list(self.tab._devices)
            self._reload_tries = 0
            for name, btn in self._category_buttons.items():
                if name == "Recent":
                    btn._count_lbl.configure(text=str(len(load_recent())))
                else:
                    btn._count_lbl.configure(text=str(len(self.tab._by_category.get(name, []))))
            self._refresh()
            return
        self._reload_tries += 1
        if self._reload_tries < 120:
            self.after(250, self._poll_reload)

    def destroy(self):
        global _ACTIVE_PICKER
        if _ACTIVE_PICKER is self:
            _ACTIVE_PICKER = None
        try:
            if self._root_bind_id:
                self.app.unbind("<Button-1>", self._root_bind_id)
        except Exception:
            pass
        super().destroy()