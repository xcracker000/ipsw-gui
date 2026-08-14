# ipsw GUI

A desktop GUI wrapper for [blacktop/ipsw](https://github.com/blacktop/ipsw) - the iOS/macOS Research Swiss Army Knife.

Built with Python + CustomTkinter. It runs the `ipsw` CLI in the background and streams its output into a live terminal panel.

## Features

- **Download IPSW** - `ipsw download ipsw` with device / version / build filters, remote kernel & dyld extraction, and a built-in device list fetcher with live filtering
- **Extract IPSW** - kernelcache, dyld_shared_cache, DeviceTree, SEP, iBoot, SPTM/TXM, SystemVersion extraction
- **dyld_shared_cache** - info, dylib extract, ObjC/Swift class dump, disassemble, symaddr, string search, images, imports
- **Mach-O Binary** - info, disassemble, string search, symbol lookup, entitlements, code sign
- **Device (idev)** - list devices, syslog, apps, process list, AFC file list, battery diagnostics, screenshot, crash logs, pcap

## Install

```bash
pip install -r requirements.txt
```

You also need the `ipsw` binary on your PATH:

```bash
# Windows (scoop)
scoop bucket add blacktop https://github.com/blacktop/scoop-bucket.git
scoop install blacktop/ipsw
```

Or download a release from https://github.com/blacktop/ipsw/releases and point the GUI to it via **Settings**.

## Run

```bash
python run.py
```

If `ipsw` is not on PATH, use **Settings** (top-right) to browse to the `ipsw.exe` binary. The path is saved in `~/.ipsw-gui/config.json`.

## Project layout

```
run.py                  entry point
ipsw_gui/
  app.py                main window, tabs, settings
  backend.py            ipsw CLI subprocess wrapper (sync + async streaming)
  widgets.py            terminal box + file picker widgets
  tabs/
    download_tab.py     IPSW download UI
    extract_tab.py      IPSW extract UI
    dyld_tab.py         dyld_shared_cache UI
    macho_tab.py        Mach-O binary UI
    idev_tab.py         USB device UI
```
