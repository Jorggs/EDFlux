"""The cockpit tile: a 6-cell grid on the Flux top bar with live game data.

Data comes from Status.json (fuel, cargo, legal state, credits, on-foot readings ...) and
Elite's journal (tank/cargo capacity, current system, jumps left on the route).

Polymath only lets an API tile be placed when it's created, so the slot is chosen in
EDFlux's tray menu. EDFlux remembers the tile's ID and only creates it again if it has
disappeared from Polymath's top bar (mosaic.json) or the slot changes.
"""

import json
import logging
import re

from . import bridge, polymath
from .paths import STATUS_FILE

log = logging.getLogger(__name__)

JOURNAL_DIR = STATUS_FILE.parent
UPDATE_SECONDS = 1.0
TILE_TITLE = "EDFlux"


# ---------------------------------------------------------------- journal

class Journal:
    """Follows the newest Journal.*.log and keeps the few facts the tile needs."""

    def __init__(self):
        self.file = None
        self.pos = 0
        self.facts = {}

    def poll(self):
        try:
            files = sorted(JOURNAL_DIR.glob("Journal.*.log"), key=lambda p: p.stat().st_mtime)
        except OSError:
            return
        if not files:
            return
        if files[-1] != self.file:
            self.file, self.pos = files[-1], 0
        try:
            with open(self.file, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self.pos)
                while True:
                    line = f.readline()
                    if not line or not line.endswith("\n"):     # stop at a half-written line
                        break
                    self.pos = f.tell()
                    try:
                        self.event(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass

    def event(self, e):
        ev, f = e.get("event"), self.facts
        if ev == "Loadout":
            f["fuel_cap"] = (e.get("FuelCapacity") or {}).get("Main")
            f["cargo_cap"] = e.get("CargoCapacity")
        elif ev in ("Location", "FSDJump", "CarrierJump"):
            f["system"] = e.get("StarSystem")
            f["body"] = e.get("Body")
            if ev == "FSDJump" and f.get("jumps") == 1:     # arrived at the end of the route
                f["jumps"], f["next"] = None, None
        elif ev in ("ApproachBody", "Touchdown", "SupercruiseExit"):
            f["body"] = e.get("Body") or f.get("body")
        elif ev == "FSDTarget":
            f["jumps"] = e.get("RemainingJumpsInRoute")
            f["next"] = e.get("Name")
        elif ev == "NavRouteClear":
            f["jumps"], f["next"] = None, None


# ---------------------------------------------------------------- formatting

def _credits(v):
    if v is None:
        return "-", ""
    for div, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"{v / div:.1f}", unit
    return str(int(v)), "cr"


def _words(s):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s or "-")


def _fit(name, n=14):
    """Shorten by dropping leading words, so 'Col 285 Sector RF-B b15-2' -> 'RF-B b15-2'."""
    name = name or "-"
    words = name.split()
    while len(" ".join(words)) > n and len(words) > 1:
        words.pop(0)
    return " ".join(words)[-n:]


def _rel_body(body, system):
    """Body name without the system prefix: 'Col 285 Sector RF-B b15-2 A 1' -> 'A 1'."""
    if not body:
        return ""
    if system and body.startswith(system):
        return body[len(system):].strip() or "star"
    return body


def _cell(title, value, unit="", sub=""):
    return {"title": title, "value": str(value), "unit": unit, "subTitle": sub}


