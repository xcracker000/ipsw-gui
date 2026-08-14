"""Supported Models tab.

Lists every device identifier the ``ipsw`` backend knows about, grouped by
category, with a live search box and lazily-fetched board/model codes.
"""

import json

import customtkinter as ctk

from .base import BaseTab
from ..device_picker import categorize, CATEGORIES, load_model_cache, _fetch_models
from ..ipsw_log import K_INFO, K_RUN, K_OK, K_WARN, K_ERROR, K_DIM


class _ModelRow(ctk.CTkFrame):
    _ROW_H = 46

    def __init__(self, master, identifier, name, models, command=None):
        super().__init__(master, corner_radius=6, fg_color="transparent")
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
            self, text=models, font=("Consolas", 11), anchor="e",
            text_color=("#7a7a7a", "#9a9a9a"),
        )
        self._model_lbl.grid(row=0, column=1, rowspan=2, sticky="e", padx=(4, 8))

        for widget in (self, self._id_lbl, self._name_lbl, self._model_lbl):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_click)

    def _on_enter(self, _e):
        self.configure(fg_color="#2a2d3a")

    def _on_leave(self, _e):
        self.configure(fg_color="transparent")

    def _on_click(self, _e):
        if self._command:
            self._command()

    def set_models(self, text):
        self._model_lbl.configure(text=text)


class _CategoryChip(ctk.CTkFrame):
    def __init__(self, master, text, active, command):
        super().__init__(master, corner_radius=14, fg_color="#24527a" if active else "#2b2e36")
        self._command = command
        self._lbl = ctk.CTkLabel(
            self, text=text, font=("Segoe UI", 12, "bold" if active else "normal"),
            text_color="#ffffff" if active else ("#d8d8d8", "#e8e8e8"),
        )
        self._lbl.grid(row=0, column=0, padx=12, pady=4)
        for widget in (self, self._lbl):
            widget.bind("<Button-1>", lambda _e: self._activate())

    def _activate(self):
        if self._command:
            self._command()

    def set_active(self, active):
        self.configure(fg_color="#24527a" if active else "#2b2e36")
        self._lbl.configure(
            font=("Segoe UI", 12, "bold" if active else "normal"),
            text_color="#ffffff" if active else ("#d8d8d8", "#e8e8e8"),
        )


