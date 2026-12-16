# EDFlux

Keeps a [Flux keyboard](https://fluxkeyboard.com) in step with Elite Dangerous.

- **Builds the shortcut set from your bindings.** It reads the `.binds` file Elite is using,
  turns each useful keyboard binding into a Polymath shortcut, with a label, an icon, its
  modifier, and the right context (Ship, SRV, OnFoot, Fighter), and writes it into Polymath as
  the **EDFlux** shortcut set.
- **Switches the keyboard as you play.** It watches Elite's `Status.json` and tells Polymath
  which context to show when you board your ship, deploy the SRV, launch a fighter or
  disembark.
- **Follows binding changes.** When the bindings file changes, the set is rebuilt. If Elite is
  running at the time, that waits until you quit.

## Install

1. Download **EDFlux.exe** from the [latest release](../../releases/tag/latest).
2. In Polymath, turn the API on (Settings). Allow context switching without prompts if offered.
3. Run `EDFlux.exe`. An icon appears in the system tray. The first time:
   - Polymath asks you to approve "EDFlux". Accept it.
   - EDFlux closes Polymath for a moment, writes the shortcut set, reopens Polymath and saves to
     the keyboard.
   - The Polymath profile linked to `EliteDangerous64.exe` is pointed at the EDFlux set. If you
     don't have one, create a profile for Elite and pick **EDFlux** as its shortcut set.
4. Right-click the tray icon and tick **Start with Windows** if you want it always running.

## Cockpit tile

A six-cell grid on the keyboard's top bar, updated live (about once a second, only when
something changes). The cells follow the game mode:

| | Ship / Fighter | SRV | On foot |
|---|---|---|---|
| 1 | Fuel (t, % of tank) | Fuel | Oxygen % |
| 2 | Cargo (t of capacity) | Cargo | Health % |
| 3 | Legal state | Legal state | Temperature (K) |
| 4 | System / body | Body | Gravity (g) |
| 5 | Jumps left on route | Heading / altitude | Selected weapon |
| 6 | Credits | Credits | Credits |

Polymath only lets an API tile be placed when it's created, so choose the slot in the tray menu
(**Cockpit tile → Slot 1–4**, left to right; default slot 4). Creating it replaces whatever module was in
that slot. **Off** stops updates, but the tile stays until you change that slot in Polymath's
Modules tab.

## Tray menu

| Item | What it does |
|---|---|
| Bindings file | **Automatic** follows the preset Elite is using; or pick any `.binds` file in Elite's Bindings folder, or **Browse...** for one elsewhere |
| Cockpit tile | Off, or the top-bar slot for the tile |
| Rebuild keyboard shortcuts now | Rebuild straight away (also while Elite is running) |
| Open log | `%LOCALAPPDATA%\EDFlux\edflux.log` |
| Open backups folder | A copy of Polymath's files is taken before every rebuild |
| Restore last backup | Puts back the files from before the last rebuild |
| Start with Windows | On/off |

## How it works

- Polymath's own `addIcon` API crashes Polymath, and a `.flux` import rejects icons it didn't
  create. So EDFlux writes `icons.json`, the `icons\` folder and `shortcuts.json` directly while
  Polymath is closed. Polymath accepts icons registered that way.
- Every shortcut and icon has a fixed ID derived from its Elite action, so rebuilds update in
  place. Shortcuts you add to the EDFlux set by hand in Polymath are kept.
- Bindings with two or more modifiers (e.g. Left Alt + Right Ctrl + A, as used by voice packs)
  and keys the Flux doesn't have (numpad, Num Lock) are skipped. Plain keys are preferred over
  single-modifier combos.
- Context switching uses Polymath's `/configChange` WebSocket.

## Customising

Which actions appear, their labels, icons and contexts are listed in
[`edflux/catalog.py`](edflux/catalog.py). Icons are in [`edflux/icons`](edflux/icons) (white SVG,
256×256, so Polymath can recolour them). Changing either triggers a rebuild the next time the new
version runs.

## Command line

```
EDFlux.exe --console    run without the tray icon, logging to the console
EDFlux.exe --rebuild    rebuild on start
EDFlux.exe --restore    restore the last backup of Polymath's files and exit
```

Each push to `main` builds a new `EDFlux.exe` via GitHub Actions and publishes it as the
`latest` release.