def cells(st, facts, mode):
    """grid1..grid6 for the current mode."""
    st = st or {}
    fuel = (st.get("Fuel") or {}).get("FuelMain")
    cap = facts.get("fuel_cap")
    bal_v, bal_u = _credits(st.get("Balance"))
    legal = _words(st.get("LegalState"))
    if mode == "onfoot":
        temp = st.get("Temperature")
        weapon = st.get("SelectedWeapon_Localised") or _words((st.get("SelectedWeapon") or "-").strip("$;"))
        return {
            "grid1": _cell("OXYGEN", f"{st['Oxygen'] * 100:.0f}" if "Oxygen" in st else "-", "%"),
            "grid2": _cell("HEALTH", f"{st['Health'] * 100:.0f}" if "Health" in st else "-", "%"),
            "grid3": _cell("TEMP", f"{temp:.0f}" if temp is not None else "-", "K"),
            "grid4": _cell("GRAVITY", f"{st['Gravity']:.2f}" if "Gravity" in st else "-", "g"),
            "grid5": _cell("WEAPON", weapon[:12]),
            "grid6": _cell("CREDITS", bal_v, bal_u),
        }
    fuel_cell = _cell("FUEL", f"{fuel:.1f}" if fuel is not None else "-", "t",
                      f"{fuel / cap * 100:.0f}% of {cap:.0f}t" if fuel is not None and cap and mode != "srv" else "")
    cargo = st.get("Cargo")
    cargo_cell = _cell("CARGO", f"{cargo:.0f}" if cargo is not None else "-", "t",
                       f"of {facts['cargo_cap']}t" if facts.get("cargo_cap") and mode != "srv" else "")
    if mode == "srv":
        alt = st.get("Altitude")
        return {
            "grid1": fuel_cell, "grid2": cargo_cell,
            "grid3": _cell("LEGAL", legal),
            "grid4": _cell("BODY", _fit(_rel_body(st.get("BodyName") or facts.get("body"), facts.get("system")))),
            "grid5": _cell("HEADING", st.get("Heading", "-"), "deg",
                           f"alt {alt:.0f} m" if alt is not None else ""),
            "grid6": _cell("CREDITS", bal_v, bal_u),
        }
    jumps = facts.get("jumps")
    return {
        "grid1": fuel_cell, "grid2": cargo_cell,
        "grid3": _cell("LEGAL", legal),
        "grid4": _cell("SYSTEM", _fit(facts.get("system")), "",
                       _fit(_rel_body(st.get("BodyName") or facts.get("body"), facts.get("system")), 18)),
        "grid5": _cell("ROUTE", jumps if jumps else "-", "jumps" if jumps else "",
                       f"next {facts['next']}"[:18] if jumps and facts.get("next") else "no route"),
        "grid6": _cell("CREDITS", bal_v, bal_u),
    }


# ---------------------------------------------------------------- the tile

def _tile_in_slot(tile_id, slot):
    """True if Polymath's top bar still has our tile in that slot."""
    try:
        m = json.loads((polymath.config_dir() / "mosaic.json").read_text(encoding="utf-8"))
        confs = m.get("tileConfigs", [])
        return 0 <= slot < len(confs) and confs[slot].get("id") == tile_id
    except (polymath.PolymathError, OSError, ValueError):
        return True            # can't tell - assume it's there rather than stacking new ones


def run(stop, app):
    """Thread: keep the tile up to date while a slot is chosen (app.state['tile_slot'])."""
    journal = Journal()
    api = None
    last_sent = None
    while not stop.is_set():
        slot = app.state.get("tile_slot")
        if slot is None or app.rebuilding.is_set():
            api, last_sent = None, None
            stop.wait(2)
            continue
        try:
            if api is None:
                api = polymath.Api()
                api.ensure_key()
            journal.poll()
            st = bridge.read_status()
            data = cells(st, journal.facts, bridge.mode_from_status(st) or "ship")

            tid = app.state.get("tile_id")
            if not tid or app.state.get("tile_id_slot") != slot or not _tile_in_slot(tid, slot):
                status, reply = api.call("POST", "/config/addGenericTile",
                                         body={"title": TILE_TITLE, "type": 2, "index": slot, "gridConfig": 1,
                                               "color": "Orange", **data})
                if status != 200:
                    raise polymath.PolymathError(f"creating the tile failed ({status}): {reply}")
                tid = reply.get("message") if isinstance(reply, dict) else str(reply)
                app.state.update(tile_id=tid, tile_id_slot=slot)
                app.save()
                log.info("created cockpit tile %s in slot %d", tid, slot + 1)
                last_sent = data

            if data != last_sent:
                status, reply = api.call("PUT", "/config/updateGenericTile", body={"id": tid, **data})
                if status == 200:
                    last_sent = data
                else:
                    log.info("tile update refused (%s): %s - will recreate", status, reply)
                    app.state.pop("tile_id", None)
            stop.wait(UPDATE_SECONDS)
        except (polymath.PolymathError, OSError, ValueError, KeyError) as e:
            log.debug("cockpit tile: %s", e)
            api, last_sent = None, None
            stop.wait(5)
        except Exception:                                   # noqa: BLE001
            log.exception("cockpit tile")
            api, last_sent = None, None
            stop.wait(10)
