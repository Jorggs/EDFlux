"""Switches the keyboard's shortcut context to match what you're doing in Elite."""

import json
import logging
import socket
import time

from . import polymath
from .catalog import FIGHTER, ONFOOT, SHIP, SRV
from .paths import STATUS_FILE

log = logging.getLogger(__name__)

MODE_CONTEXT = {"ship": SHIP, "fighter": FIGHTER, "srv": SRV, "onfoot": ONFOOT, "taxi": SHIP}
SETTLE_SECONDS = 0.6
POLL_SECONDS = 0.25
RESYNC_SECONDS = 5

IN_MAIN_SHIP, IN_FIGHTER, IN_SRV = 1 << 24, 1 << 25, 1 << 26
ON_FOOT, IN_TAXI = 1 << 0, 1 << 1          # Flags2


def read_status():
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def mode_from_status(st):
    if not st:
        return None
    flags, flags2 = st.get("Flags", 0), st.get("Flags2", 0)
    if flags2 & IN_TAXI:
        return "taxi"
    if flags2 & ON_FOOT:
        return "onfoot"
    if flags & IN_SRV:
        return "srv"
    if flags & IN_FIGHTER:
        return "fighter"
    if flags & IN_MAIN_SHIP:
        return "ship"
    return None


def run(stop, status=lambda text: None, paused=lambda: False):
    """Main loop. `stop` is a threading.Event; `status(text)` reports state to the tray."""
    ws = None
    wanted = candidate = None
    since = last_sync = 0.0
    last_problem = None
    status("Waiting for Polymath")
    while not stop.is_set():
        try:
            if paused():                       # a rebuild is closing/restarting Polymath
                if ws:
                    ws.close()
                    ws = None
                stop.wait(1)
                continue
            if ws is None:
                api = polymath.Api()
                status_code, _ = api.call("GET", "/docs", timeout=5)
                if status_code != 200:
                    raise ConnectionError(f"API answered {status_code}")
                api.ensure_key()
                ws = polymath.MiniWS(api)
                log.info("connected to Polymath")
                status(f"Connected - {wanted or 'waiting for Elite'}")
                last_sync = 0.0

            mode = mode_from_status(read_status())
            now = time.monotonic()
            if mode != candidate:
                candidate, since = mode, now
            elif mode and now - since >= SETTLE_SECONDS:
                ctx = MODE_CONTEXT.get(mode)
                if ctx and ctx != wanted:
                    wanted = ctx
                    log.info("game mode %s -> context %s", mode, ctx)
                    last_sync = 0.0

            if wanted and now - last_sync >= RESYNC_SECONDS:
                last_sync = now
                cur = ws.request("currentContext")
                if cur.get("message") != wanted:
                    res = ws.request("changeContext", wanted)
                    if res.get("code") == 200:
                        log.info("keyboard -> %s", wanted)
                        status(f"Connected - {wanted}")
                        last_problem = None
                    else:
                        problem = res.get("message")
                        if problem != last_problem:
                            log.info("not switched (%s): %s", res.get("code"), problem)
                            last_problem = problem
            stop.wait(POLL_SECONDS)

        except (polymath.PolymathError, ConnectionError, OSError, socket.timeout, ValueError) as e:
            if ws:
                ws.close()
                ws = None
            msg = str(e)
            if msg != last_problem:
                log.info("Polymath not reachable: %s", msg)
                last_problem = msg
            status("Waiting for Polymath")
            stop.wait(5)
    if ws:
        ws.close()
