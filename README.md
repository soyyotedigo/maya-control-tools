# maya-control-tools

Maya tool for creating, replacing and managing rig control shapes (NURBS curves) with a PySide2/PySide6 UI.

![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Maya](https://img.shields.io/badge/Maya-2022%2B-orange)
![UI](https://img.shields.io/badge/UI-PySide2%20%7C%20PySide6-green)

---

## Why it matters

Riggers and animators spend hours creating or tweaking control curves by hand, and replacing a control the traditional way breaks its animation connections and pivots. ControlMe replaces this manual workflow with a browsable shape library, in-place replacement that preserves connections, and a persistent SQLite store for custom shapes — so a rigger can ship consistent controls across a show without losing work.

---

## Quick demo

### 1) Create / apply controls

![ControlMe demo - create/apply](docs/screenshots/control.gif)

- You can save multiple versions of the same control with different colors to the database, then replace existing controls in your scene while preserving their behavior and connections—without breaking anything. The database is fully exportable.

### 2) Replace existing controls

![ControlMe demo - replace](docs/screenshots/replace.gif)

- You can extract controls from existing geometry, change their colors, duplicate them, delete them, and replace existing scene controls with library shapes — all without breaking animation or connections.

### 3) Extract, Combine & Join shapes

<!-- TODO: Add GIF showing:
  - Select mesh edges → Extract as custom shape
  - Combine multiple curves into one control
  - Inline expand/collapse sub-shapes
-->

- **Extract** shapes from mesh edges or existing curves and save to your library. **Combine** multiple curves into one multi-curve control, with inline expand/collapse in both panels. **Join** touching curves into continuous shapes, either within a combined control or across separate shapes.

### 4) Mirror with auto-detection

<!-- TODO: Add GIF showing:
  - Select control with L/R name match
  - Mirror button → automatic detection of opposite side
  - Shape mirrored or flipped accordingly
-->

- **Mirror** across X/Y/Z axes — automatically detects `L`/`R` counterparts and mirrors between them, or flips in place if no match exists.

## What it does

- **Browse** a library of 13 built-in NURBS primitives — circle, square, triangle, arrow, double arrow, cross, cube, diamond, locator, four arrow, three arrow, octahedron, and cone — with live search and QPainter-rendered previews
- **Apply** a shape to any selected node in one click
- **Replace** the shape on an existing control **without losing its connections, pivot, or position** — the hard part of rigging pipeline work
- **Extract shapes** from existing geometry (mesh edges, NURBS surface isoparms or existing curves) and save them as custom controls to your library
- **Combine** multiple curves into one control (multi-curve shapes), with inline expand/collapse in both panels
- **Join** touching curves into one continuous curve — across separate shapes, a single combined shape, or a combined control's sub-shapes; linear wireframes (even branching ones like a sphere captured per edge) are walked into a single curve without changing the silhouette
- **Quick edits** on controls already in the scene (Control Settings): **Size** ×0.8 / ×1.25 and **Match size**; **Rot 90°** per axis (− / +); one-click **Color** presets (right-click one to change it), a free picker and **By side** (L red, R blue, centre yellow); curve **Width** 1–5; **Copy shape** from the last-selected control onto the others (names, attributes, connections, colour and pivot are kept)
- **Fine adjust** (folded behind a chevron): the Scale / Move / Rotate sliders below
- **Scale** a control's CVs with a live slider or manual %, gated per object-space axis (X/Y/Z), with an optional **Scale from center** mode that pivots on the control's own centroid instead of its transform pivot
- **Move** a control's CVs along one object-space axis with a live slider or an exact distance, so a shape can be nudged off its joint without touching the transform, its pivot, or anything driving it
- **Center on pivot** brings a shape back onto its control's pivot; **Pivot to shape** does the opposite, moving the pivot onto the shape's centre without moving anything on screen
- **Rotate** a control's CVs by any angle around one object-space axis with a live slider or an exact angle in degrees, around its pivot or, with **Rotate from center**, its own centroid -- the transform and its pivot stay put
- **Mirror** a control across X / Y / Z — onto its opposite-side counterpart when an `L`/`R` name match exists (rebuilding the shape when the two sides differ), otherwise flipping its own CVs in place
- **Create** merges per-edge curves automatically: a whole mesh (e.g. a sphere) or a control made of one curve per edge is saved to the library as the fewest continuous curves (an Euler-trail walk over the welded CVs) — a 116-shape control becomes 1, and the scene control is left untouched
- **Create** also takes a NURBS surface: its isoparms (the wireframe Maya draws on it), or only the isoparms you selected, merged into as few curves as possible -- a whole sphere becomes one
- **Library Undo/Redo** (Edit menu, or Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z with the library list or grid focused): Join, Combine, Duplicate, Rename, Delete, colours, sub-shape edits, reorder and imports can be taken back, up to 30 steps
- **Remove** shapes from a node, or **duplicate** a library shape
- **Set color** via RGB override on the shape node (including per-curve colors on combined shapes)
- **Save custom shapes** from your scene into a local SQLite library that persists between sessions
- **Snapshot** every NURBS control in the scene — or just the current selection — to a JSON file and restore the shapes/colors/pivots later, in place
- **Toggle panel visibility** (Search / Preview / Settings) via View menu, and **Expand All / Collapse All** for bulk sub-shape management
- **Configurable Settings** for sub-shape inline-expand limits and other preferences

---

## Requirements

- Maya 2022 or newer (Python 3)
- PySide2 or PySide6 — bundled with Maya, no install needed
- **Zero pip installs** — uses only Maya's bundled Python (`PySide`, `sqlite3`, `maya.cmds`, `maya.api.OpenMaya`) and the standard library. Safe for locked studio pipelines.

---

## Installation

There is one install location: the version-independent
`~/Documents/maya/modules/` (or `~/maya/modules/` on macOS/Linux), so the
tool loads in **every** Maya version. Both entry points below install to
this same place — the only difference is whether you run one from inside
Maya or the other from a terminal. Any leftover per-Maya-version install
from an older ControlMe release is cleaned up along the way.

### Option A — Drag and drop (recommended, no Python required)

1. Download or clone this repo anywhere on your machine
2. Open Maya
3. Drag `install_control_me.py` into the Maya viewport
4. An install wizard opens: it lists everything that will change or be
   deleted before touching disk — click **Confirm & Install**
5. Watch the progress page copy the files, then read the result summary —
   the **ControlMe** shelf button is already on your shelf, no restart needed

If an existing `ControlMe.mod` in the target folder was written by a
different application, the wizard refuses outright — there is no confirm
option for that case, since overwriting a `.mod` you don't own is never
safe.

**To uninstall**, drag `install_control_me.py` in again — the same wizard
shows an **Uninstall** button whenever there is something installed
(current or a legacy per-version leftover). It asks for confirmation, then
removes the module, the shelf button, and any legacy `userSetup.py` line;
your shape library and logs are never touched. There is no separate
uninstaller file to drag in.

---

### Option B — Command line

Requires Python to be available in your terminal (separate from Maya). This
path is non-interactive — text output only, no Qt.

```bash
python install_control_me.py                       # install (global, all Maya versions)
python install_control_me.py --modules-dir PATH    # a studio share, instead of your own Maya dir
python install_control_me.py --list                # what is installed, everywhere
python install_control_me.py --dry-run             # rehearse, write nothing
python install_control_me.py --purge               # also remove leftover per-version installs
python install_control_me.py --uninstall           # remove the module (non-interactive)
python install_control_me.py --activate VERSION    # point .mod at an already-installed version
```

**`--modules-dir PATH`** is the studio answer: install once onto a share
that `MAYA_MODULE_PATH` points at, and every artist gets it without anyone
installing anything. It needs no Maya, so it runs from a provisioning script.

`--list`, `--uninstall` and `--activate` all sweep both the global modules
dir and any legacy per-Maya-version ones, purely for visibility and cleanup
— a fresh install never targets a per-version folder itself.

---

## Usage

Once installed, click the **ControlMe** button on the Maya shelf.

To launch manually from the Script Editor (Python tab), when ControlMe is
already installed as a module — the `.mod` file has put it on `sys.path`:

```python
from control_me.launcher import reload
print(reload())
```

Re-run this at any time to hot-reload code changes — no Maya restart
needed. Maya keeps Script Editor tabs between sessions, so this gets pasted
once and stays there.

---

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for what changed in each release.
