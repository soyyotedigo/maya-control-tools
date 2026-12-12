# maya-control-tools

Maya tool for creating, replacing and managing rig control shapes (NURBS curves) with a PySide2/PySide6 UI.

[![Test Suite](https://github.com/soyyotedigo/maya-control-tools/actions/workflows/test-maya-versions.yml/badge.svg)](https://github.com/soyyotedigo/maya-control-tools/actions/workflows/test-maya-versions.yml)
![Python](https://img.shields.io/badge/python-3.7%2B-blue)
![Maya](https://img.shields.io/badge/Maya-2022%2B-orange)
![UI](https://img.shields.io/badge/UI-PySide2%20%7C%20PySide6-green)
![Aztek](https://img.shields.io/badge/Aztek-2.2529-purple)

---

## Why it matters

Riggers and animators spend hours creating or tweaking control curves by hand, and replacing a control the traditional way breaks its animation connections and pivots. ControlMe replaces this manual workflow with a browsable shape library, in-place replacement that preserves connections, and a persistent SQLite store for custom shapes — so a rigger can ship consistent controls across a show without losing work.

---

## Quick demo

Recorded in Maya 2027 on a simple FK robot rig built for these demos.

### Replace a control, keep the rig

![Replace: the wrist controls become cubes, and the rig still drives them](docs/screenshots/demo-01-replace.gif)

Select controls and double-click a library shape. Only the curves change:
names, connections, pivots, colours and animation stay, so the rig keeps
working.

### Create a control from mesh edges

![Create: an edge loop on the torso becomes a control and a new library shape](docs/screenshots/demo-02-create-from-edges.gif)

Pick an edge loop (or faces, vertices, a whole mesh, NURBS isoparms or
curves) and click **Create**. You get a control that hugs the body, and the
shape is saved to your library.

### Mirror to the other side

![Mirror: the left control is reshaped, and Mirror gives the right one the same shape, mirrored](docs/screenshots/demo-04-mirror.gif)

Reshape one side and click **Mirror**. ControlMe finds the opposite control
from the `L`/`R` side tokens in its name and gives it the same shape,
mirrored; with no counterpart it flips the shape in place.

### Combine shapes into one control

![Combine: a circle and a four-way arrow become one multi-curve shape on the hips control](docs/screenshots/demo-09-combine.gif)

Select library shapes and **Combine** them into one multi-curve shape.
**Join** welds touching curves into one continuous curve.

<details>
<summary><b>More demos</b>: create from a surface, colour, size and rotate,
fine adjust, copy shape, scene snapshots</summary>

### Create from a NURBS surface

![Create from a NURBS sphere](docs/screenshots/demo-03-create-from-surface.gif)

A surface becomes as few curves as possible: a whole sphere is one curve.

### Colour and curve width

![Colour presets, By side and curve width](docs/screenshots/demo-05-color.gif)

One-click colour presets, **By side** (left red, right blue, the centre
keeps its colour) and curve width 1-5.

### Size and Rot 90°

![Size x1.25 and Rot 90 on the head control](docs/screenshots/demo-06-size-rotate.gif)

Only the CVs change: the transform, its pivot and its animation are never
touched.

### Fine adjust

![Scale, Move and Rotate bars on the body control](docs/screenshots/demo-07-fine-adjust.gif)

Scale, Move and Rotate a control's shape live, per axis, with the bars or
exact values.

### Copy shape

![Copy one control's shape onto both arm chains](docs/screenshots/demo-08-copy-shape.gif)

Get one control right, select the others and that one last, and click
**Copy shape**. Names, colours, pivots and keys stay.

### Scene snapshots

![Save and load every control's shape and colour](docs/screenshots/demo-10-snapshot.gif)

**File > Save Scene Controls** writes every control's shape and colour to a
file; **Load Scene Controls** puts them back, in place.

</details>

## What it does

- **Browse** a library of 13 built-in NURBS primitives — circle, square, triangle, arrow, double arrow, cross, cube, diamond, locator, four arrow, three arrow, octahedron, and cone — with live search and QPainter-rendered previews
- **Apply** a shape to any selected node in one click
- **Replace** the shape on an existing control **without losing its connections, pivot, or position** — the hard part of rigging pipeline work. What the rig hangs on the curves (an IK/FK switch's visibility, custom attributes) stays, even when the new shape has more or fewer curves. With fewer, an extra curve the rig runs on is kept, hidden, instead of deleted; a control whose curve is itself part of the rig (deformed, or a blendShape target) is skipped and listed in the Script Editor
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
- **Library Undo/Redo** (Edit menu, or Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z with the library list or grid focused): Join, Combine, Duplicate, Rename, Delete, colours, sub-shape edits, reorder and imports can be taken back, up to 30 steps. If a script or another Maya changed the library in the meantime, Undo refuses with a message rather than erase that change, and the undo history starts over
- **Remove** shapes from a node, or **duplicate** a library shape
- **Set color** via RGB override on the shape node (including per-curve colors on combined shapes)
- **Save custom shapes** from your scene into a local SQLite library that persists between sessions
- **Snapshot** every NURBS control in the scene — or just the current selection — to a JSON file and restore the shapes/colors/pivots later, in place
- **Toggle panel visibility** (Search / Preview / Settings) via View menu, and **Expand All / Collapse All** for bulk sub-shape management
- **Preview rotation memory**: the rotatable preview reopens each shape at the camera angle you last left it at
- **Configurable Settings** for sub-shape inline-expand limits and other preferences
- Size, Rotate, Scale, Move and Center on pivot **grey out** when the Maya selection has no curve to act on

---

## Requirements

- Maya 2022 or newer (Python 3), or Aztek 2025 (a Maya-based application)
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

A Maya-based application with its own user folder, such as Aztek
(`~/Documents/aztek/`), gets ControlMe in *its* `modules` folder when you
drag the installer into it: the installer asks the running application
where it reads modules from.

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

## Scripting

Everything a pipeline step needs is in `control_me.api`. None of it needs
the window open, so it runs the same in a `mayapy` batch as in the Script
Editor:

```python
import maya.cmds as cmds
import control_me.api as cm

cm.create("circle")                  # -> 'Circle_CTRL', at the origin
cmds.select("arm_L_ctl", "arm_R_ctl")
cm.replace("cube")                   # -> 2, connections kept
cm.save_snapshot("controls.json")    # every control's shapes, colors and pivot
```

See [docs/scripting-api.md](docs/scripting-api.md) for every function,
including sharing the library as JSON and restoring a rig's controls after a
rebuild.

---

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for what changed in each release.
