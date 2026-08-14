import customtkinter as ctk
from .base import BaseTab
from ..widgets import FilePicker
from ..ipsw_log import K_WARN

_OP_START = {
    "info": "Reading dyld_shared_cache info",
    "extract": "Extracting dylib",
    "objc": "Dumping Objective-C classes",
    "swift": "Dumping Swift metadata",
    "disass": "Disassembling symbol",
    "symaddr": "Resolving symbol",
    "str": "Searching dyld_shared_cache",
    "image": "Listing dyld_shared_cache images",
    "imports": "Listing dylib imports",
}


class DyldTab(BaseTab):
    title = "dyld_shared_cache"

    def __init__(self, master, app, **kwargs):
        super().__init__(master, app, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        form = ctk.CTkFrame(self)
        form.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        form.grid_columnconfigure(1, weight=1)

        self.cache = FilePicker(
            form,
            "dyld_shared_cache file",
            filetypes=[("Shared cache", "*"), ("All files", "*.*")],
        )
        self.cache.grid(row=0, column=0, columnspan=2, sticky="ew", padx=4, pady=4)

        ctk.CTkLabel(form, text="Dylib name (for extract)").grid(row=1, column=0, padx=8, pady=6, sticky="w")
        self.dylib = ctk.CTkEntry(form, placeholder_text="e.g. Foundation")
        self.dylib.grid(row=1, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(form, text="Class name (for objc)").grid(row=2, column=0, padx=8, pady=6, sticky="w")
        self.objc_class = ctk.CTkEntry(form, placeholder_text="e.g. NSString")
        self.objc_class.grid(row=2, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(form, text="Symbol (for disass/symaddr)").grid(row=3, column=0, padx=8, pady=6, sticky="w")
        self.symbol = ctk.CTkEntry(form, placeholder_text="e.g. _main")
        self.symbol.grid(row=3, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(form, text="Search string").grid(row=4, column=0, padx=8, pady=6, sticky="w")
        self.search_str = ctk.CTkEntry(form, placeholder_text="e.g. com.apple.foo")
        self.search_str.grid(row=4, column=1, padx=8, pady=6, sticky="ew")

        actions = ctk.CTkFrame(self)
        actions.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        for i, (label, key) in enumerate(
            [
                ("Info", "info"),
                ("Extract dylib", "extract"),
                ("ObjC class dump", "objc"),
                ("Swift dump", "swift"),
                ("Disassemble", "disass"),
                ("Symaddr", "symaddr"),
                ("Search string", "str"),
                ("Images", "image"),
                ("Imports", "imports"),
            ]
        ):
            btn = ctk.CTkButton(actions, text=label, width=120, command=lambda k=key: self.action(k))
            btn.grid(row=i // 5, column=i % 5, padx=6, pady=6, sticky="w")

        self.build_terminal()

    def _path(self):
        path = self.cache.get()
        if not path:
            self.log("Select a dyld_shared_cache file first", K_WARN)
            return None
        return path

    def action(self, key):
        path = self._path()
        if not path:
            return

        start = _OP_START.get(key, "Running %s" % key)
        if key == "info":
            self.run_command(["dyld", "info", path], operation="dyld", start_text=start)
        elif key == "extract":
            dylib = self.dylib.get()
            if not dylib:
                self.log("Enter a dylib name", K_WARN)
                return
            self.run_command(
                ["dyld", "extract", "--dylib", dylib, path],
                operation="dyld", start_text="%s: %s" % (start, dylib),
            )
        elif key == "objc":
            cls = self.objc_class.get()
            if not cls:
                self.log("Enter a class name", K_WARN)
                return
            self.run_command(
                ["dyld", "objc", "class", path, "--class", cls],
                operation="dyld", start_text="%s: %s" % (start, cls),
            )
        elif key == "swift":
            self.run_command(["dyld", "swift", path], operation="dyld", start_text=start)
        elif key == "disass":
            symbol = self.symbol.get() or "_main"
            self.run_command(
                ["dyld", "disass", path, "--symbol", symbol],
                operation="dyld", start_text="%s: %s" % (start, symbol),
            )
        elif key == "symaddr":
            symbol = self.symbol.get()
            if not symbol:
                self.log("Enter a symbol name", K_WARN)
                return
            self.run_command(
                ["dyld", "symaddr", path, "--name", symbol],
                operation="dyld", start_text="%s: %s" % (start, symbol),
            )
        elif key == "str":
            term = self.search_str.get()
            if not term:
                self.log("Enter a search string", K_WARN)
                return
            self.run_command(
                ["dyld", "str", path, "--search", term],
                operation="dyld", start_text="%s: %s" % (start, term),
            )
        elif key == "image":
            self.run_command(["dyld", "image", path], operation="dyld", start_text=start)
        elif key == "imports":
            dylib = self.dylib.get()
            if not dylib:
                self.log("Enter a dylib name", K_WARN)
                return
            self.run_command(
                ["dyld", "imports", dylib, path],
                operation="dyld", start_text="%s: %s" % (start, dylib),
            )