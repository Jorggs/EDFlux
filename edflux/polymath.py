"""Talking to Flux Polymath: its files, its local API and WebSocket, and its process."""

import base64
import glob
import json
import logging
import os
import platform
import socket
import ssl
import struct
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from .paths import DATA_DIR

log = logging.getLogger(__name__)

APP_NAME = "EDFlux"
KEY_FILE = DATA_DIR / "api_key.txt"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0       # CREATE_NO_WINDOW for helper processes


class PolymathError(Exception):
    pass


# ---------------------------------------------------------------- files

def package_dir():
    lad = os.environ.get("LOCALAPPDATA") or os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local")
    pk = sorted(glob.glob(os.path.join(glob.escape(lad), "Packages", "FluxGroup.FluxPolymath_*")))
    return Path(pk[0]) if pk else None


def config_dir():
    """Polymath's config folder (shortcuts.json, icons.json ...)."""
    home = Path.home()
    cands = []
    if platform.system() == "Windows":
        pkg = package_dir()
        if pkg:
            cands.append(pkg / "LocalState" / "flux" / "config")
        cands.append(home / "Documents" / "flux" / "config")
    elif platform.system() == "Darwin":
        cands.append(home / "Library" / "Application Support" / "flux" / "config")
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        cands.append((Path(xdg) if xdg and os.path.isabs(xdg) else home / ".local" / "share") / "flux" / "config")
    for c in cands:
        if (c / "keys.json").is_file() or (c / "shortcuts.json").is_file():
            return c
    raise PolymathError("Polymath's config folder wasn't found - is Polymath installed?")


def api_config():
    f = config_dir() / "keys.json"
    try:
        cfg = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PolymathError(f"can't read {f.name}: {e}")
    if cfg.get("apiActive") is not True:
        raise PolymathError("the Polymath API is switched off - turn it on in Polymath's settings")
    return cfg


def cert_file(cfg):
    loc = cfg.get("publicKeyLocation")
    cands = []
    if loc:
        cands.append(Path(loc))
        appdata, pkg = os.environ.get("APPDATA"), package_dir()
        prefix = os.path.join(appdata, "") if appdata else None
        if prefix and pkg and os.path.normcase(loc).startswith(os.path.normcase(prefix)):
            cands.append(pkg / "LocalCache" / "Roaming" / loc[len(prefix):])
    if os.environ.get("APPDATA"):
        cands.append(Path(os.environ["APPDATA"]) / "com.fluxkeyboard" / "polymath" / "tls")
    for c in cands:
        pem = c if c.suffix == ".pem" else c / "cert.pem"
        if pem.is_file():
            return pem
    raise PolymathError("Polymath's TLS certificate wasn't found")


# ---------------------------------------------------------------- process

def _tasklist(image):
    if os.name != "nt":
        return False
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
                         capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    return image.lower() in out.lower()


def is_running():
    return _tasklist("polymath.exe")


def elite_running():
    return _tasklist("EliteDangerous64.exe")


def close(timeout=15):
    """Ask Polymath to quit, then force it if it hasn't after `timeout` seconds."""
    if not is_running():
        return
    log.info("closing Polymath")
    subprocess.run(["taskkill", "/IM", "polymath.exe"], capture_output=True, creationflags=NO_WINDOW)
    end = time.time() + timeout
    while time.time() < end:
        if not is_running():
            return
        time.sleep(0.5)
    log.info("Polymath still running - forcing it closed")
    subprocess.run(["taskkill", "/F", "/IM", "polymath.exe"], capture_output=True, creationflags=NO_WINDOW)
    time.sleep(2)
    if is_running():
        raise PolymathError("couldn't close Polymath")


