# `control_me.api` — scripting ControlMe

The public, stable surface of ControlMe: ask what's in the library, share
it, build with it, and save or restore a rig's controls.

**Needs no window open.** The library lives in SQLite and every operation
acts on the current Maya selection, so this runs the same in an interactive
session as in a `mayapy` batch, as a pipeline step.

```python
import maya.cmds as cmds
import control_me.api as cm

cm.shapes()                       # ['circle', 'square', 'cube', ...]

cm.create('circle')               # -> 'Circle_CTRL', at the world origin

cmds.select('arm_L_ctl', 'arm_R_ctl')
cm.replace('cube')                # -> 2
cm.color((1.0, 0.0, 0.0))         # -> 2
```

## Reference

### Asking — don't need Maya

| Function | Returns |
|---|---|
| `shapes()` | The list of library names, in panel order. These are the keys `create` and `replace` accept. |
| `shape(name)` | The full record: CV data, `label`, color. `None` if it doesn't exist. |

**Names** are the keys; `shape(name)['label']` is the name the panel
displays. They don't always match.

### Sharing the library — don't need Maya

| Function | What it does | Returns |
|---|---|---|
| `export_shapes(path, names=None)` | Writes library shapes to a JSON file; `names` defaults to the whole library. A name with no shape is left out. | The names written. |
| `import_shapes(path)` | Adds the shapes from a file written by `export_shapes`. A shape with the same name is overwritten (its groups, color and grid position are not kept). | An `ImportShapesResult`. |

`ImportShapesResult` has three lists: `imported` (names saved, in file
order), `replaced` (the subset that overwrote an existing shape) and
`skipped` (`(name, reason)` pairs; a record with no name is `"#<index>"`).

**A bad record is skipped, not raised** — check `skipped` in unattended
code:

```python
result = cm.import_shapes('studio_shapes.json')
for name, reason in result.skipped:
    print(f'skipped {name}: {reason}')
```

Each record is checked in full before it is saved, so it is either imported
whole or skipped. A file that is not JSON, or not a list of shapes, raises
`ValueError`; a database failure raises too, because that is not a problem
with the file.

### Building — require Maya

| Function | What it does | Returns |
|---|---|---|
| `create(name)` | Creates a control from the library, at the origin, normalized to one unit and centered. Applies the library's color if the shape carries one. | The new transform's name, or `None`. |
| `replace(name, rename=False, recolor=True)` | Changes the curve shape of every selected transform. Preserves size, offset and orientation — it's a shape swap, not a rebuild. The whole batch is a single undo chunk. | How many transforms were replaced. |
| `mirror(axis='x')` | Mirrors each selected control across the world axis. If a counterpart exists by name (L↔R), the shape mirrors onto it; otherwise the control's own CVs are flipped. A deformed counterpart (skin, cluster) with a different curve structure is skipped rather than rebuilt, because the rebuild would disconnect its deformer. | `(mirrored, flipped, skipped)` |
| `color(rgb)` | Color override on the selection. `rgb` is three 0-1 floats. | How many were recolored. |
| `reset_color()` | Removes the override, reverting to the default layer/draw color. | How many were reset. |

### Scene snapshots — require Maya

| Function | What it does |
|---|---|
| `save_snapshot(path)` | Writes every curve control in the scene to JSON: shape, color override and pivot. |
| `save_selected_snapshot(path)` | Same as `save_snapshot`, but only for the current selection — each shape of a combined control keeps its own color. |
| `load_snapshot(path)` | Restores them. Matches by UUID, then full path, then short name — a name is user data that changes if someone renames it; a UUID is identity. Controls from the file with no match are reported, not created. |

Unlike `replace`, restoring a snapshot **normalizes nothing** — no scale
match, no flat-axis rotate, no re-center. It recovers literally what was
there, which is what makes it useful around a rig rebuild.

**The transform's TRS is deliberately not part of the snapshot.** The
transform belongs to the rig: constraints, animation and hierarchy drive it,
so a snapshot that wrote positions back would fight the rig on every load.
CVs are saved in object space, so the shape comes back exactly as drawn,
wherever the control is now.

**The pivot is saved** (format v4): `rotatePivot`, `scalePivot` and their
compensating `rotatePivotTranslate` / `scalePivotTranslate`, restored all
together so nothing moves on screen. A pivot attribute that is locked or
connected is left alone. Files saved before v4 have no pivot and leave it
untouched on load.

### Component snapshots — require Maya

For a rig build that owns a known set of controls. You name the controls; the
selection and the rest of the scene are never touched.

| Function | What it does |
|---|---|
| `save_controls_snapshot(path, controls)` | Writes those controls to the file. Entries already in the file for other controls are kept. |
| `load_controls_snapshot(path, controls, allow_rebuild=False)` | Restores those controls from the file, matched by exact name only: no UUID or namespace fallback. |

```python
cm.save_controls_snapshot('controls.json', ['|rig|C_tail_ctl'])
cm.load_controls_snapshot('controls.json', ['|rig|C_tail_ctl'], allow_rebuild=True)
```

As with scene snapshots, every curve, each curve's color and the pivot come
back; TRS, hierarchy and animation stay with the rig. A control the file has
no entry for is left as it is, and an entry for a control outside `controls`
is never restored.

**Errors raise.** A malformed file, a topology mismatch or a name collision is
found before anything changes. An unexpected Maya failure while writing can
leave part of the restore done, so Undo it. A control whose curves have a
different structure is rebuilt only with `allow_rebuild=True`, and never when
the shape is connected or protected.

## An unknown name is a no-op, not an error

`shape` and `create` return `None`, `replace` returns `0`. Nothing raises
and nothing gets built.

This is consistent with `ShapeService`, which this sits on top of, so
whoever already handles one's `None` handles both. **The cost lands on
unattended code:** a batch that builds nothing because of a typo looks
identical to a batch that worked. Check the return value there:

```python
for name in ('circle', 'cube', 'circl'):   # the third one is the typo
    node = cm.create(name)
    if node is None:
        raise RuntimeError(f'no shape called {name!r}; have: {cm.shapes()}')
```

`replace` returning `0` covers two cases — nothing selected and a
nonexistent shape. If a script needs to tell them apart, ask with `shape()`
first.

## What's deliberately left out

Editing the library (renaming, deleting, reordering, duplicating, combining)
and moving loose CVs (rotate, scale, drag sessions) are **not** here. Those
are gestures, not pipeline steps: it's what the panel does well, and leaving
them out keeps this surface small enough to hand to someone — or an LLM —
who's never seen the code.

`ControlPresenter` has quite a few more methods, but they're internal: they
carry UI state (in-flight drag sessions, CV snapshots, selection-sync
guards), their names follow the interface and change when the interface
does. Nothing here changes like that.
