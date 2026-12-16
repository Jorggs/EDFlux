"""Building the EDFlux shortcut set and writing it into Polymath's config files.

Polymath must be closed while this writes, or it will overwrite the files from memory.
Every shortcut and icon gets an ID derived from its Elite action / icon name, so a rebuild
updates entries in place (profiles stay attached, icons aren't duplicated). Shortcuts the
user added to the EDFlux set by hand are kept.
"""

import json
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from . import catalog, keys
from .paths import BACKUP_DIR

log = logging.getLogger(__name__)

SET_NAME = "EDFlux"
OLD_TEST_SETS = ("EDFluxTest",)
ELITE_EXE = "EliteDangerous64.exe"
NS = uuid.UUID("6f1d2b1e-5c4a-4e8b-9a77-ed0f1e5ed0f1")
ICON_DIR = Path(__file__).resolve().parent / "icons"


def icon_id(name):
    return uuid.uuid5(NS, f"icon:{name}").hex


def shortcut_id(action, context):
    return str(uuid.uuid5(NS, f"shortcut:{action}:{context}"))


def _entry(sid, context, label, key, mods, icon):
    kc, hid, vk, text = keys.lookup(key)
    hidflags = {f: False for f in ("lctrl", "lshift", "lalt", "lmeta", "rctrl", "rshift", "ralt", "rmeta")}
    combo = {"WIN_CTRL": False, "WIN_SHIFT": False, "WIN_ALT": False, "WIN_WINKEY": False}
    for m in mods:
        hid_flag, win_flag = keys.MODIFIERS[m]
        hidflags[hid_flag] = True
        combo[win_flag] = True
    e = {"id": sid}
    if icon:
        e.update(iconId=icon_id(icon), iconFilename=f"{icon_id(icon)}.svg")
    e.update({
        "applicationContext": context,
        "collectionName": None,
        "isSvg": bool(icon),
        "builtInIcon": False,
        "shortcutKey": {
            "win_us_key1_constant": vk,
            "HidKeyCode": {**hidflags, "keycode": hid, "type": 0},
            "win_us_key1": text,
            "mac_us_key1_constant": None,
            "mac_us_key1": None,
            "keyCode": kc,
        },
        "shortcutLabel": label,
        "keyCombo": {**combo, "WIN_US_KEY1_CONSTANT": True,
                     "MAC_CMD": False, "MAC_CTRL": False, "MAC_SHIFT": False, "MAC_OPT": False,
                     "MAC_FN": False, "MAC_US_KEY1_CONSTANT": False},
    })
    return e


def build(bound):
    """Shortcut entries for {action: (key, mods)}; returns (entries, icon names used, report)."""
    entries, icons, taken = [], set(), set()
    report = {"added": 0, "unbound": [], "clashes": []}
    for action, contexts, label, icon in catalog.ACTIONS:
        b = bound.get(action)
        if not b:
            if action not in report["unbound"]:
                report["unbound"].append(action)
            continue
        key, mods = b
        for ctx in contexts:
            slot = (ctx, key, tuple(sorted(keys.MODIFIERS[m][1] for m in mods)))
            if slot in taken:
                report["clashes"].append(f"{ctx}: {action}")
                continue
            taken.add(slot)
            entries.append(_entry(shortcut_id(action, ctx), ctx, label, key, mods, icon))
            if icon:
                icons.add(icon)
            report["added"] += 1
    return entries, icons, report


# ---------------------------------------------------------------- files

def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write(path, data):
    path = Path(path)
    tmp = path.with_suffix(".edflux.tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def backup(cfg):
    dest = BACKUP_DIR / datetime.now().strftime("%Y%m%d-%H%M%S")
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("shortcuts.json", "icons.json", "profiles.json"):
        if (cfg / name).is_file():
            shutil.copy2(cfg / name, dest / name)
    shutil.copytree(cfg / "icons", dest / "icons", dirs_exist_ok=True)
    log.info("backed up Polymath config to %s", dest)
    return dest


def latest_backup():
    if not BACKUP_DIR.is_dir():
        return None
    dirs = sorted(p for p in BACKUP_DIR.iterdir() if p.is_dir())
    return dirs[-1] if dirs else None


def restore(cfg, src=None):
    src = src or latest_backup()
    if not src:
        raise FileNotFoundError("no backup to restore")
    for name in ("shortcuts.json", "icons.json", "profiles.json"):
        if (src / name).is_file():
            shutil.copy2(src / name, cfg / name)
    for f in (cfg / "icons").iterdir():
        if not (src / "icons" / f.name).exists():
            f.unlink()
    log.info("restored Polymath config from %s", src)
    return src


def install(cfg, bound, previous_ids=()):
    """Write icons + the EDFlux shortcut set (+ link Elite's profile). Polymath must be closed.

    `bound` is binds.read_binds(...) output. Returns (managed shortcut ids, report).
    """
    entries, used_icons, report = build(bound)
    if not entries:
        raise ValueError("no usable keyboard bindings found")
    backup(cfg)

    # icons
    icons = _read(cfg / "icons.json")
    known = {i.get("id") for i in icons.get("icons", [])}
    (cfg / "icons").mkdir(exist_ok=True)
    for name in sorted(used_icons):
        iid = icon_id(name)
        shutil.copyfile(ICON_DIR / f"{name}.svg", cfg / "icons" / f"{iid}.svg")
        if iid not in known:
            icons.setdefault("icons", []).append({"id": iid, "filename": f"{iid}.svg", "isSvg": True, "subfolder": "icons"})
    _write(cfg / "icons.json", icons)

    # shortcut set - keep entries the user added by hand
    sc = _read(cfg / "shortcuts.json")
    managed = {e["id"] for e in entries} | set(previous_ids) | {
        shortcut_id(a, c) for a, ctxs, _, _ in catalog.ACTIONS for c in ctxs}
    old = sc.get(SET_NAME, {})
    old_entries = list(old.get("snapshot", [])) + list(old.get("deltas", {}).values())
    user_entries = [e for e in old_entries if e.get("id") not in managed]
    seen = set()
    user_entries = [e for e in user_entries if not (e["id"] in seen or seen.add(e["id"]))]
    for t in OLD_TEST_SETS:
        sc.pop(t, None)
    sc[SET_NAME] = {"snapshot": entries + user_entries}
    _write(cfg / "shortcuts.json", sc)
    report["kept_user"] = len(user_entries)

    # point the profile linked to Elite at the EDFlux set
    report["profile"] = None
    pf_path = cfg / "profiles.json"
    if pf_path.is_file():
        pf = _read(pf_path)
        for p in pf.get("customProfiles", []):
            apps = [a.get("process", "").lower() for a in p.get("associatedApps", [])]
            if (p.get("associatedProcess") or "").lower() == ELITE_EXE.lower() or ELITE_EXE.lower() in apps:
                if p.get("selectedShortcutApplication") != SET_NAME:
                    p["selectedShortcutApplication"] = SET_NAME
                    _write(pf_path, pf)
                report["profile"] = p.get("name")
                break

    log.info("wrote %d shortcuts (%d icons); kept %d of yours; %d actions unbound; %d key clashes skipped; profile: %s",
             len(entries), len(used_icons), len(user_entries), len(report["unbound"]), len(report["clashes"]),
             report["profile"])
    return sorted(e["id"] for e in entries), report
