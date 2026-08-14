import customtkinter as ctk
from tkinter import filedialog


KIND_COLORS = {
    "info": "#c9d1d9",
    "run": "#79c0ff",
    "ok": "#7ee787",
    "warn": "#e3b341",
    "error": "#ff7b72",
    "raw": "#d2d2d2",
    "dim": "#8b949e",
}


class TerminalBox(ctk.CTkTextbox):
    def __init__(self, master, **kwargs):
        kwargs.setdefault("font", ("Consolas", 12))
        kwargs.setdefault("wrap", "word")
        kwargs.setdefault("state", "disabled")
        super().__init__(master, **kwargs)
        self._max_lines = 5000
        for name, color in KIND_COLORS.items():
            self.tag_config(name, foreground=color)

    def append(self, text, kind="info"):
        if kind not in KIND_COLORS:
            kind = "info"
        self.configure(state="normal")
        start = self.index("end-1c")
        self.insert("end", "%s\n" % text)
        self.tag_add(kind, start, "end-1c")
        self._trim()
        self.configure(state="disabled")
        self.see("end")

    def _trim(self):
        try:
            count = int(self.index("end-1c").split(".")[0])
        except Exception:
            return
        if count > self._max_lines:
            self.delete("1.0", "%d.0" % (count - self._max_lines + 1))

    def clear(self):
        self.configure(state="normal")
        self.delete("1.0", "end")
        self.configure(state="disabled")


class FilePicker(ctk.CTkFrame):
    def __init__(self, master, label, filetypes=None, directory=False, **kwargs):
        super().__init__(master, **kwargs)
        self.filetypes = filetypes or [("All files", "*.*")]
        self.directory = directory
        self.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self, text=label).grid(row=0, column=0, padx=(8, 8), pady=6, sticky="w")
        self.entry = ctk.CTkEntry(self, placeholder_text="Select file...")
        self.entry.grid(row=0, column=1, padx=(0, 8), pady=6, sticky="ew")
        ctk.CTkButton(self, text="Browse", width=80, command=self._browse).grid(
            row=0, column=2, padx=(0, 8), pady=6
        )

    def _browse(self):
        if self.directory:
            path = filedialog.askdirectory()
        else:
            path = filedialog.askopenfilename(filetypes=self.filetypes)
        if path:
            self.set(path)

    def set(self, value):
        self.entry.delete(0, "end")
        self.entry.insert(0, value)

    def get(self):
        return self.entry.get().strip()
