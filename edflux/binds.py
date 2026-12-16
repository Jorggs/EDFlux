"""Finding and reading Elite Dangerous .binds files."""

import hashlib
import logging
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from . import keys

log = logging.getLogger(__name__)

BINDINGS_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / \
    "Frontier Developments" / "Elite Dangerous" / "Options" / "Bindings"


def _version_key(path):
    nums = re.findall(r"\.(\d+)", path.name)
    return tuple(int(n) for n in nums)


def all_binds_files(folder=BINDINGS_DIR):
    try:
        return sorted(Path(folder).glob("*.binds"), key=lambda p: p.name.lower())
    except OSError:
        return []


def active_binds_file(folder=BINDINGS_DIR, override=None):
    """The .binds file to use: `override` if it exists, else the one Elite is using
    (from StartPreset(.4).start); None if it can't tell."""
    if override and Path(override).is_file():
        return Path(override)
    folder = Path(folder)
    preset = None
    for name in ("StartPreset.4.start", "StartPreset.start"):
        f = folder / name
        if f.is_file():
            lines = [ln.strip() for ln in f.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
            if lines:
                if len(set(lines)) > 1:
                    log.warning("different presets per category %s - using %s", lines, lines[0])
                preset = lines[0]
                break
    candidates = []
    if preset:
        candidates = [p for p in folder.glob("*.binds")
                      if p.name == f"{preset}.binds" or p.name.startswith(f"{preset}.")]
        if not candidates:
            log.warning("preset '%s' has no .binds file in %s (built-in preset?)", preset, folder)
    if not candidates:                      # fall back to the most recently saved file
        candidates = list(folder.glob("*.binds"))
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.stat().st_mtime)
    return max(candidates, key=_version_key)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _keyboard_binding(el):
    """(key, [modifiers]) for a <Primary>/<Secondary> element if it's a usable keyboard bind."""
    if el is None or el.get("Device") != "Keyboard" or not el.get("Key"):
        return None
    mods = [m.get("Key") for m in el.findall("Modifier")]
    if any(m not in keys.MODIFIERS for m in mods):      # e.g. the Menu/Apps key
        return None
    return el.get("Key"), mods


def read_binds(path):
    """{action: (elite_key, [modifiers])} - the best keyboard binding for each action.

    Plain keys beat single-modifier combos; combos with two or more modifiers are skipped
    (those are typically for voice-control software such as HCS VoicePacks).
    """
    root = ET.parse(path).getroot()
    out = {}
    for action in root:
        found = []
        for slot in ("Primary", "Secondary"):
            b = _keyboard_binding(action.find(slot))
            if b and len(b[1]) <= 1 and keys.lookup(b[0]):
                found.append(b)
        if found:
            out[action.tag] = min(found, key=lambda b: len(b[1]))
    return out
