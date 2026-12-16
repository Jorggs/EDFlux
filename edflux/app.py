"""EDFlux: keeps the Flux keyboard's shortcuts in step with Elite Dangerous.

    EDFlux.exe              tray app (normal use)
    EDFlux.exe --console    same, but logging to the console, no tray icon
    EDFlux.exe --rebuild    rebuild the shortcut set now, then carry on
    EDFlux.exe --restore    put back the last backup of Polymath's files, then exit
"""

import argparse
import hashlib
import json
import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from . import binds, bridge, catalog, cockpit, polymath, shortcuts
from .paths import BACKUP_DIR, DATA_DIR, LOG_FILE, STATE_FILE

__version__ = "0.3.0"
log = logging.getLogger("edflux")
WATCH_SECONDS = 30


def catalog_version():
    h = hashlib.sha256(repr(catalog.ACTIONS).encode())
    for f in sorted(shortcuts.ICON_DIR.glob("*.svg")):
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:16]


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1), encoding="utf-8")


class EDFlux:
    def __init__(self, notify=lambda title, msg: None):
        self.notify = notify
        self.state = load_state()
        self.state.setdefault("tile_slot", 3)           # cockpit tile in slot 4; None = off
        self.stop = threading.Event()
        self.rebuilding = threading.Event()
        self.lock = threading.Lock()
        self.status_text = "Starting"
        self.on_status = lambda text: None
        self.pending_reason = None

    def save(self):
        save_state(self.state)

    def set_tile_slot(self, slot):
        self.state["tile_slot"] = slot
        self.save()
        log.info("cockpit tile: %s", f"slot {slot + 1}" if slot is not None else "off")

    # ------------------------------------------------------------ status
    def set_status(self, text):
        if self.rebuilding.is_set():
            text = "Updating keyboard shortcuts"
        self.status_text = text
        self.on_status(text)

    # ------------------------------------------------------------ rebuild
    def binds_file(self):
        return binds.active_binds_file(override=self.state.get("binds_override"))

    def set_binds_override(self, path):
        """None = follow Elite's active preset; otherwise always use this file."""
        self.state["binds_override"] = str(path) if path else None
        self.save()
        log.info("bindings file: %s", path or "automatic (Elite's active preset)")
        f = self.binds_file()
        if f:
            self.rebuild(f"bindings file set to {f.name}")

    def needs_rebuild(self):
        """Reason the shortcut set should be rebuilt, or None."""
        f = self.binds_file()
        if not f:
            return None
        h = binds.file_hash(f)
        if h == self.state.get("failed_hash"):      # already failed on exactly this file - wait for a change
            return None
        if self.state.get("binds_file") != str(f):
            return f"bindings file is {f.name}"
        if self.state.get("binds_hash") != h:
            return f"{f.name} has changed"
        if self.state.get("catalog") != catalog_version():
            return "EDFlux has been updated"
        try:
            sc = json.loads((polymath.config_dir() / "shortcuts.json").read_text(encoding="utf-8"))
            if shortcuts.SET_NAME not in sc:
                return "the EDFlux shortcut set is missing"
        except (polymath.PolymathError, OSError, ValueError):
            pass
        return None

    def rebuild(self, reason="requested", force=False):
        """Close Polymath, write the shortcut set, restart Polymath and save to the keyboard."""
        with self.lock:
            f = self.binds_file()
            if not f:
                self.notify("EDFlux", "Couldn't find your Elite Dangerous bindings file.")
                log.error("no .binds file found in %s", binds.BINDINGS_DIR)
                return False
            if polymath.elite_running() and not force:
                if self.pending_reason != reason:
                    log.info("rebuild needed (%s) - waiting until Elite is closed", reason)
                    self.notify("EDFlux", f"Shortcuts need updating ({reason}). "
                                          "This happens when you quit Elite, or use Rebuild in the menu.")
                self.pending_reason = reason
                return False
            log.info("rebuilding shortcuts: %s (bindings: %s)", reason, f)
            # read and check everything BEFORE touching Polymath, so a bad file can't leave it closed
            h = binds.file_hash(f)
            try:
                bound = binds.read_binds(f)
                if not shortcuts.build(bound)[0]:
                    raise ValueError("no usable keyboard bindings in it")
                cfg = polymath.config_dir()
            except Exception as e:                      # noqa: BLE001
                log.error("can't use %s: %s", f, e)
                self.state["failed_hash"] = h
                save_state(self.state)
                self.notify("EDFlux - shortcuts not updated", f"Couldn't read {f.name}: {e}")
                return False
            self.rebuilding.set()
            self.set_status("Updating keyboard shortcuts")
            was_running = polymath.is_running()
            try:
                polymath.close()
                ids, report = shortcuts.install(cfg, bound, self.state.get("managed_ids", []))
                self.state.pop("failed_hash", None)
                self.state.update(binds_file=str(f), binds_hash=h, catalog=catalog_version(),
                                  managed_ids=ids, last_rebuild=time.strftime("%Y-%m-%d %H:%M:%S"))
                save_state(self.state)
                polymath.start()
                api = polymath.wait_for_api()
                api.ensure_key()
                api.save_to_keyboard()
                self.pending_reason = None
                msg = f"{report['added']} shortcuts from {f.name}."
                if not report["profile"]:
                    msg += " Attach the 'EDFlux' shortcut set to your Elite profile in Polymath."
                self.notify("Keyboard shortcuts updated", msg)
                return True
            except Exception as e:                      # noqa: BLE001
                log.exception("rebuild failed")
                self.state["failed_hash"] = h           # don't retry until the bindings change
                save_state(self.state)
                self.notify("EDFlux - update failed", f"{e}. Your previous setup is backed up.")
                if was_running and not polymath.is_running():
                    try:
                        polymath.start()
                    except Exception:                   # noqa: BLE001
                        pass
                return False
            finally:
                self.rebuilding.clear()
                self.set_status("Waiting for Polymath")

    def restore_backup(self):
        with self.lock:
            self.rebuilding.set()
            try:
                polymath.close()
                src = shortcuts.restore(polymath.config_dir())
                self.state.pop("binds_hash", None)          # so the next start rebuilds if wanted
                save_state(self.state)
                polymath.start()
                self.notify("EDFlux", f"Restored Polymath's files from the backup of {src.name}.")
            except Exception as e:                          # noqa: BLE001
                log.exception("restore failed")
                self.notify("EDFlux - restore failed", str(e))
            finally:
                self.rebuilding.clear()

    # ------------------------------------------------------------ background work
    def watcher(self, then=None):
        first = True
        while not self.stop.is_set():
            try:
                reason = self.needs_rebuild()
                if reason:
                    self.rebuild(reason)
            except Exception:                               # noqa: BLE001
                log.exception("watcher")
            if first and then:                              # start switching only after the first check,
                then()                                      # so Polymath isn't asked to approve twice
            first = False
            self.stop.wait(WATCH_SECONDS)

    def start_threads(self):
        def start_bridge():
            threading.Thread(target=bridge.run, name="bridge", daemon=True,
                             args=(self.stop, self.set_status, self.rebuilding.is_set)).start()
            threading.Thread(target=cockpit.run, name="cockpit", daemon=True, args=(self.stop, self)).start()
        threading.Thread(target=self.watcher, args=(start_bridge,), name="watcher", daemon=True).start()


