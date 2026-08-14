import customtkinter as ctk
from .base import BaseTab
from ..widgets import FilePicker
from ..ipsw_log import K_WARN

_OP_START = {
    "info": "Reading Mach-O binary info",
    "disass": "Disassembling binary",
    "search": "Searching strings in binary",
    "a2s": "Resolving address to symbol",
    "ent": "Reading entitlements",
    "sign": "Verifying code signature",
}


class MachoTab(BaseTab):
    title = "Mach-O Binary"

    def __init__(self, master, app, **kwargs):
        super().__init__(master, app, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        form = ctk.CTkFrame(self)
        form.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        form.grid_columnconfigure(1, weight=1)

        self.binary = FilePicker(
            form,
            "Mach-O binary",
            filetypes=[("Binary", "*"), ("All files", "*.*")],
        )
        self.binary.grid(row=0, column=0, columnspan=2, sticky="ew", padx=4, pady=4)

        ctk.CTkLabel(form, text="Symbol").grid(row=1, column=0, padx=8, pady=6, sticky="w")
        self.symbol = ctk.CTkEntry(form, placeholder_text="e.g. _main")
        self.symbol.grid(row=1, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(form, text="Search string").grid(row=2, column=0, padx=8, pady=6, sticky="w")
        self.search_str = ctk.CTkEntry(form, placeholder_text="e.g. password")
        self.search_str.grid(row=2, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(form, text="Address").grid(row=3, column=0, padx=8, pady=6, sticky="w")
        self.address = ctk.CTkEntry(form, placeholder_text="e.g. 0x100003f8 (for a2s / dump)")
        self.address.grid(row=3, column=1, padx=8, pady=6, sticky="ew")

        actions = ctk.CTkFrame(self)
        actions.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        for i, (label, key) in enumerate(
            [
                ("Info", "info"),
                ("Disassemble", "disass"),
                ("Search strings", "search"),
                ("Symbol lookup", "a2s"),
                ("Entitlements", "ent"),
                ("Code sign", "sign"),
            ]
        ):
            btn = ctk.CTkButton(actions, text=label, width=120, command=lambda k=key: self.action(k))
            btn.grid(row=i // 4, column=i % 4, padx=6, pady=6, sticky="w")

        self.build_terminal()

    def _path(self):
        path = self.binary.get()
        if not path:
            self.log("Select a Mach-O binary first", K_WARN)
            return None
        return path

    def action(self, key):
        path = self._path()
        if not path:
            return

        start = _OP_START.get(key, "Running %s" % key)
        if key == "info":
            self.run_command(["macho", "info", path], operation="macho", start_text=start)
        elif key == "disass":
            symbol = self.symbol.get()
            args = ["macho", "disass", path]
            if symbol:
                args += ["--symbol", symbol]
            else:
                args += ["--entry"]
            self.run_command(args, operation="macho", start_text="%s: %s" % (start, symbol or "entry"))
        elif key == "search":
            term = self.search_str.get()
            if not term:
                self.log("Enter a search string", K_WARN)
                return
            self.run_command(
                ["macho", "search", path, "--string", term],
                operation="macho", start_text="%s: %s" % (start, term),
            )
        elif key == "a2s":
            addr = self.address.get()
            if not addr:
                self.log("Enter an address", K_WARN)
                return
            self.run_command(
                ["macho", "a2s", path, addr],
                operation="macho", start_text="%s: %s" % (start, addr),
            )
        elif key == "ent":
            self.run_command(["ent", "-a", path], operation="macho", start_text=start)
        elif key == "sign":
            self.run_command(["macho", "sign", path], operation="macho", start_text=start)