class ModelsTab(BaseTab):
    title = "Supported Models"

    def __init__(self, master, app, **kwargs):
        super().__init__(master, app, **kwargs)
        self._devices = []
        self._device_info = {}
        self._device_meta = {}
        self._by_category = {c: [] for c in CATEGORIES}
        self._term = ""
        self._category = "All"
        self._fetching = set()
        self._row_widgets = {}
        self._results = []
        self._refresh_job = None
        self._refresh_btn = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_toolbar()
        self._build_categories()
        self._build_list()
        self.build_terminal(row=3, min_height=150)

        self.after(150, self.refresh)

    # -- construction ------------------------------------------------------ #

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self)
        toolbar.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        toolbar.grid_columnconfigure(1, weight=1)

        self._refresh_btn = ctk.CTkButton(
            toolbar, text="\u21bb Refresh", width=110, command=self.refresh
        )
        self._refresh_btn.grid(row=0, column=0, padx=6, pady=6)

        self.search_entry = ctk.CTkEntry(
            toolbar, placeholder_text="Search models / identifiers / model codes..."
        )
        self.search_entry.grid(row=0, column=1, padx=6, pady=6, sticky="ew")
        self.search_entry.bind("<KeyRelease>", lambda _e: self._on_search())

        self.count_lbl = ctk.CTkLabel(toolbar, text="", font=("Segoe UI", 12), width=120)
        self.count_lbl.grid(row=0, column=2, padx=6, pady=6)

    def _build_categories(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 8))
        self._cat_chips = {}
        cats = ["All"] + CATEGORIES
        for i, cat in enumerate(cats):
            chip = _CategoryChip(
                bar, cat, cat == self._category,
                command=lambda c=cat: self._set_category(c),
            )
            chip.grid(row=0, column=i, padx=3)
            self._cat_chips[cat] = chip

    def _build_list(self):
        self.list_frame = ctk.CTkScrollableFrame(self, fg_color="#23262f", corner_radius=8)
        self.list_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 8))
        self.list_frame.grid_columnconfigure(0, weight=1)

    # -- data -------------------------------------------------------------- #

    def refresh(self):
        if self._refresh_btn is not None:
            self._refresh_btn.configure(state="disabled", text="Loading...")
        self.log("Fetching supported models...", K_RUN)
        buffer = []

        def on_line(line):
            buffer.append(line)

        def on_done(rc):
            if self._refresh_btn is not None:
                self._refresh_btn.configure(state="normal", text="\u21bb Refresh")
            raw = "\n".join(buffer)
            start = raw.find("[")
            end = raw.rfind("]")
            if start == -1 or end == -1 or end <= start:
                self.log("Could not parse device-list JSON output", K_WARN)
                return
            try:
                data = json.loads(raw[start:end + 1])
            except json.JSONDecodeError:
                self.log("Could not parse device-list JSON output", K_WARN)
                return
            self._populate(data)

        self.app.ipsw.run_async(
            ["device-list", "--json"],
            on_output=on_line,
            on_done=on_done,
            scheduler=self._sched,
        )

    def _populate(self, data):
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
            self.log("No supported models found", K_WARN)
            return
        self._devices = ids
        self._device_info = info
        self._device_meta = meta
        self._by_category = {c: [] for c in CATEGORIES}
        for device in ids:
            self._by_category[categorize(device)].append(device)
        total = len(ids)
        self.log("%d supported models loaded" % total, K_OK)
        for c in CATEGORIES:
            if self._by_category[c]:
                self.log("%s: %d" % (c, len(self._by_category[c])), K_DIM, ts=False)
        self._render()

    def _match(self, ident):
        term = self._term
        if not term:
            return True
        parts = [ident, self._device_info.get(ident, "")]
        meta = self._device_meta.get(ident) or {}
        if meta.get("target"):
            parts.append(meta["target"])
        if meta.get("platform"):
            parts.append(meta["platform"])
        for model in load_model_cache().get(ident) or []:
            parts.append(model)
        return term in " ".join(parts).lower()

    # -- interaction ------------------------------------------------------- #

    def _on_search(self):
        self._term = self.search_entry.get().strip().lower()
        self._debounce_render()

    def _set_category(self, cat):
        self._category = cat
        for name, chip in self._cat_chips.items():
            chip.set_active(name == cat)
        self._render()

    def _debounce_render(self):
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
        self._refresh_job = self.after(60, self._render)

    def _render(self):
        self._refresh_job = None
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._row_widgets = {}

        ids = [d for d in self._devices if self._match(d)]
        if self._category != "All":
            ids = [d for d in ids if d in self._by_category.get(self._category, [])]
        self._results = ids

        if not ids:
            self.count_lbl.configure(text="0 models")
            return

        self.count_lbl.configure(text="%d models" % len(ids))
        for i, ident in enumerate(ids):
            row = _ModelRow(
                self.list_frame,
                ident,
                self._device_info.get(ident, ""),
                self._model_text(ident),
                command=lambda d=ident: self._show_detail(d),
            )
            row.grid(row=i, column=0, sticky="ew", padx=3, pady=1)
            self._row_widgets[ident] = row

        self._maybe_fetch_models(ids)

    def _model_text(self, ident):
        models = load_model_cache().get(ident) or []
        return ", ".join(models)

    def _maybe_fetch_models(self, ids):
        missing = [
            ident for ident in ids
            if ident not in load_model_cache() and ident not in self._fetching
        ]
        if not missing:
            return
        self._fetching.update(missing)

        def on_result(ident, models):
            self._sched(lambda: self._on_models(ident, models))

        def on_done(batch):
            self._sched(lambda: self._fetching.difference_update(batch))

        _fetch_models(self.app.ipsw, missing, on_result, on_done)

    def _on_models(self, ident, models):
        row = self._row_widgets.get(ident)
        if row is not None:
            row.set_models(", ".join(models))
        if self._term:
            self._debounce_render()

    def _show_detail(self, ident):
        name = self._device_info.get(ident, "")
        meta = self._device_meta.get(ident) or {}
        self.log("Selected model: %s" % ident, K_INFO)
        if name:
            self.log("Description: %s" % name, K_DIM, ts=False)
        for key in ("target", "platform"):
            if meta.get(key):
                self.log("%s: %s" % (key.capitalize(), meta[key]), K_DIM, ts=False)
        models = load_model_cache().get(ident)
        if models:
            self.log("Model codes: %s" % ", ".join(models), K_DIM, ts=False)