# ---------------------------------------------------------------- Windows start-up

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "EDFlux")
            return True
    except (ImportError, OSError):
        return False


def set_autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "EDFlux", 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(k, "EDFlux")
            except OSError:
                pass


# ---------------------------------------------------------------- tray

def tray_image(active):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    colour = (255, 122, 0, 255) if active else (150, 150, 150, 255)
    d.rounded_rectangle((4, 14, 60, 50), radius=8, outline=colour, width=5)
    for x in (16, 28, 40):
        d.rectangle((x, 24, x + 7, 31), fill=colour)
    d.rectangle((18, 37, 46, 42), fill=colour)
    return im


def run_tray(app, rebuild_first):
    import pystray

    def open_path(p):
        if p.suffix:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch(exist_ok=True)
        else:
            p.mkdir(parents=True, exist_ok=True)
        os.startfile(str(p))                                # noqa: S606 (Windows only)

    icon = pystray.Icon("EDFlux", tray_image(False), "EDFlux")

    def notify(title, msg):
        try:
            icon.notify(msg, title)
        except Exception:                                   # noqa: BLE001
            pass
        log.info("%s: %s", title, msg)

    def on_status(text):
        icon.title = f"EDFlux - {text}"[:127]
        icon.icon = tray_image(text.startswith("Connected"))
        icon.update_menu()

    app.notify, app.on_status = notify, on_status

    def bg(fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def browse():
        """File picker for a .binds file kept somewhere else."""
        try:
            import tkinter
            from tkinter import filedialog
            root = tkinter.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askopenfilename(
                title="Choose an Elite Dangerous bindings file",
                initialdir=str(binds.BINDINGS_DIR) if binds.BINDINGS_DIR.is_dir() else None,
                filetypes=[("Elite bindings", "*.binds"), ("All files", "*.*")])
            root.destroy()
        except Exception:                                   # noqa: BLE001
            log.exception("file picker")
            return
        if path:
            app.set_binds_override(path)

    def binds_menu():
        """Built each time the menu opens, so new .binds files show up."""
        override = app.state.get("binds_override")
        auto = binds.active_binds_file()
        items = [
            pystray.MenuItem(f"Automatic - Elite's active preset ({auto.name if auto else 'not found'})",
                             lambda: bg(app.set_binds_override, None), radio=True,
                             checked=lambda _: not app.state.get("binds_override")),
            pystray.Menu.SEPARATOR,
        ]
        files = binds.all_binds_files()
        if override and not any(str(f) == override for f in files):
            files.append(binds.Path(override))
        for f in files:
            items.append(pystray.MenuItem(
                f.name, (lambda f: lambda: bg(app.set_binds_override, f))(f), radio=True,
                checked=(lambda f: lambda _: app.state.get("binds_override") == str(f))(f)))
        items += [pystray.Menu.SEPARATOR, pystray.MenuItem("Browse...", lambda: bg(browse))]
        return items

    menu = pystray.Menu(
        pystray.MenuItem(lambda _: app.status_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Rebuild keyboard shortcuts now", lambda: bg(app.rebuild, "requested from the menu", True)),
        pystray.MenuItem("Bindings file", pystray.Menu(binds_menu)),
        pystray.MenuItem("Cockpit tile", pystray.Menu(
            pystray.MenuItem("Off", lambda: app.set_tile_slot(None), radio=True,
                             checked=lambda _: app.state.get("tile_slot") is None),
            *[pystray.MenuItem(f"Slot {n + 1}", (lambda n: lambda: app.set_tile_slot(n))(n), radio=True,
                               checked=(lambda n: lambda _: app.state.get("tile_slot") == n)(n))
              for n in range(4)],
        )),
        pystray.MenuItem("Open log", lambda: open_path(LOG_FILE)),
        pystray.MenuItem("Open backups folder", lambda: open_path(BACKUP_DIR)),
        pystray.MenuItem("Restore last backup", lambda: bg(app.restore_backup)),
        pystray.MenuItem("Start with Windows", lambda: set_autostart(not autostart_enabled()),
                         checked=lambda _: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(f"Quit EDFlux {__version__}", lambda: (app.stop.set(), icon.stop())),
    )
    icon.menu = menu

    def setup(ic):
        ic.visible = True
        if rebuild_first:
            bg(app.rebuild, "requested on start-up", True)
        app.start_threads()

    icon.run(setup=setup)


# ---------------------------------------------------------------- main

def setup_logging(console):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if console:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")


def main(argv=None):
    if sys.stdout is None:                      # windowed .exe has no console
        sys.stdout = sys.stderr = open(os.devnull, "w")
    ap = argparse.ArgumentParser(prog="EDFlux")
    ap.add_argument("--console", action="store_true", help="no tray icon; log to the console")
    ap.add_argument("--rebuild", action="store_true", help="rebuild the shortcut set on start")
    ap.add_argument("--restore", action="store_true", help="restore the last backup and exit")
    a = ap.parse_args(argv)
    setup_logging(a.console or a.restore)
    log.info("EDFlux %s starting", __version__)

    if a.restore:
        EDFlux(lambda t, m: print(f"{t}: {m}")).restore_backup()
        return

    if a.console:
        app = EDFlux(lambda t, m: log.info("%s: %s", t, m))
        app.on_status = lambda text: None
        if a.rebuild:
            app.rebuild("requested on start-up", force=True)
        app.start_threads()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            app.stop.set()
        return

    run_tray(EDFlux(), a.rebuild)


if __name__ == "__main__":
    main()