def start():
    """Start Polymath (a Microsoft Store app, so it's launched through its app ID)."""
    if os.name != "nt" or is_running():
        return
    app_id = None
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-StartApps | Where-Object { $_.AppID -like 'FluxGroup.FluxPolymath*' } | Select-Object -First 1).AppID"],
            capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout.strip()
        app_id = out or None
    except Exception as e:                      # noqa: BLE001
        log.warning("Get-StartApps failed: %s", e)
    if not app_id and package_dir():
        app_id = package_dir().name + "!App"          # the Packages folder is named after the family name
    if not app_id:
        raise PolymathError("couldn't find Polymath's app ID to start it")
    log.info("starting Polymath (%s)", app_id)
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], creationflags=NO_WINDOW)


# ---------------------------------------------------------------- HTTP API

class Api:
    def __init__(self):
        cfg = api_config()
        self.port = cfg.get("openPort")
        self.cert = cert_file(cfg)
        self.ctx = ssl.create_default_context(cafile=str(self.cert))
        self.key = KEY_FILE.read_text().strip() if KEY_FILE.is_file() else None

    def call(self, method, path, body=None, timeout=10):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"https://localhost:{self.port}/v1{path}", data=data, method=method)
        req.add_header("User-Agent", APP_NAME)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.key:
            req.add_header("Authorization", f"Bearer {self.key}")
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=timeout) as r:
                raw = r.read().decode("utf-8")
                return r.status, (json.loads(raw) if raw.strip().startswith(("{", "[")) else raw)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def ensure_key(self):
        """Use the saved API key, or register (Polymath asks the user to approve once)."""
        if self.key:
            status, _ = self.call("GET", "/authentication/check")
            if status == 200:
                return
            log.info("saved API key rejected (%s) - registering again", status)
            self.key = None
        log.info("registering with Polymath - approve the prompt in Polymath")
        status, body = self.call("POST", "/authentication/register", body={}, timeout=120)
        if status != 200:
            raise PolymathError(f"registration refused ({status})")
        self.key = body["message"] if isinstance(body, dict) else str(body).strip()
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_text(self.key)

    def save_to_keyboard(self):
        status, body = self.call("POST", "/config/save", body={}, timeout=60)
        if status != 200:
            raise PolymathError(f"save to keyboard failed ({status}): {body}")


def wait_for_api(timeout=90):
    """Wait until Polymath's API answers; returns an Api."""
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            api = Api()
            status, _ = api.call("GET", "/docs", timeout=5)
            if status == 200:
                return api
        except (PolymathError, OSError) as e:
            last = e
        time.sleep(2)
    raise PolymathError(f"Polymath's API didn't come up ({last})")


# ---------------------------------------------------------------- WebSocket

class MiniWS:
    """Just enough WebSocket client for Polymath's /configChange stream (text frames)."""

    def __init__(self, api, timeout=15):
        raw = socket.create_connection(("localhost", api.port), timeout=timeout)
        self.s = api.ctx.wrap_socket(raw, server_hostname="localhost")
        nonce = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET /v1/configChange HTTP/1.1\r\nHost: localhost:{api.port}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n"
               f"User-Agent: {APP_NAME}\r\nAuthorization: Bearer {api.key}\r\n\r\n")
        self.s.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(1024)
            if not chunk:
                break
            head += chunk
        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
        if " 101" not in status:
            raise ConnectionError(f"WebSocket refused: {status}")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket closed by Polymath")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        hdr = bytes([0x80 | opcode])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def request(self, route, message=None):
        msg = {"route": route}
        if message is not None:
            msg["message"] = message
        self._frame(0x1, json.dumps(msg).encode())
        while True:
            b1, b2 = self._read(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x9:
                self._frame(0xA, data)
            elif op == 0x8:
                raise ConnectionError("WebSocket closed by Polymath")
            elif op in (0x0, 0x1, 0x2):
                text = data.decode("utf-8", "replace")
                try:
                    return json.loads(text)
                except ValueError:
                    return {"message": text}

    def close(self):
        try:
            self._frame(0x8, b"")
            self.s.close()
        except OSError:
            pass
