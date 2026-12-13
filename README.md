# maya-control-tools

Maya tool for creating, replacing and managing rig control shapes (NURBS curves) with a PySide2/PySide6 UI.

[![Test Suite](https://github.com/soyyotedigo/maya-control-tools/actions/workflows/test-maya-versions.yml/badge.svg)](https://github.com/soyyotedigo/maya-control-tools/actions/workflows/test-maya-versions.yml)
![Python](https://img.shields.io/badge/python-3.7%2B-blue)
![Maya](https://img.shields.io/badge/Maya-2022%2B-orange)
![UI](https://img.shields.io/badge/UI-PySide2%20%7C%20PySide6-green)
![Aztek](https://img.shields.io/badge/Aztek-2.2529-purple)

Change a control's shape without breaking the rig, turn any mesh or NURBS
surface into a new control, and keep every shape in a library that follows
you from scene to scene.

## Demo

### Replace, resize, colour

![Replace: both hands become cubes, are resized and coloured, and the rig still drives them](docs/screenshots/demo-basics.webp)

Select controls and double-click a library shape. Only the curves change:
names, connections, pivots, colours and animation stay. Resize and rotate
with the sliders, colour with one click.

### Create from any shape

![Create: a gear's outline and a NURBS flower become controls and library shapes](docs/screenshots/demo-create.webp)

An edge loop of a mesh, or a whole NURBS surface, becomes a control and a
new shape in your library.

### The library

![Library: thumbnail size, search, Combine, Sub-shapes, colour and a 3D preview](docs/screenshots/demo-library.webp)

Search, combine shapes into one, open a combined shape's curves, colour
them, and turn the preview in 3D.

Recorded in Maya 2027. The first demo uses the Emma rig © Autodesk, Inc.,
under [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/);
that recording is shared under the same licence.

## Features

- **Replace** a control's shape, keeping what the rig hangs on its curves
  (an IK/FK switch's visibility, custom attributes). An extra curve the rig
  runs on is kept hidden, not deleted; a control whose curve is itself
  deformed is skipped and named in the Script Editor.
- **Create** from mesh edges, faces or a whole mesh, NURBS isoparms or
  curves, merged into as few curves as possible.
- **Library**: 13 built-in shapes, search, a rotatable preview,
  **Combine**, **Join**, per-curve sub-shapes and colours, and Undo/Redo.
- **Control Settings**: Size ×0.8 / ×1.25, Match size, Rot 90° per axis,
  colour presets, **By side**, curve width, **Copy shape**.
- **Fine adjust**: scale, move and rotate a control's CVs live, per axis;
  **Center on pivot** and **Pivot to shape**.
- **Mirror** onto the opposite `L`/`R` control, or in place.
- **Scene snapshots**: save every control's shape and colour to a file and
  load them back.

## Requirements

- Maya 2022 or newer, or Aztek 2025 (a Maya-based application)
- Nothing to install: only Maya's own Python, PySide, `sqlite3` and the
  standard library

## Installation

1. Download or clone this repository
2. Drag `install_control_me.py` into the Maya viewport
3. Click **Confirm & Install**: the **ControlMe** shelf button appears, no
   restart needed

It installs to `~/Documents/maya/modules/` (`~/maya/modules/` on macOS and
Linux), so every Maya version loads it. Drag the installer in again to
**Uninstall**; your shape library is never touched.

From a terminal, `python install_control_me.py` does the same;
`--modules-dir PATH` installs onto a studio share that `MAYA_MODULE_PATH`
points at, and `--help` lists the rest.

## Usage

Click the **ControlMe** shelf button, or from the Script Editor:

```python
from control_me.launcher import reload
print(reload())
```

## Scripting

`control_me.api` works without the window, in the Script Editor or a
`mayapy` batch:

```python
import maya.cmds as cmds
import control_me.api as cm

cm.create("circle")                  # -> 'Circle_CTRL', at the origin
cmds.select("arm_L_ctl", "arm_R_ctl")
cm.replace("cube")                   # -> 2, connections kept
cm.save_snapshot("controls.json")    # every control's shapes, colors and pivot
```

See [docs/scripting-api.md](docs/scripting-api.md) for every function.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
