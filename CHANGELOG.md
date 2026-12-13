# Changelog

All notable changes to ControlMe are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
The running version lives in `pyproject.toml`'s `[project]` table, is
mirrored by `control_me.__version__` for the Mayas that ship a Python
without `tomllib`, and is shown in the panel title.

Entries from v1.7.0 onward are reconstructed from the commit history, which
carries the version in every subject line. Work before v1.7.0 predates that
convention and is not itemised here.

## [Unreleased]

### Added

- ControlMe 1.118.0: **File > Import Database** can **Merge**: it adds
  the shapes of the other library that yours does not have yet, matched by
  name, and leaves every shape you already have exactly as it is. The added
  shapes go after yours in the grid, and a message says how many were
  added and how many were already there. **Replace library** is still there
  for swapping the whole library; Merge is the default. Both are one
  Edit > Undo step, and a corrupt or foreign file changes nothing.
- ControlMe 1.115.0: `control_me.api.export_shapes(path, names=None)` and
  `control_me.api.import_shapes(path)` share library shapes through a JSON
  file from a script, no window needed. Import returns an
  `ImportShapesResult` listing what was imported, which names overwrote an
  existing shape, and each skipped record with its reason.

### Fixed

- ControlMe 1.119.2: **By side**, **Width**, the colour presets and every
  size, move and rotate control now work on a rig where two controls share
  a name under different groups (both hands' `leftHand_CTRL`, say). They
  stopped with "More than one object matches name" before.
- ControlMe 1.119.2: a **colour preset** or **By side** on a selection
  that holds a control whose colour the rig owns (its shape in a display
  layer, or the override locked or connected) colours every other control
  and leaves that one as it is, with a warning in the Script Editor. Before,
  the whole click failed and nothing changed colour.
- ControlMe 1.119.0: **Replace** with a shape of fewer curves no longer
  skips a control whose extra curve is only in a set: the curve goes and
  the control stays in the set. An extra curve the rig runs on (another
  node reads it, or it is deformed) is now kept, hidden, instead of the
  whole control being skipped; the Script Editor names it. **Mirror** and
  **Load Scene Controls** do the same.
- ControlMe 1.119.0: **Replace** no longer moves, recolours or renames the
  hidden (intermediate) curves under a control, such as a deformer's
  "Orig" curve; it changed what they fed. It also sizes the new shape from
  the visible curves only.
- ControlMe 1.118.25: the CI workflow also runs the whole test suite in
  Aztek 2.2529, installed from Aztek's own Ubuntu package, next to every
  Maya version.
- ControlMe 1.118.23: the whole test suite also passes on Aztek's own
  Python and on Maya's on Windows; eleven tests used to reach the real
  application there.
- ControlMe 1.118.20: more of ControlMe works in **Aztek**.
  - Dragging a **Fine adjust** bar no longer shows the control's points
    while you drag; the control stays selected as it is.
  - On a rotated control, the **Move** bar moves the shape along the
    control's own axes, **Rot 90°** turns it about the control's pivot, and
    × 0.8 / × 1.25 scale it about the control's scale pivot, as in Maya. In
    Aztek they used to go in another direction or about another point.
  - **Replace** on a rotated control whose shape sits off its centre keeps
    the new shape where the old one was. In Aztek it landed elsewhere.
  - If Aztek drops the panel's link to the scene, which left **Rot 90°**
    and the **Fine adjust** bars greyed out with a control selected, the
    panel restores it as soon as the mouse comes into it.
  - In Maya nothing changes.
- ControlMe 1.118.19: in **Aztek**, an action on a control whose CVs are
  selected applies to that control again. It used to apply to the control
  above it: Replace or a colour on the elbow's CVs changed the upper arm,
  and with no control above, the action did nothing. **Create** from the
  edges of a mesh that sits under a control now makes a control from the
  edges; it used to capture that control instead. And **Create** from
  edges no longer deletes the mesh the edges belong to: Aztek used to
  remove the mesh's geometry along with the history of the new curve, so
  the object was left empty. In Maya nothing changes.
- ControlMe 1.118.18: the CI workflow uses the Node.js 24 releases of its
  GitHub actions (checkout v7, setup-python v7, upload-artifact v7); the v4
  and v5 ones ran on the deprecated Node.js 20.

- ControlMe 1.118.17: more of ControlMe works in **Aztek**.
  - Rebuilding a control from the curves read in the scene could fail
    there.
  - After Rot 90°, the Scale and Move bars, Center on pivot or × 0.8 /
    × 1.25, the control stays selected. Aztek used to leave its CVs
    selected, and the next button then failed.
  - Dropping a shape into the viewport, or any button that edits a
    control, no longer leaves the scene in component selection mode
    (picking CVs instead of controls).
  - **Create** from selected isoparms of a NURBS surface works. Aztek
    did not find them, and said nothing valid was selected.
  - Two curve shapes with the same name, under different controls, no
    longer stop an operation.
  - In Maya nothing changes.

- ControlMe 1.118.16: in **Aztek**, dragging a shape from the library
  into the viewport creates the control again. Aztek draws its viewports
  with its own widget, which ControlMe did not find, so the drop did
  nothing. In Maya nothing changes.

- ControlMe 1.118.15: dragging the installer into **Aztek** (or another
  Maya-based application with its own user folder) now installs ControlMe
  where that application loads tools from, `Documents/aztek/modules`. It
  used to write to `Documents/maya/modules`, which Aztek never reads, so
  the install reported success and ControlMe never appeared. In Maya
  itself nothing changes.

- ControlMe 1.118.15: in **Aztek** the ControlMe panel opens filled.
  Opening it from the shelf showed an empty panel, and reloading it
  emptied it again. When something was shown, it was stuck at 640x480
  in a corner of the panel. ControlMe now waits until Aztek has built
  the panel, and on a reload until the old one is gone, and then fills
  the whole panel.
- ControlMe 1.118.14: the README says ControlMe needs Python 3.7 or newer
  (it said 3.9, but Maya 2022 runs 3.7), and has a Scripting section that
  shows `control_me.api` and links to its reference. The scripting reference
  now documents the component snapshot functions,
  `save_controls_snapshot` and `load_controls_snapshot`. Both READMEs say
  which controls Replace skips.

- ControlMe 1.118.13: **Load** of a controls snapshot and **Mirror** no
  longer break rig controls either. When a control's curve count had
  changed since the save (after a Replace, say), loading rebuilt all of
  its shapes, cutting the IK/FK switch's visibility link and any custom
  attributes on them, and also deleted any other shape under the control,
  such as a mesh. It now restores the saved curves into the control's own
  shapes, as Replace does, and leaves other shapes alone; a deformed
  control whose curves changed is skipped and listed in the Script Editor.
  Mirror onto a control with a different number of curves now gives the
  curves it adds the same links and attributes as the first one, and
  removes surplus curves without deleting the nodes that drove them; it
  skips the control when a curve it would remove feeds the rig.

- ControlMe 1.118.12: **Replace** no longer breaks rig controls. It used
  to delete a control's curves and put new ones in, which cut everything
  the rig had hung on them: an IK/FK switch's visibility link (and the
  reverse node in between), a control box's visibility toggle, custom
  attributes on the shape, the x-ray toggle. Replace now reshapes the
  control's own curves in place, so all of that stays, whatever the curve
  count: going from one curve to four gives the three new ones the same
  links, and going from three to one keeps the first. Controls whose curve
  *is* the rig (deformed by a skinCluster or blendShape, or used as a
  blendShape target such as a blink's closed-lid curve) are skipped and
  listed in the Script Editor instead of being changed. Clearing the
  colour no longer turns off a drawing override that hides the control.
  Still one Edit > Undo step.

- ControlMe 1.118.10: the test suite now runs on every Maya's own Python
  and Qt, not only on a desktop Python with PySide6. CI tests Maya 2022
  to 2027, and runs the whole suite there too, so PySide2 (Maya 2022 to
  2024) is checked on every change. Log checks had passed only on
  pytest 9, which those Mayas cannot install.

- ControlMe 1.118.9: the README explains when Library Undo refuses (the
  library was changed by a script or another Maya), and the architecture
  notes name the real menus (File / Edit / View / Help).
- ControlMe 1.118.8: no change in behavior. The code passes the project's
  lint and type checks again, so the automated test run goes green.
- ControlMe 1.118.7: after **Load Scene Controls**, the Reset (R) buttons
  no longer put back the CVs from before the load. Closing the panel no
  longer writes the whole Python call stack to the log (it is still there
  at debug level).
- ControlMe 1.118.6: the panel opens even when a saved preference is
  broken (a crash mid-write, a hand edit, a value from another version).
  Before, one unreadable value such as the thumbnail size or a slider
  multiplier stopped the window opening at all; now that one preference
  falls back to its default and the log says which. Internally, the simple
  preferences are saved and restored from one shared list, so a new one
  cannot be saved and never read back.
- ControlMe 1.118.5: scripts using `control_me.api` find the built-in
  shapes (`circle`, `arrow`, ...) even if the panel was never opened, for
  example on a fresh install or under mayapy. Before, the library looked
  empty and `cm.create("circle")` quietly built nothing. Built-ins you
  deleted stay deleted.
- ControlMe 1.118.4: **Edit > Undo Library** and **Redo Library** no
  longer erase changes made outside the panel. If a script (through
  `control_me.api`) or another Maya changed the library after your last
  step, Undo now refuses with a message instead of putting the whole
  library back and silently losing that change; the undo history is
  cleared and the grid reloads to show the library as it really is.
- ControlMe 1.118.3: merging a library saved by a newer ControlMe stops
  with a clear message instead of a cryptic error or quietly dropped data,
  and a merge that adds nothing no longer reloads the whole grid.
  Internally, every question dialog is built by one helper, and library
  export lives in the database layer next to import.
- ControlMe 1.118.2: Import Database fixes. Merge no longer brings back
  built-in shapes you deleted, and the shapes it adds keep their groups
  (a group your library lacks is created). Choosing **Replace library**
  asks once more, with a warning and Cancel as the default, before it
  swaps out the whole library.
- ControlMe 1.118.1: the Import Database question closes on Escape like the
  panel's other questions. Internally, staging the imported file now lives
  in the database layer, shared by Merge and Replace.
- ControlMe 1.117.1: renaming a shape in place no longer cuts the name.
  In the grid the edit box was exactly one line of text tall, so its frame
  clipped the text, and it grew to the right only, off-centre. It now has
  room for the text, sits centred under the thumbnail and widens to fit the
  name inside the panel. In the outliner it spans the whole row, over the
  expand arrow when the name needs the room.
- ControlMe 1.115.2: Mirror and Copy shape rebuild a plain control again
  when the two sides have different shapes. 1.115.1 treated any input on
  the curve as a deformer, so a circle made in Maya (which keeps its
  makeNurbCircle history) was skipped. Only a deformer (skin, cluster...)
  or a curve built from other geometry, such as a sticky control made from
  a mesh edge, is protected now.
- ControlMe 1.115.1: **Mirror** and **Copy shape** no longer disconnect a
  deformer. Mirroring onto a skinned or clustered opposite control counted
  the deformer's hidden "Orig" shape as an extra curve, took the rebuild
  path, and cut the deformer from the curve, so the control silently
  stopped deforming. Now only visible curves are compared; when the
  structure matches, the CVs are moved and the deformer stays. When it
  differs, a deformed control is skipped and reported instead of rebuilt.
  Mirror and Copy shape also compare degree, form and knots, not just CV
  counts: a cubic curve mirrored onto a linear one with the same number of
  CVs used to leave it linear. Copy shape now reports skipped controls,
  like Mirror. Snapshot loads use the same structure check.
- ControlMe 1.115.0: importing shapes from JSON no longer drops bad
  records silently. Before, any error in a record was swallowed and the
  caller only saw the names that worked. A record whose CVs are empty or
  not three numbers, or whose color is not three numbers, was even saved.
  Now each record is checked in full before it is saved, a rejected record
  is reported with its reason, and a database failure raises instead of
  passing for a bad record.
- ControlMe 1.114.3: data-integrity fixes from the architecture audit.
  **Import Database** now checks and migrates a copy of the file before
  swapping it in, so a corrupt or foreign file no longer destroys the
  current library. A failed Undo or Redo leaves the history as it was
  instead of dropping the step. **Replace** swaps only the curve shapes of
  a control; a mesh on the same transform is kept. The library's SQLite
  connections are closed after use and foreign keys are enforced, so
  deleting a shape also removes its group memberships. The installer's
  `--dry-run --purge` no longer deletes per-version installs, and
  `install_control_me.py` imports again on Python 3.7/3.8 (Maya 2022).
- ControlMe 1.114.1: message boxes (the Mirror "could not detect" notice,
  Remove confirmation, warnings) no longer open with a wide empty band
  between the icon and the text. A 260 px minimum width in the stylesheet
  also hit Qt's icon label (a 561 px wide box in Maya 2026). The rule is
  gone and Qt sizes the box: a long message wraps on two lines next to its
  icon, a short one stays compact.
- ControlMe 1.113.6: **Create Control** accepts a selected curve or NURBS
  surface SHAPE (an Outliner shape row, or a precise click on the curve) and
  uses its transform. Before, it said nothing was selected.
- ControlMe 1.113.5: a curve shape instanced under several selected controls
  is now transformed once, not once per selected parent. Before, Scale x2
  gave x4, Move and Rotate (slider, buttons and Orient) went twice as far, and
  Scale Together shifted the shared shape off its controls. With Scale
  Together, the first selected control's instance decides where the shape
  sits in the shared centroid.
- ControlMe 1.113.4: the toolbar row no longer opens a few pixels narrower
  than its buttons need. Its minimum width was measured before the panel was
  first shown, and the style applied on show widened the buttons (Maya 2026:
  302 px kept against 397 px needed) with nothing re-measuring until a group
  was toggled. It now re-measures whenever the row's layout changes. Also: CI
  pins PySide6 below 6.12 (6.12.0 aborts Python 3.11 in QPropertyAnimation),
  and `ruff` / `mypy` are clean again. **Maya 2022**: ControlMe loads again.
  Since 1.92.0 a `tuple[...]` type alias in `edge_paths.py` stopped every
  operation from importing on Maya 2022's Python 3.7.
- ControlMe 1.113.1: with **Search bar** and **Shape preview** both switched
  off (Settings > Panel visibility, or View > Panel View), the whole left
  column is hidden and the thumbnail grid takes its width, instead of leaving
  an empty band. Turning either back on brings the column back, also after a
  restart.

### Changed

- ControlMe 1.119.2: a shorter README, with three demos in place of the
  ten: Replace, resize and colour on Autodesk's Emma rig; Create from a
  gear's outline and a NURBS flower; and the library (search, Combine,
  sub-shapes, colour, the 3D preview). Emma is credited under its CC BY-NC-SA
  3.0 licence.
- ControlMe 1.119.1: the repository carries the test suite and runs it
  on every change, in every Maya from 2022 to 2027 and in Aztek 2.2529;
  the README shows its result and an Aztek badge.
- ControlMe 1.118.24: the ten README demo recordings were made again on a
  simple FK robot rig built for them, instead of a third-party character.
- ControlMe 1.118.21: the README shows ControlMe at work in ten short
  recordings: four at the top (Replace, Create from mesh edges, Mirror,
  Combine) and six more under **More demos**. It also says ControlMe runs
  in Aztek 2025.
- ControlMe 1.117.0: **Replace** names the new curve shapes after the
  control: `L_arm_ctlShape` for one curve, `L_arm_ctlShape1`,
  `L_arm_ctlShape2`... for several, following the new name when **Replace
  name** renames the control. They used to keep the library's own names
  (`curveShape1`, `Circle_CTRLShape`).
- ControlMe 1.117.0: **Replace color** on gives the control exactly the
  library's colours: curves without one stay uncoloured, and a colour set
  on the control's transform is cleared (its display type and visibility
  overrides are kept). **Replace color** off keeps the control's own
  colour, or none if it had none; a combined library shape no longer
  brings its per-curve colours along. Colour is only applied to curves, so
  a mesh on the same transform is never recoloured.
- ControlMe 1.116.0: **Replace** with **Replace name** keeps the name of a
  rig control: one with a side token (`L_`, `_R`...), custom attributes or
  outgoing connections. Reported live: it renamed a face rig's
  `L_eyebrow_mid_ctl` to the library label `curve2`, and Mirror could no
  longer find `R_eyebrow_mid_ctl`. The Script Editor says why the name was
  kept. Controls that are not part of a rig are still renamed.
- ControlMe 1.116.0: **Mirror** explains in the Script Editor every control
  it did not mirror onto an opposite one: no side token in the name
  (flipped in place), an opposite name that is not in the scene (flipped in
  place), several controls with the opposite name (skipped, each listed),
  or no curve shapes. A summary line follows each Mirror.

- ControlMe 1.114.2: Settings > Color presets no longer has a **Reset
  presets** button; the box just points at Control Settings, where each of
  the eight presets is changed with a right-click.
- ControlMe 1.114.0: Settings. The Scale and Move multipliers share one
  **Multipliers** box (a row each) instead of two bordered groups titled
  after the tool, and a **Rotate** multiplier joins them: it sets how far a
  full Rotate slider drag turns (180 degrees at 1x, 360 at 2x) and is
  remembered. An angle typed into the Rotate field is still applied exactly
  as typed. The reset-colors button next to the Sides **Color** header is
  gone (the three swatches are edited one by one; **Reset presets** under
  Color presets is unchanged).
- ControlMe 1.113.9: internal cleanup, no behaviour change. The stored
  `cv_data` format (bare list, v1, v2) is now written only by
  `shape_data.encode_cv_data` and read through `shape_curves` /
  `multi_curve_payload`; the database, `Control.create_from_db` and the
  thumbnail renderer no longer parse it by hand. Stored JSON is
  byte-identical, thumbnails pixel-identical, and built controls identical.
- ControlMe 1.113.8: dragging the Scale (from center / together) and Rotate
  sliders is about 3x faster on dense controls (one Rotate tick on a 200-CV
  control: 25.9 ms to 8.3 ms in Maya 2026). CVs are read in one `xform` query
  and written in one undoable `setAttr` per shape instead of one call per CV;
  results are identical. The same applies to the CV snapshot taken when a
  drag starts and to Reset.
- ControlMe 1.113.7: internal cleanup, no behaviour change. Every "curve
  shapes of this control" query goes through one `list_curve_shapes` helper
  in `maya/control.py` (25 copies before, three of them with their own
  intermediate-shape filter).
- ControlMe 1.113.3: follow-up cleanup, no behaviour change. Drag sessions
  open and close their undo chunk through the same helpers as `undo_chunk`,
  the centroid scale takes a `world_space` flag instead of raw `xform`
  kwargs, the `{name: label}` mapping is built by one `shape_labels` helper,
  and the presenter's unused `get_shape_labels` is gone.
- ControlMe 1.113.2: internal cleanup, no behaviour change. Scale, Move and
  Rotate drag sessions share one undo-chunk base class, the two centroid
  scale helpers share one implementation, and unused code was removed
  (`open_color_picker`, `AbstractWidget`, `IconPushButton`, `_mirror_icon`,
  `get_vertex_world_position`). Opening the panel loads the shape table once
  instead of twice, and reloading the library no longer throws away every
  cached thumbnail.
- ControlMe 1.113.0: the toolbar no longer hides any names or scrolls on its
  own (requested live: the label dropping is gone, and with it the flicker it
  caused). The row now asks for the full width of its buttons plus the size
  slider, so once the panel is narrower than that it is the panel's own scroll
  area -- the dock's big one -- that scrolls, as for everything else in the
  panel. The width follows the Library / Replace groups opening and folding.

### Fixed

- ControlMe 1.112.3: the toolbar still flickered while the dock was dragged
  narrower. Two feedback loops are cut: the toolbar row no longer passes its
  width up as the panel's size hint (each label shown or hidden used to make
  the Maya dock resize again, which re-triggered the labels), and a hidden
  label only comes back with 12px to spare, so a width sitting on a boundary
  cannot toggle it on every step.

### Fixed

- ControlMe 1.112.2: no more flicker while narrowing the panel, and the
  toolbar row no longer grows taller (and stays taller) when it scrolls. The
  width each label level needs is now computed instead of tried by showing and
  hiding the labels on every resize step, and a level is applied only when it
  actually changes. The scroll bar is a thin 4px bar inside the row's own
  bottom margin, shown only when the buttons overflow, so the row keeps its
  height whether it is there or not.

### Fixed

- ControlMe 1.112.1: the new toolbar row no longer grows an empty band above
  its buttons in a tall panel (the free height now goes to the library, not
  to the row). Create always keeps its name and never becomes an icon: as the
  panel narrows only the "Replace:" and then the "Library:" labels drop out,
  one at a time, and when the buttons still do not fit they scroll sideways
  with the size slider staying put.

### Changed

- ControlMe 1.112.0: the **thumbnail-size slider moved into the top toolbar
  row**, pinned to its right end, and the toolbar now adapts to the panel's
  width. As the panel narrows the labels drop out right to left ("Replace:",
  then "Library:", then the word "Create", which becomes an icon); the icons
  and the slider always stay visible. Only when the icons alone still do not
  fit does the buttons' area scroll sideways, with a thin scroll bar, while
  the slider stays put. The image grid no longer has a row of its own, so it
  gains that height.

### Changed

- ControlMe 1.111.0: **Control Settings laid out as in the mockup** (the
  toolbar and search stay as they were). Size & Rotate sits beside Color &
  Width, always two columns, with Shape across the full width below.
  - Size row: × 0.8, × 1.25, **Match**; Rot 90° buttons are compact (X−, X+...).
  - Color & Width: the eight presets on one line, then the free picker, its
    **R**, and By side; Width 1-5 with its **R** keeps its reset button.
  - Shape: Copy shape, **Mirror** with its X/Y/Z box, and **Center on pivot** /
    **Pivot to shape** now as text buttons instead of icons.
  - The panel is wider at its minimum (about 565px instead of 489px): the
    two columns need the room; a narrower dock scrolls as before.

### Reverted

- ControlMe 1.110.1: reverted 1.110.0 (the unified toolbar row, the library
  search moved into it, and Control Settings reflowing into two columns). The
  toolbar is back to Create plus the Library / Replace chevron groups, the
  search box is above the list again, and Control Settings stacks its three
  frames. Everything from 1.109.0 (styled dialogs, new icon) stays.

### Changed

- ControlMe 1.109.0: **dialogs follow the panel.** Remove (shape and
  sub-shape), Import Database, Join retry and the large-selection warning
  now share one confirmation dialog: dark surface, light text, the
  accent-bordered button of Create, and action names instead of Yes / No
  ("Remove" / "Cancel", Cancel is the default so a stray Enter never deletes).
  Destructive ones say Edit > Undo brings it back. The same style applies to
  every message and input dialog.
- **New shelf and installer icon:** a ring with its four CVs and an XYZ
  tripod on a dark tile, in the panel's accent blue (it is also the window
  icon). The installer copies it into Maya's `prefs/icons` as
  `controlme_shelf.png`, so the shelf button stores just that name and never a
  path into the payload; uninstall removes it, and if the copy fails the
  button falls back to the bundled icon with the "CM" label. The wizard header
  shows the same icon.

### Changed

- ControlMe 1.108.0: **thumbnails are always perspective.** The Front / Top /
  Side / Perspective picker in the grid toolbar is gone (and the saved
  `projection` setting is no longer read). Instead, **right-click the
  Preview** and choose **Use this view as thumbnail** (orbit icon): that
  shape's grid thumbnail is then drawn from the angle the preview shows.
  **Reset view** in the same menu returns the preview to the default angle.
  Right-click a shape in the library and **Reset Thumbnail** brings the
  default thumbnail back; it only appears for a shape whose thumbnail was
  set from the preview. Set / Reset Thumbnail are library Undo steps. The
  library database gains `thumb_pitch` / `thumb_yaw` (schema version 7,
  migrated automatically). Tooltips are dark with an accent border, like the
  rest of the panel, instead of the pale-yellow Qt default.

### Fixed

- ControlMe 1.107.1: after **Combine** or **Join** the new shape is the
  selection, and the list and grid scroll to it. The selection used to stay
  on the shapes the result was made from, while the new one appeared at the
  end of the library. Inserting a shape with ``select`` now clears the old
  selection first, so Create Control also ends with just the new shape
  selected.

### Changed

- ControlMe 1.107.0: **Settings > Sides** reworked. The live preview is gone.
  **Center** gets an optional name token: blank, every control without a
  Left / Right token is centre as before; filled, only names containing it
  get the centre colour in **By side** and the others are left alone. Reset
  colors is now a small ↺ button beside the COLOR header, and Detect from
  scene, Reset presets and Close use the same accent-bordered button as
  **Create**. Every **R** (reset) button (Scale, Move, Rotate, viewport
  colour, line width, the Settings multipliers) uses that style too.

### Fixed

- ControlMe 1.106.2: the **R (reset)** buttons of Scale / Move / Rotate no
  longer bring back a shape that is gone. They restore the CVs as they were
  when first touched, and that memory is now dropped when **Mirror**,
  **Copy shape** or **Replace Control** rewrite the shape, and whenever Maya
  runs **Undo** or **Redo** (a Ctrl+Z of Copy shape followed by R used to
  restore the copied shape). **Rot 90°** and **Match size** now record the
  starting shape first, so R can take them back like a scale.

### Changed

- ControlMe 1.106.1: **Replace Control** in the library's right-click menus is
  greyed out while no control is selected in Maya (it used to open a "select
  a control" warning). The new "−" Rot 90° buttons follow the same rule as
  the "+" ones. Double-click still explains what is missing.

### Added

- ControlMe 1.106.0: the eight **colour presets** of Control Settings are
  editable. Right-click a preset to pick a new colour for it; the choice is
  remembered. **Settings > Color presets > Reset color presets** restores the
  built-in eight. Left-click still colours the selection.

### Changed

- ControlMe 1.105.1: **Settings > Sides** laid out as a table (Side, Name
  token, Color) with Left, Right and Center rows. Center says it covers
  everything without a side token. A live preview shows three sample names in
  their side colours, **Detect from scene** and **Reset colors** sit on a
  row of their own, and the colour swatches are larger.

### Added

- ControlMe 1.105.0: **Settings > Sides** (the old Mirror group) now holds the
  **By side** colours next to the Left / Right tokens: one colour for left,
  right and centre, plus **Reset colors** (defaults: red, blue, yellow). The
  By side button in Control Settings uses them, and they are remembered.

### Changed

- ControlMe 1.104.3: **Scale from center** and **Rotate from center** start
  switched on, so a shape grows or turns in place by default (and the
  × 0.8 / × 1.25 buttons do the same). A choice already saved in Settings
  is kept.

### Removed

- ControlMe 1.104.2: the **Scale together** toggle is gone from Fine adjust.
  It scaled several selected controls about one shared centre, moving them
  relative to each other, which is rarely wanted on a rig and made the
  × 0.8 / × 1.25 buttons depend on a hidden setting. Scale still has
  **From center**. The scripting API keeps its `scale_together` argument.

### Changed

- ControlMe 1.104.1: the **Control Settings** quick rows sit in titled
  frames (Size & Rotate, Color & Width, Shape) like the frame around them.
  Button labels no longer clip (× 0.8, × 1.25, X −, ...), the Rot 90° letters
  are coloured by axis (X red, Y green, Z blue), and Copy shape, Match size
  and By side got icons. The panel's minimum width is now 489px.

### Changed

- ControlMe 1.104.0: **Control Settings** redesigned around quick edits of
  controls already in the scene. The top of the panel is now one-click rows:
  **Size** (× 0.8, × 1.25, **Match size** to the last-selected control),
  **Rot 90°** (a − and a + per axis, replacing the Orient buttons),
  **Color** (eight presets, the free picker, Reset and **By side**: left
  red, right blue, centre yellow, using the same L/R tokens as Mirror),
  **Width** (curve line width 1–5, R to restore the default) and **Shape**
  (**Copy shape** onto the other selected controls, keeping their names,
  custom attributes, connections, colour and pivot; Mirror; Center on
  pivot; Pivot to shape). The Scale / Move / Rotate jog sliders moved under
  a **Fine adjust** chevron, folded by default and remembered. The panel
  is a little narrower than before (minimum 470px).

### Fixed

- ControlMe 1.103.2: **Combine** centres every source on the middle of its
  **bounding box**, not on the average of its CVs. The average counts each
  CV equally, so a shape whose CVs are unevenly spread sat off its visible
  middle: a mesh wireframe walked as one curve repeats the edges it has to
  bridge, and which ones depends on the order Maya hands the edges over
  (a polyCube came out up to 17% of its size off-centre, in about 1 case
  in 10 more than 3%), and asymmetric shapes (triangle, arrow, cone...) were
  centred by their CV weight rather than their look. A box combined with a
  sphere showed the sphere drifting to one side. Sources now line up on the
  same centre `drop_controls_at_origin` and `centerPivots` use, at the same
  size. Combines saved before this keep their old placement.

### Changed

- ControlMe 1.103.1: new icons for **Replace name** (a line pencil over an
  underline) and **Replace color** (three overlapping red / green / blue
  rings), drawn in the same light line style as the rest of Control
  Settings. The old amber filled pencil clashed with them, and the old
  colour drop was the panel's highlight blue, the very colour a checked
  toggle turns, so it all but vanished when switched on.

### Changed

- ControlMe 1.103.0: **Replace name** and **Replace color** now live in a
  collapsible **Replace** group of their own (its own chevron, folded by
  default like Library) instead of inside Library behind a loose
  "Replace:" label. Library keeps Duplicate, Remove and Combine. Whether
  the group is open is remembered. The icons are unchanged for now.

### Changed

- ControlMe 1.102.1: in the thumbnail **grid**, the expand / collapse
  arrow of a control with several shapes is easier to click when the
  thumbnails are small. Nothing looks different; only the click area is
  bigger: a square of at least 28px (growing with larger thumbnails),
  centred on the triangle and running down from the top edge of the cell,
  instead of the 12-16px of the drawn badge.

### Changed

- ControlMe 1.102.0: one colour control instead of two. The toolbar's
  **Color** group (swatch + reset, acting on the LIBRARY shape) is gone: it
  sat next to Control Settings' colour (acting on the Maya VIEWPORT) and
  the two were constantly confused. A library shape's colour is set from
  its context menu (**Color...** / **Reset Color**) or the grid's colour
  picker, as before. Control Settings' colour is now labelled **Viewport**,
  and its tooltips say it only recolours live controls, never the library;
  the old toolbar reset's tooltip described the viewport by mistake. The
  narrowest dock before the scrollbar appears goes from ~454 to ~471px
  because of the longer label.

### Changed

- ControlMe 1.101.1: **Join Shapes** only shows in the library's context
  menu when there is something to join: 2+ shapes selected, or one control
  that already has several shapes (sub-shapes). With a single plain control
  selected it is hidden instead of greyed out. Applies to both the list
  and the grid.

### Added

- ControlMe 1.101.0: **Undo / Redo for the shape library.** Join, Combine,
  Duplicate, Rename, Delete, colours, sub-shape rename/colour/remove,
  reorder and imports write straight to the SQLite library, where Maya's
  Ctrl+Z never reached, so none of them could be taken back. The panel now
  keeps its own history (last 30 steps): the new **Edit** menu shows
  "Undo Library: Join" / "Redo Library: ..." and Ctrl+Z, Ctrl+Y and
  Ctrl+Shift+Z work while the library list or grid has focus. Anywhere
  else Ctrl+Z stays Maya's scene undo. A multi-shape action (deleting or
  recolouring several shapes, renaming several sub-shapes) is one step; a
  step that changed nothing is not recorded. Each step snapshots the
  library tables (`snapshot_library` / `restore_library` in
  `database/manager.py`); `ShapeService(history=True)` turns it on, and
  scripted use through `control_me.api` stays without it.

### Changed

- ControlMe 1.100.0: **Mirror** mirrors the pivot too. Onto an opposite
  control, its rotate/scale pivots move to the mirror image of the source's
  pivot across the mirror plane; flipped in place, an off-axis pivot flips
  about the same local axis. Moved the way the interactive pivot tool does,
  so nothing jumps on screen; a locked pivot is left alone with a warning.
- ControlMe 1.100.0: **Rotate** axes combine and untick like Scale's and
  Move's. Pick any of X/Y/Z ("zy", "xyz"); the angle applies around each in
  X, Y, Z order. With none ticked the slider greys out. A saved one-axis
  choice restores as itself.
- ControlMe 1.100.0: the X/Y/Z chips in Scale, Move and Rotate sit 4px
  apart (was 2px, and 0 for Rotate) and their column keeps its width when
  the panel narrows.

### Changed

- ControlMe 1.99.1: **Create** from a NURBS surface now gives as few
  curves as possible: a whole `nurbsSphere` becomes ONE curve instead of
  one per isoparm. Each isoparm is traced on the surface as a polyline,
  sampled at every crossing isoparm's parameter so crossings share the
  exact same point, with 8 points per span in between, then merged like a
  mesh wireframe (Euler-trail walk over the welded points). The result is
  linear (degree 1), the same as a control made from mesh edges; pole
  isoparms weld away.

### Added

- ControlMe 1.99.0: **Create** works from NURBS surfaces. A selected
  surface becomes a control made of its isoparms (the wireframe Maya draws
  on it: every span in U and V); select isoparms instead to use only
  those. Isoparms that collapse to a point, like a sphere's poles, are
  skipped. Same flow as creating from mesh edges: a new scene control is
  built and the shape is saved to the library.

### Fixed

- ControlMe 1.99.0: Create no longer fails with `ValueError: No object
  matches name: nurbsSphere1.e[*]` when the selection is a non-mesh object.
  Only transforms with a mesh shape are expanded to their edges.

### Changed

- ControlMe 1.98.1: the Orient / Mirror / Color row stays on one line
  however narrow the panel gets; Color no longer drops onto a second line,
  which made Control Settings taller. Below the row's width the dock's
  scroll area clips the panel instead (from ~454px). The wrapping row
  widget (`WrapRow`) is gone.
- ControlMe 1.98.1: new **Mirror** icon, drawn in code like the other
  Control Settings glyphs: a solid triangle and its reflection in the
  panel's blue across a dashed axis. Replaces the placeholder
  `mirror.png` (two blue circles).

- ControlMe 1.98.0: the docked panel can now be dragged narrower than its
  content. Above the content's own minimum width (~390px) it compresses
  exactly as before; below it, the panel stays at that minimum and is
  clipped, with a horizontal scrollbar to reach the rest, instead of the
  dock refusing to get any narrower. The same applies vertically. The
  dock wraps the panel in a scroll area (`wrap_in_scroll_area` in
  `maya_integration.py`); a reload replaces the old one.

### Added

- ControlMe 1.97.0: **Pivot to shape** button in Control Settings' Move
  row, beside Center on pivot and its inverse: it moves each selected
  control's rotate and scale pivots onto the centre of its own CVs, leaving
  the shape where it is on screen and translate/rotate/scale untouched.
  Both buttons use the CV centroid, so one undoes the other. One Ctrl+Z.
- ControlMe 1.97.0: scene snapshots (Save Scene Controls / Save Selected
  Controls, and the component snapshot API) now **save the pivot** and
  Load puts it back. Snapshot format v4 stores `rotatePivot`, `scalePivot`,
  `rotatePivotTranslate` and `scalePivotTranslate`, restored together so
  nothing jumps; a locked or connected pivot attribute is left alone.
  Snapshots saved before v4 still load and leave the pivot as it is.

### Fixed

- ControlMe 1.96.2: fixed `RuntimeError: Internal C++ object
  (PySide6.QtWidgets.QWidgetItem) already deleted` raised from the
  Orient/Mirror/Color row in Maya. 1.96.1 wrapped that row with a Python
  `QLayout` subclass whose list kept wrappers of layout items Qt deletes on
  its own when the panel is torn down. The row is now a plain widget over a
  stock `QGridLayout`, re-arranged on resize; it wraps the same way.

- ControlMe 1.96.1: a docked panel can be dragged narrower again. The
  floating window's 500x400 minimum size was applied to the docked widget
  too, and Maya's workspaceControl honours it, so the dock could be
  widened but never brought back under 500px. Docked, only the layouts'
  own minimums apply now, and the Orient/Mirror/Color row wraps onto a
  second line when space runs out instead of holding the panel wide: the
  narrowest dock goes from 500 to about 390px. Sliders keep a 40px
  minimum so they stay usable at that width.

### Changed

- ControlMe 1.96.0: **Control Settings** is about half as tall. Scale, Move
  and Rotate are one row each in a single grid (name, slider, value, R,
  axes, options) instead of a titled box per operation with its axes on a
  second row, and Orient/Mirror/Color sit under a divider below. The
  options became 22px icon toggles with the name in the tooltip: Scale
  from center (ring), Scale together (two squares), Center on pivot
  (crosshair) and Rotate from center (ring). Rotate's X/Y/Z chips sit
  butted together, since only one is picked at a time. Behaviour and saved
  settings are unchanged.

### Added

- ControlMe 1.95.0: **Rotate** block in Control Settings, beside Scale and
  Move: a slider, an angle field (degrees, Enter applies) and a reset,
  turning the selected controls' CVs around one object-space axis (X/Y/Z,
  one at a time). A full drag turns 180° and pushing past an end keeps
  going, like the other two; one drag is one Ctrl+Z. It turns around the
  transform's pivot, or around the shape's own centroid with **Rotate from
  center**. Only the CVs move -- the transform, its pivot and its
  connections are untouched. Reset uses the same captured originals as
  Scale and Move. The axis and the center option are remembered.

### Fixed

- ControlMe 1.94.1: **Mirror** only changes the opposite control's shape
  geometry. When the L/R shapes differed, the opposite shape node was
  deleted and replaced by a copy of the source's, so it lost any custom
  attributes (rig owner/role/solution...), took the source side's values
  and kept its name (mirroring `L_brow_ctl` gave `R_brow_ctl` a
  `L_brow_ctlShape`). The existing shape node is now kept and reshaped in
  place, so its name, extra attributes, colour and connections are
  untouched. Shapes are only added (named `<control>ShapeN`) or removed
  when the curve counts differ.

### Changed

- ControlMe 1.94.0: **Join** now uses the same Euler-trail algorithm as Merge
  for linear curves, so it welds branching wireframes (spheres), closed loops
  and closed linear curves that used to be rejected -- 780 per-edge curves
  join into one in ~0.02 s with every segment preserved. It works on the
  shapes selected in the library UI: several shapes (all of their curves) or
  a single combined shape, always producing a NEW shape and leaving the
  sources untouched. Welding never spans more than half the shortest segment,
  so neighbouring vertices of a dense mesh are not fused. Cubic curves keep
  the old chain-only join (a branch or closed cubic is still an error rather
  than a distorted shape).

### Removed

- ControlMe 1.94.0: the **Merge** scene button (added in 1.92.0). Join in the
  library now covers it, and Create already saves per-edge controls merged, so
  shape cleanup happens on library shapes only and never rewrites scene
  controls in place.

### Added

- ControlMe 1.93.0: Create from existing curves now also merges linear shapes
  into the fewest continuous curves before saving to the library (only
  same-colored ones; cubic shapes untouched). A face control made of 116
  per-edge curves is saved as 1 shape; the scene control is not modified.
- ControlMe 1.92.0: new **Merge** button beside Create. It rebuilds the
  selected scene controls' linear shapes as the fewest continuous curves in
  place (same transform, same color), so a control made of one curve per mesh
  edge becomes one curve -- a 116-shape face control goes to 1. Cubic shapes
  are untouched, and controls whose shapes are deformed or connected
  (blendShape, cluster) are skipped and listed. One undo step.
- ControlMe 1.91.0: Create Control from a whole mesh (spheres, platonic
  solids, any branching wireframe) now builds one continuous linear curve per
  connected piece instead of one curve per edge — a 20×20 sphere goes from 780
  shapes to 1. Edges are walked as an Euler trail (Hierholzer); where the
  topology needs it, gaps are bridged by re-tracing existing edges, so the
  silhouette is unchanged. Vertex positions are read in one OM2 call per mesh.
- ControlMe 1.90.0 adds public `save_controls_snapshot(path, controls)` and
  `load_controls_snapshot(path, controls, allow_rebuild=False)` for explicit
  component scopes, without a selection, window or shape-library database.
  Strict saves merge by exact name and preserve absent entries. Strict loads
  match only exact names in the supplied scope, never UUID/namespace fallbacks.
- Component Restore preflights all relevant curves/colors before writing;
  topology rebuild is opt-in and rejects connected/protected shapes and name
  collisions. Matching topology preserves shape nodes/connections; disabled
  color overrides are restored as disabled and write failures propagate.
  Snapshot v3 adds optional per-entry `shape_names` for safe deterministic
  topology rebuilds; old scene snapshot APIs remain compatible. Files lacking
  names still support matching-topology strict Restore, not topology rebuild.
  Unexpected runtime failures are undoable, not an automatic scene transaction.

## [1.89.0]

### Changed

- Dragging a single library shape onto the Maya viewport now replaces the
  currently selected control's shape (same as Replace Shape in the context
  menu) instead of always creating a new control. Dropping with nothing
  selected, or dropping several shapes at once, still creates new
  control(s) at the world origin as before.

## [1.88.0]

### Added

- **Save Selected Controls**, alongside the existing Save Scene Controls.
  File > Save Selected Controls… snapshots only the current Maya
  selection instead of every curve control in the scene — the same
  merge-into-existing-file behavior, just scoped down. Selected shape
  nodes promote to their own transform, the same resolution every other
  selection-based action uses. Exposed to scripting as
  `control_me.api.save_selected_snapshot(path)`.

## [1.87.9]

### Fixed

- **Scene snapshot save/load collapsed a combined control's per-curve
  colors onto a single color.** `save_scene_snapshot` only ever read the
  override color of a control's *first* nurbsCurve shape, and
  `load_scene_snapshot` then applied that one color to every curve on
  restore — so a combined control with different colors on its sub-shapes
  came back with every curve the same color. Snapshots now capture and
  restore one color per curve (`"colors"`, a list aligned to `"shapes"`;
  schema v3). Older v1/v2 snapshot files still load, applying their single
  saved color to every curve as before — the same restore they always did.

## [1.87.8]

### Fixed

- **Importing a multi-curve shape (Combine/Join result) silently
  dropped every one of its curves**, importing it as a single empty
  curve instead. `ShapeService.import_shapes` had its own ad-hoc
  `cv_data` parser that only understood the flat single-curve format;
  a v2 (multi-curve) or v1-wrapped (closed/periodic) payload matched
  neither of its two cases and fell through to an empty curve with no
  error. Now reuses `shape_data.decode_cv_data`/`shape_curves` — the
  same normalizer every other reader of `cv_data` already uses — and
  separately preserves a single curve's own captured knot vector
  (stored outside `cv_data`, so the normalizer alone doesn't carry it).

## [1.87.7]

### Changed

- **Housekeeping**: backfilled this changelog from 1.80.6 through 1.87.6
  (previously stopped at 1.80.5), corrected `AGENTS.md`'s schema
  documentation (v5 → v6, added the missing `sort_order`/
  `preview_pitch`/`preview_yaw` columns), and updated `README.md`'s
  feature list and test-count badge (665 → 843). Removed a disposable
  one-off migration script (`scripts/_migrate_rename_create_icon.jsx`,
  self-labeled "run once, then delete") and untracked `.coverage` (a
  `pytest --cov` artifact, not source).

## [1.87.6]

### Changed

- **Rotate/Scale/Move/Center-on-pivot now grey out when the current Maya
  selection has no curve shape to act on.** Every one of those controls
  used to just silently do nothing on an empty or curve-less selection —
  each CV op already skipped it one transform at a time, logged at
  `warning` only, never surfaced to the user. Uses the low-cost strict
  check (does the selection actually resolve to a `nurbsCurve` shape),
  not a cheap approximation.

## [1.87.5]

### Added

- **The rotatable preview now remembers each shape's last camera angle.**
  Re-selecting a shape reopens its preview at whatever angle it was last
  dragged to, instead of always resetting to the default view. Persisted
  per-shape (new `preview_pitch`/`preview_yaw` columns, schema v6), not a
  single global angle, since different shapes are naturally easiest to
  read from different sides.

## [1.87.4]

### Added

- **The sub-shapes inline-expand limit is now configurable in Settings.**
  Adds a Settings > Sub-shapes spin box to raise the previously
  hardcoded 50-curve inline-expand limit, at the user's own risk, for
  shapes that genuinely need more. Default stays 50.

## [1.87.3]

### Changed

- **Join's tolerance is now relative to the shapes' own size, with a
  one-off retry on failure.** A fixed 1e-3 absolute tolerance rejected
  two curves genuinely meant to weld, sitting 0.066 units apart (~5% of
  that shape's own bounding size) — nothing on a real Maya capture. The
  default tolerance is now a 10% fraction of the curves' combined
  bounding size, and a "not connected" failure now names each
  disconnected curve's own nearest gap and offers "Retry allowing gaps
  up to X units?" for a one-off, non-persisted retry.

## [1.87.2]

### Changed

- **The Mirror toolbar button now uses its own icon** instead of Maya's
  built-in `:/polyMirrorCut.png`, matching how Duplicate/Remove/Combine
  already load their own PNGs.

## [1.87.1]

### Fixed

- **Periodic (closed-loop) curves rendered with a spurious cut in the
  grid/preview.** A periodic curve's CV list repeats its first `degree`
  CVs at the end, which the flat 2D wireframe renderer didn't account
  for — it closed the subpath the same way as a plain closed curve,
  drawing an extra chord back to CV 0 that sliced across the real arc.
  The curve looked correct once placed back in the scene the whole time;
  only the thumbnail/preview rendering was wrong.

## [1.87.0]

### Added

- **Join Shapes / Join Sub-shapes**, to weld touching curve endpoints
  into one continuous curve — either across separate library shapes or
  within one combined shape's own sub-shapes. Validates matching degree,
  no closed curves, a single unbranched chain (with clear branch/gap
  errors), then welds the seam.

## [1.86.18]

### Fixed

- **Removed the mouseover highlight** on the grid thumbnail and
  rotatable preview — it now only reflects the actual selection, never
  the mouse position.
- **Selection now syncs correctly between the grid, outliner, and
  preview**, including sub-shape (curve) rows: selecting a sub-shape row
  in one panel now also selects its parent (and the matching sub-shape
  row, if expanded) in the other; multi-selecting several sub-shape rows
  highlights all of them in the parent's thumbnail, not just the last.

## [1.86.17]

### Added

- **Warns before saving a huge accidental selection as a control.**
  Selecting far more geometry than intended (e.g. a dense mesh instead
  of an edge loop) now prompts for confirmation past the inline-expand
  limit, before even asking for a name.

## [1.86.16]

### Fixed

- **Capped inline sub-shape expansion** (`MAX_INLINE_SUBSHAPES`, 50) so
  one accidentally huge shape (5430 curves, from a dense-mesh capture)
  can't tank View > Expand All — cut a real 2.2s hang to 0.056s.

## [1.86.15]

### Fixed

- **View > Collapse All Sub-shapes could hang Maya** on a heavily
  expanded library — collapsing N shapes with M curves each triggered up
  to N×M full selection re-syncs. Now blocks signals for the whole batch
  and re-syncs once at the end.

## [1.86.14]

### Changed

- Tightened the toolbar "Create" button's horizontal padding (16px →
  8px) now that its label is shorter.

## [1.86.13]

### Changed

- Shortened the toolbar's "Create from Selection" button label to
  "Create" so it no longer renders oversized next to the icon-only
  buttons around it. The full description stays in the tooltip.

## [1.86.12]

### Added

- **The rotatable preview now mirrors the grid's curve hover
  highlight.** Hovering a sub-shape row already highlighted that curve
  in its parent's grid thumbnail; the outliner's preview now shows the
  same highlight when it's displaying that same shape.

## [1.86.10]

### Fixed

- **The grid's inline "Color..." picker could write to the wrong
  shape**, or nowhere at all, when the shape it was opened on wasn't
  also the current selection — it routed through the same
  selection-based handler the toolbar swatch uses. Now carries the
  shape key explicitly and applies directly to it.

## [1.86.9]

### Fixed

- **Replace Control could crash on a combined shape** whose curve was
  periodic with no explicit knot vector — Maya rejected recreating it
  that way for that specific CV arrangement. Curve creation now falls
  back (drop periodic, then drop the knot vector too) before giving up.

## [1.86.8]

### Added

- **Hovering a sub-shape row highlights that curve in its parent's grid
  thumbnail** — drawn slightly thicker at full strength, with every
  other curve of the same shape dimmed.

## [1.86.7]

### Added

- Expanded sub-shapes are now labeled with a plain "SHAPE" tag painted
  into their grid thumbnail, marking them as part of a combined control
  without duplicating their own name below.

## [1.86.6]

### Fixed

- **The grid's expand/collapse arrow badge now scales with thumbnail
  size** instead of staying a fixed 16px regardless of the size slider.
- **A renamed control could crash on reselect** when the new name
  collided with another node elsewhere in the scene — `cmds.rename()`'s
  return value isn't reliably a bare leaf name in that case. The final
  path is now resolved via the node's UUID instead of string surgery on
  that return value.

## [1.86.5]

### Fixed

- **Multi-selected sub-shape rows only ever applied Rename/Color/Reset
  Color to the row the right-click landed on**, not the rest of the
  selection. Also adds a Remove entry to the sub-shape context menu.
- **Selection-based operations (Replace, Mirror, CV rotate/scale/move/
  reset, toolbar recolor) silently did nothing when the Maya selection
  was a curve's shape node rather than its transform** — a shape-level
  selection is now promoted to its own parent transform instead of
  being dropped.

## [1.86.4]

### Changed

- The disabled "Panel View" menu header no longer highlights on hover.

## [1.86.3]

### Changed

- Flattened the View menu's "Panel View" toggles out of a nested
  submenu, directly under a disabled section header.

## [1.86.2]

### Added

- **Added View > Panel View toggles** for the Search bar / Shape preview
  / Control Settings panels, kept in sync with the Settings dialog's own
  checkboxes.

### Fixed

- Fixed a latent bug where every `QMenu`/`QAction` built via the
  `addMenu(str)`/`addAction(str)` factory overloads could raise
  "Internal C++ object already deleted" once triggered after
  construction — rewritten to use explicit constructors.

## [1.86.0]

### Added

- **Added View > Expand All / Collapse All Sub-shapes**, to toggle every
  combined control's sub-shapes at once in both panels instead of one
  arrow click at a time.

## [1.85.8]

### Changed

- Expanded sub-shape curve borders now use a distinct amber accent
  instead of a dimmed version of the parent's own blue, so the two read
  as different kinds of rows at a glance.

## [1.85.7]

### Fixed

- **Selecting a sub-shape row cleared the rotatable preview and broke
  double-click Replace Control** — both now fall back to the row's
  parent shape when nothing with a real shape key is selected.

## [1.85.6]

### Fixed

- **Toolbar Reset/Change Color now targets a selected sub-shape row**
  instead of silently doing nothing when a curve row (not a shape row)
  was selected.

## [1.85.5]

### Added

- **Toolbar Change/Reset Color now recolors every curve of a combined
  control**, not just the ones without their own per-curve override —
  previously the only way to recolor every piece was one at a time via
  Sub-shapes.

## [1.85.4]

### Fixed

- Toolbar Reset/Change Color left an already-expanded group's curve rows
  showing stale colors until the next collapse/re-expand.

## [1.85.3]

### Fixed

- **Create from Selection never captured a curve's own override color**
  at all, for single- or multi-curve captures alike.

## [1.85.2]

### Fixed

- **Create from Selection / Duplicate never marked a multi-shape result
  as combined** — the new row had no expand arrow until the next app
  restart.

## [1.85.1]

### Fixed

- The expand/collapse arrow (▸/▾) is now drawn as a filled polygon
  instead of a text glyph, which rendered blocky at small sizes.

## [1.85.0]

### Added

- **Expand/collapse state now syncs between the outliner and the grid**
  — previously each panel tracked its own expanded set independently.
- Replaced the child-curve size-difference emphasis (70%, then 50%
  scale) with border weight: a thick, full-color border on the combined
  parent, a thin, dimmed one on each of its curves.

## [1.84.4]

### Changed

- Expanded sub-shape curves now render at half size instead of 70% — the
  size difference now actually registers at a glance.

## [1.84.3]

### Added

- A combined shape's parent thumbnail now renders full-size, with its
  own curves rendered smaller inside the same fixed grid cell.

## [1.84.2]

### Added

- Adds a connector stub between an expanded group's adjacent grid cells,
  approximating a bridging line QListWidget's built-in grid layout can't
  otherwise support.

## [1.84.1]

### Changed

- The outliner drops its filler "•" dot on plain (non-combined) rows —
  only combined shapes now show an expand glyph at all.

## [1.84.0]

### Fixed

- **Real, on-screen doubled/ghosted row text in the outliner.** Root
  cause traced to `setItemWidget` interacting badly with this
  Maya-embedded PySide6 build. Replaced the whole
  `ArrowRow`/`setItemWidget` mechanism with a plain icon glyph (▸/▾/•)
  rendered onto the item itself, the same approach the grid already
  used successfully.

## [1.83.4]

### Fixed

- **Outliner expand arrows/dots were never actually shown** —
  `QListWidget.setItemWidget()` doesn't itself make the widget it's
  given visible, and nothing called `show()` on it.

## [1.83.3]

### Fixed

- Reverted the arrow-trails-the-name change from 1.83.1; every row now
  gets a matching icon slot (a non-interactive "•" for plain shapes) so
  names line up regardless of row type.
- Fixed a real widget leak: `removeItemWidget()` only detaches a row's
  widget, it doesn't delete it — every reload was leaking an orphaned
  `ArrowRow` per row.

## [1.83.1]

### Fixed

- Moved the outliner's expand arrow to trail the shape name instead of
  leading it, and gave an expanded group's grid cells a shared border so
  they read as connected regardless of where the grid wraps them.

## [1.83.0]

### Added

- **Combined shapes can now expand inline** in both the outliner (a real
  ▸/▾ arrow per row) and the grid (a corner badge), inserting one
  child row/cell per curve right alongside the existing Sub-shapes
  submenu — neither replaces the other.

## [1.82.0]

### Added

- **Added a Sub-shapes context menu** to rename or color a combined
  control's individual curves — previously Rename/Color/Reset Color
  could only ever act on the whole combined row at once.

## [1.81.0]

### Added

- **Mirror now supports a manual Left/Right naming override**, with a
  Settings > Mirror section holding a manual token pair (tried first,
  falling back to the built-in patterns) and a Detect button that scans
  the scene for the pair with the most real counterparts.

## [1.80.5]

### Changed

- **Moved Photoshop source material out of `control_me/resources/icons/`
  into `design/icons/`.** `icons.psd`, the generated
  `dccicon-manifest.jsxinc`, and the per-machine `_photoshop_export.log`
  are source/design material, not a runtime asset — mixing them into the
  same folder as the exported PNGs the app actually loads made it harder
  to tell "what ships" from "what draws it", and harder to drop the whole
  Photoshop pipeline later if it stops being the right tool. Exported PNGs
  (`controls/`, `mirror/`, `ui/`, `controls_tool.png`) are unaffected and
  stay where the app expects them.
  `scripts/build_photoshop_scripts.py` now writes the manifest to
  `design/icons/` instead; `scripts/icon_spec.py` (which still points at
  `control_me/resources/icons/` for the actual PNG destinations) is
  unchanged.

## [1.80.4]

### Fixed

- **Load Scene Controls (`cm.load_snapshot`) could not be undone in one
  Ctrl+Z.** The in-place CV restore path (used whenever a control's
  topology still matches its saved snapshot — the common case) called
  `MFnNurbsCurve.setCVPositions` directly, which never registers with
  Maya's undo queue. `load_scene_snapshot`'s single `undo_chunk` wrapper
  therefore ended up around an empty chunk, so `cmds.undo()` after a
  snapshot load skipped past the restored shapes entirely — in the worst
  case undoing a control's own creation instead. `_set_cv_positions` now
  goes through `cmds.xform` per CV, same as the destructive-rebuild
  fallback already did, so every CV write is a real, undoable command.
  Confirmed live in Maya (5 controls, one snapshot load, one `cmds.undo()`
  now reverts all 5; one `cmds.redo()` restores them).

## [1.80.3]

### Fixed

- **Reset Color on a combined library shape left its curves showing their
  original colors.** Combine stores an independent color per curve in
  `cv_data` (see `combine_shapes`), separate from the shape's own overall
  `color` column — `update_shape_color(None)` only cleared the latter, so
  a shape combined from a red and a yellow source still showed both
  colors after Reset Color. It now also strips every curve's own color
  when clearing.

## [1.80.2]

### Changed

- **`palette.py` is now the single source for the stylesheet's shared
  colours.** `controlme.qss` uses `$WINDOW`/`$BASE`/`$BORDER`/`$HIGHLIGHT`/
  `$SLIDER_HANDLE` placeholders that `load_stylesheet()` fills from
  `palette.py` at load time (via `string.Template`, since QSS's `{ }` rule
  blocks clash with `.format`). A shared colour no longer has to be kept in
  sync by hand in two files. No visual change.

## [1.80.1]

### Added

- **Combine button in the toolbar.** Enabled only while two or more
  library shapes are selected; clicking it combines the current selection.
- **Scale/Move sliders gate themselves off when no axis is ticked.** With
  every X/Y/Z toggle off a drag has nothing to act on, so the slider
  disables (with a dedicated disabled look in the QSS). Clicking it
  anyway gives a short shake and a "Tick at least one axis" tooltip.
- `docs/README.public.md`, published as the public repo's `README.md` by
  the sync scripts' new `rename_files` option.

### Changed

- Create from Selection sits alone at the head of the toolbar as the
  row's primary action, with its own accent-bordered style, instead of
  inside a chevron group.
- Replace Control no longer has a dedicated toolbar button; Replace
  name/color sit butted together in the library toolbar.
- Toolbar icons refreshed: `combine.png` added; the unused `create`,
  `replace`, `create_from_selection`, `replace_control_color` and
  `replace_name_control` icons removed.

## [1.74.0]

### Changed

- **Redesigned the image-grid toolbar.** The thumbnail-size slider is
  bookended by small/large grid glyphs and fills with the highlight colour
  up to the handle (scoped to that slider only; the Scale jog bar keeps its
  flat native look). Replace name/color become two icon-only checkable
  buttons with a solid accent fill when on, separated from the slider by a
  divider, and the "View:" label becomes an eye glyph.

## [1.73.1]

### Fixed

- Settings > Panel visibility's **Search bar** toggle now hides the search
  box and its control list together, instead of leaving the list behind.

### Removed

- The **Hide box titles** toggle, which had no real use.

## [1.73.0]

### Added

- **Combine keeps each source shape's own colour, per curve.** Combining a
  red shape with a yellow one used to produce an uncoloured result. Each
  curve now carries its source's colour through the database payload,
  the thumbnail, the rotatable preview, and the created Maya control (an
  override per shape node). The combined shape's overall colour is left
  unset on purpose, so a whole-shape recolour can't silently repaint every
  curve.

## [1.72.0]

### Added

- **Panel visibility toggles in Settings** for the search bar, the shape
  preview, and Control Settings. All are on by default and persist through
  QSettings.

## [1.71.1]

### Fixed

- The scale field's tooltip claimed its range was adjustable in Settings.
  It isn't (the limits are fixed); the tooltip now names the Scale
  multiplier, which is what Settings actually adjusts.

## [1.71.0]

### Changed

- **Orient, Mirror and Color share one titled "Tools" box** in Control
  Settings, next to the titled Scale and Move boxes, and stretch with the
  panel's width. This settles the layout iterations of 1.69.4–1.70.5
  (aligned label column, dividers, per-block boxes, side-by-side boxes),
  each of which was superseded along the way.

## [1.70.7]

### Changed

- Replace name/color checkboxes got their text labels back; icon-only read
  as ambiguous. (Superseded by the icon-toggle redesign in 1.74.0.)

## [1.70.6]

### Changed

- Guaranteed a minimum gap before "View:" in the library toolbar, so it no
  longer jams against the Replace toggles at narrow dock widths.

## [1.70.0]

### Changed

- **The shape preview is resizable.** It sits in a vertical splitter under
  the outliner list, so it can be dragged taller.
- Colour joined Orient and Mirror in Control Settings, renamed from
  "Control color" to "Color".

## [1.69.3]

### Fixed

- **The shape preview stretched on rotation and resize.** X and Y were
  scaled by different factors in a non-square widget; the shape is now
  scaled uniformly and shrinks to fit. The preview also moved out of the
  outliner's bordered frame so its top lines up with Control Settings.

## [1.69.2]

### Fixed

- **Mirror did nothing on namespaced rigs.** `mirror_name()` stripped the
  DAG path but not the namespace, so `guides:L_arm_ctl` never matched the
  `L_`/`R_` pattern and silently fell back to flip-in-place.

## [1.69.1]

### Changed

- The shape preview matches Control Settings' height and has a "Preview"
  caption.

## [1.69.0]

### Changed

- **One data folder for every Maya version.** The database and logs move
  from Maya's per-version user-app directory to the OS config location
  (`%APPDATA%\ControlMe`, `~/Library/Application Support/ControlMe`,
  `~/.config/ControlMe`). An existing database is migrated in automatically
  the first time; the old copy is left untouched.
- **Single install location plus an install/uninstall wizard.** The module
  installs once into `~/Documents/maya/modules/`, so upgrading Maya no
  longer drops the tool. Drag-and-drop opens a wizard (built on
  `maya.cmds` only) covering both install/update and uninstall;
  `uninstall_control_me.py` is gone.

## [1.68.0]

### Added

- **Rotatable shape preview** at the bottom of the outliner. It draws the
  selected shape's wireframe with QPainter and orbits on a left-drag, like
  Maya's tumble, with no OpenGL or live scene needed. It resets to the
  isometric view on each new selection.

## [1.67.2]

### Added

- **Color...** in the outliner's right-click menu, matching the library
  grid's.

## [1.67.1]

### Fixed

- The library grid's selection highlight was a different size for one-line
  and wrapped two-line labels. Labels are now a single elided line (full
  name in the tooltip), so every highlight is the same size.

## [1.67.0]

### Changed

- Replace name/color moved out of the hidden "Replace options" menu into
  the library grid's toolbar, where they're always visible. The now-empty
  options button was removed.

## [1.66.2]

### Changed

- Orient's X/Y/Z buttons got real button chrome so they read as clickable.

## [1.66.1]

### Changed

- Mirror moved from its own toolbar group into Control Settings.

## [1.66.0]

### Changed

- Orient moved from its own toolbar group into Control Settings, beside
  Scale and Move.

## [1.65.4]

### Changed

- The Replace options button got its own icon (a vertical three-dot glyph).

## [1.65.3]

### Fixed

- **Replace failed with "More than one object matches name"** when the
  selection held several controls sharing a leaf name (e.g. mirrored or
  duplicated hierarchies). The final selection is now built from long DAG
  paths.

## [1.65.2]

### Fixed

- **Hovering the mouse over an already-selected shape thumbnail could shift
  its highlight from the selection blue toward the hover grey.** The
  stylesheet only defined `QListWidget::item:selected` and
  `QListWidget::item:hover` separately, with no combined selector, so the
  cascade didn't reliably keep the selection color on top while the cursor
  moved over a selected item. Added an explicit
  `QListWidget::item:selected:hover` rule pinning it to the same selection
  blue.

## [1.65.1]

### Fixed

- **Combine could join two library shapes of very different absolute
  size, so one half of the merged control read as visibly bigger/smaller
  than the other.** A shape's CVs are stored exactly as captured from the
  scene control, with no size normalization anywhere -- two shapes that
  each look fine used on their own can carry wildly different absolute
  scale. `combine_shapes` already recentred each source on its own
  centroid before joining; it now also scales every source after the
  first to match the first source's bounding-box size, so a combined
  control comes out evenly sized instead of lopsided.

## [1.65.0]

### Changed

- **Logs moved back in with the database — one `%APPDATA%\ControlMe\`
  folder for both, instead of splitting logs off into `%LOCALAPPDATA%`.**

  1.62.0 split them apart following the general "roaming config vs.
  local/regenerable cache" rule. That rule earns its keep on a tool
  actually deployed with roaming profiles, where a bloated `%APPDATA%`
  gets copied on every login/logout — ControlMe isn't one, so the split
  just meant one more folder to find, especially when someone needs to
  send a log alongside their database. `get_local_data_dir()` is gone;
  `get_log_path()` now resolves under `get_user_data_dir()` like
  `get_db_path()` always has. No migration needed for the log itself (it's
  regenerable, same as before) — the database's existing pre-1.64.0
  migration is unaffected.

## [1.64.1]

### Fixed

- **The install wizard's result page could still show the old
  `Documents/maya/controlme/` path for the shape library after 1.64.0
  moved it to `%APPDATA%\ControlMe\`.**

  `module/install_wizard.py`'s `_user_data_dir()` has its own fallback for
  when `control_me.paths` isn't importable yet (the package may not be on
  disk on a first install) — that fallback was never updated when
  `get_user_data_dir()` changed, so it kept returning the pre-1.64.0
  location. Fixed to mirror the same per-OS logic. `_local_data_dir()`'s
  fallback had a smaller version of the same bug — it used the Windows
  path unconditionally regardless of platform; fixed to branch by
  `sys.platform` like `get_local_data_dir()` does.

## [1.64.0]

### Changed

- **The shape database moved from Maya's own user-app directory to the
  OS's standard roaming/config location — with an automatic, non-destructive
  migration for anyone with an existing library.**

  `get_user_data_dir()` now resolves to `%APPDATA%\ControlMe\` on Windows,
  `~/Library/Application Support/ControlMe/` on macOS, and
  `$XDG_CONFIG_HOME/ControlMe` (or `~/.config/ControlMe`) on Linux, instead
  of `~/Documents/maya/controlme/` (Maya's `userAppDir`). The old location
  was a Maya convention riding on top of an OS one for no real benefit; the
  new one matches `get_local_data_dir()`'s split (introduced in 1.62.0) —
  both now follow the OS's own roaming-vs-local distinction, not Maya's.

  The first time `get_user_data_dir()` resolves after this update, if a
  `controlme.db` exists at the old location and the new location doesn't
  have one yet, it's copied in automatically — the old copy is never
  touched or deleted, and an existing database at the new location is
  never overwritten. No one loses their shape library on update.

## [1.63.1]

### Changed

- **The install wizard has a real visual identity now — a colored header,
  card-style pages, and a status line while copying — instead of plain
  stacked form controls.**

  A shared banner (Maya-bundled icon + "ControlMe" + version) sits above
  every page, colored with Maya's own selection blue (`#5285a6`, the same
  `HIGHLIGHT` `control_me.styles.palette` uses elsewhere) so the installer
  reads as part of the tool it's installing rather than a generic dialog.
  Each page is now a titled, bordered card ("What will happen" /
  "Installing…" / result) with proper margins instead of bare text touching
  the window edge. The summary's bullet list uses `→`/`⚠`/`✓` markers so
  what's routine, what's a warning, and what's confirmed read apart at a
  glance. "Confirm & Install" is now visually primary (accent-colored);
  "Uninstall" gets the accent's warm complement rather than looking
  identical to "Cancel". The progress page shows which file is copying
  right now, not just a bar. Purely cosmetic — no behavior changed.

## [1.63.0]

### Changed

- **`uninstall_control_me.py` is gone — the install wizard uninstalls too.**

  There is no longer a separate drag-and-drop file for removing ControlMe.
  The same `InstallWizard` summary page now shows an "Uninstall" button
  whenever something is installed (a current version or a legacy
  per-version leftover), alongside "Cancel" and "Confirm & Install". It
  asks for confirmation via a native `confirmDialog`, then removes the
  module (global and any legacy per-version copies), the shelf button, and
  any legacy `# ControlMe` line in `userSetup.py` — the shape library and
  logs are left untouched, same as before. `module/installer.py` gained
  `clean_legacy_usersetup()` (moved out of the deleted script, and fixed to
  use `maya_app_dir()` instead of a Windows-only hardcoded path); shelf
  button removal moved into `install_control_me.py` as
  `_remove_shelf_buttons()`, and its match now agrees with
  `_create_shelf_button()`'s "is this ours" check (a prefix match, not an
  exact one) — the old exact match against the bare marker never actually
  matched a live button's annotation, so uninstalling a shelf button was
  silently broken before this. The CLI's `--uninstall` is unchanged.

## [1.62.0]

### Changed

- **The log file moved out of `Documents/maya/controlme/` into the OS's
  local/cache directory — the shape database did not move.**

  `control_me.paths` gained `get_local_data_dir()`: `%LOCALAPPDATA%\ControlMe`
  on Windows, `~/Library/Caches/ControlMe` on macOS, `$XDG_CACHE_HOME/ControlMe`
  (or `~/.cache/ControlMe`) on Linux. The database is user configuration
  worth preserving, so it stays under Maya's roaming `userAppDir`
  (`get_user_data_dir()`, unchanged); the log is regenerable and can grow
  without bound, so it now lives in the local/non-roaming store instead —
  `get_log_path()` reads from `get_local_data_dir()` rather than
  `get_user_data_dir()`. The install wizard's result page and the
  uninstaller's report now name both locations separately instead of one
  combined "shape library and logs" path.

## [1.61.0]

### Changed

- **Installs are global-only now — no more per-Maya-version install target.**

  Every entry point, drag-and-drop and the CLI alike, installs to the single
  version-independent `~/Documents/maya/modules/`. Previously drag-and-drop
  installed into the Maya you dropped the file into (`~/Documents/maya/<version>/modules/`)
  while the CLI defaulted to global — two module copies could load at once,
  and which one Maya picked was down to path order. The per-version location
  is still detected and cleaned up (during uninstall, and during a global
  install when confirmed) since older releases installed there, but a fresh
  install never writes to one again. The CLI's `--maya <version>` flag is
  gone along with it.

- **Drag-and-drop now opens an interactive install wizard instead of a
  silent copy-then-one-dialog flow.**

  A new `module/install_wizard.py`, built entirely from native `maya.cmds`
  windows (no PySide/Qt import — every Maya ships `cmds` regardless of
  whether it carries PySide2 or PySide6, so this needs no binding shim),
  shows an itemized pre-flight summary of everything that will change or be
  deleted — before anything is touched — and requires confirmation. A `.mod`
  file owned by a different application is a hard block with no confirm
  option. A real progress bar with a per-file log replaces the old spinner,
  backed by a new `on_file` callback on `copy_package()`/`install_payload()`.
  A result screen reports what actually happened. The CLI path is unchanged
  — non-interactive, text output only.

## [1.60.0]

### Changed

- **The shelf button uses a Maya-bundled icon, the way `rig-picker` does.**

  A shelf button stores its icon path in the user's shelf preferences, so
  pointing it at `<payload>/icons/controls_tool.png` left a path that dies
  with the payload: uninstall the tool, or install a newer version, and the
  saved button points at a directory that no longer exists. Maya draws a
  blank swatch and the button looks broken — reported as "the icon doesn't
  work properly on install and uninstall", which is exactly what it was.

  `image="kinJoint.png"` with `imageOverlayLabel="CM"` never dangles.
  `kinJoint.png` specifically because it is the one name *known* to resolve
  here: it is what `rig-picker`'s button uses and that button draws
  correctly. Maya's bundled icons are not files on disk — searching the whole
  Maya 2026 install finds neither it nor any obvious alternative — so a name
  cannot be validated by looking, only by trying it in a live session.
  `circle.png` was the semantically better guess and drew nothing.

  The overlay label is the safety net for exactly that: if a name fails to
  resolve on some Maya, the button still reads "CM" rather than being an
  anonymous empty square.

- `ControlMe.mod` is now a single line. `XBMLANGPATH+:=icons` went with the
  payload's `icons/` directory, which nothing reads any more — the panel's
  own window icon comes from the package's copy. `PYTHONPATH` went in
  v1.55.0 and `scripts:` in v1.53.0, each for the same reason: a directive
  restating something Maya already does, or serving something that no longer
  exists.

## [1.59.2]

### Fixed

- **The shelf button's icon was invisible, and the file was the reason.**

  `controls_tool.png` was a 32x32, 171-byte PNG with **no alpha channel** —
  an opaque near-black square with a faint circle on it. It rendered
  perfectly; it just looked like an empty button on Maya's `#444444` shelf.
  Every other icon in the package is ~200x200 with transparency, so this one
  was a placeholder left over from before the Photoshop pipeline existed.

  Redrawn at 64x64 with alpha: a ring with four CVs, which is what a rig
  control actually is — a closed NURBS curve with its vertices — so it reads
  as the tool rather than as one of its actions. Colours sampled from
  `controls/replace.png` (`#3c7fc9`) so it matches the set.

  This is what v1.59.1 was chasing. That fix was real and needed — the
  package genuinely was not importable in the session, which forced a Maya
  restart — but it was never the reason the icon did not show. Checking that
  a file exists and that a path resolves is not checking that an image can be
  seen.

## [1.59.1]

### Fixed

- **The shelf button drew empty, and the tool needed a Maya restart** — one
  cause for both.

  v1.55.0 moved the package to `<payload>/scripts/control_me/`, but the
  installer still put `<payload>` on `sys.path` — one level too high. So
  `control_me` was not importable in the session, which meant the tool did
  not work until Maya restarted, and `_icon_path()` (which resolves the icon
  by importing `control_me.config`) fell through to the bare filename that
  only `XBMLANGPATH` can resolve, after a restart. Maya then drew a blank
  swatch.

  The button now prefers the icon the installer just copied into the payload,
  which is also the copy that outlives this repo checkout.

### Changed

- The shelf button's tooltip carries the version: `ControlMe — click: open |
  double-click: reload  (v1.59.1)`. On the tooltip rather than painted over
  the icon — a shelf button is 32px and an overlay label eats the artwork.

- Install and uninstall both name where your data lives, and say that neither
  touches it. `rig-picker`'s uninstall already said so about saved pickers;
  this one said nothing about the shape library.

## [1.59.0]

### Changed

- **`install.py` and `uninstall.py` are now `install_control_me.py` and
  `uninstall_control_me.py`**, and the reason is a silent failure worth
  knowing about.

  Maya's `executeDroppedPythonFile` imports a dropped file as a module named
  after its basename:

      theModuleName = os.path.splitext(theBaseName)[0]   # -> "install"
      loadedModule = importlib.import_module(theModuleName)

  `import_module` returns whatever is already in `sys.modules`. Both this
  repo and `rig-picker` shipped an `install.py`, so dropping the second one
  after the first in the same Maya session ran **the first tool's
  installer** — with its success message, and nothing installed for the tool
  you actually dropped. Reported from a real session: dragging ControlMe's
  installer reinstalled Rig Picker.

  There is no defending against it from our side: the module that gets the
  call is the wrong one and cannot know it. The file name has to be unique
  per tool.

- **Dropping the file installs into the Maya you dropped it into**
  (`~/Documents/maya/<version>/modules/`), not into every Maya. Dropping the
  file is the choice of version — you are standing in that Maya when you do
  it — so honouring it makes the result predictable.

  The cost is stated in the dialog now rather than discovered: a per-version
  install does not follow you to a Maya you upgrade to. `python
  install_control_me.py` still does the install every Maya reads, and the
  dialog says so.

## [1.58.0]

### Changed

- `--list` reports **every** location an install can live in — the global
  modules folder and each per-version one — with the active version marked in
  each. It looked in one folder at a time, which could not answer "which Maya
  has which version", and that question is the entire reason to install
  per-version in the first place. `--maya` or `--modules-dir` still narrow it
  to one.

- README documents when to choose a global install and when to choose
  `--maya <year>`, including the cost that makes global the default: a
  per-version install **stops loading when you upgrade Maya**, silently. The
  new release has its own `modules/` folder and nothing is in it — nothing
  errors, the tool is simply not there.

## [1.57.0]

### Changed

- **A global install no longer deletes per-version installs silently.** It
  names them and stops.

  `purge_per_version_installs()` ran on every global install, sweeping any
  ControlMe found in a per-version modules folder. The reason was real — two
  `.mod` files means Maya loads two ControlMe modules and which one wins is
  down to path order, a version confusion nobody can see. But that justifies
  *detecting and saying so*, not removing somebody's other install on their
  behalf. In a studio that per-version copy may be pinned for a show that has
  not migrated.

  `per_version_installs()` is the detecting half, separate from the removing
  half on purpose: a caller that wants to warn should not have to call
  something that deletes to find out. `--purge` removes them when you say so.

### Added

- `--modules-dir PATH` installs into any modules folder, not just the user's
  own — a studio share that `MAYA_MODULE_PATH` points at. Same payload, same
  `.mod`, same staging; only the destination changes. This is what separates
  a personal tool from a deployable one, and it works because the installer
  already runs with no Maya.

- `--dry-run` prints what would be installed, where it would be staged, what
  it would replace and where the `.mod` would move — and writes nothing. The
  first thing anyone runs before trusting an installer across fifty machines.

- `require_writable()` is checked before anything is copied. A read-only
  share or a folder owned by another account used to fail partway through the
  copy, which is the worst moment: by then the filesystem has changed. It
  walks up to the nearest existing parent, since the payload directory never
  exists on a first install.

### Fixed

- `tests/test_main_view.py`'s `settle()` waited a fixed 400ms for the jog
  bars' recentre animation, which passed alone and failed under a full-suite
  run — green locally, red in CI, and neither result about the code. It waits
  on the condition now, with the timeout only bounding a genuine failure.

## [1.56.0]

### Changed

- `install_module.py` is gone; `install.py` is both the file you drag into
  Maya's viewport and the command line.

  The split existed for one reason: `install.py`'s `__main__` called
  `_install()`, which imports `maya.cmds`, so `python install.py` could not
  run from a shell. Every maya import now sits inside the function that needs
  it, and `install_from_shell()` does the Maya-free install — which works
  because `module/installer.py`'s `maya_app_dir()` resolves the user's Maya
  directory from the environment rather than asking `maya.cmds`.

  A test walks the AST to keep it that way: a `maya` import creeping back to
  module scope would silently break the shell path again.

### Added

- Three commands ControlMe did not have, from `rig-picker`'s CLI:

  - `--list` shows what is installed, marking the active version.
  - `--activate VERSION` points the `.mod` file at an already-installed
    version. Payloads sit side by side, so rolling back is one command and
    needs no reinstall.
  - `--uninstall` removes the module from a modules folder.

  `--maya VERSION` is kept — the per-version install `rig-picker` has no
  equivalent for.

  A refusal is reported rather than raised: `install._cli` catches
  `InstallError`, prints the reason and returns 1. A CLI that dumps a
  traceback at a technical artist has told them nothing.

  Both repos now have the same two entry points: `install.py` (drag **and**
  CLI) and `uninstall.py` (drag), over shared Maya-free logic.

## [1.55.0]

### Changed

- The installed package moved to `<payload>/scripts/control_me/`, and
  `ControlMe.mod` lost its `PYTHONPATH+:=.` line.

  Maya adds `<module>/scripts` to the Python path by itself. Declaring
  `PYTHONPATH` on top of that restated something Maya already does — and
  anything restated can drift out of agreement with what is actually true.
  The `.mod` file is now two lines: the module declaration and
  `XBMLANGPATH+:=icons`.

  `package_dir(modules_dir, version)` is the single definition of where the
  package goes, so the layout is stated once instead of as a string repeated
  at every site that needs it. `validate_payload_at` and `installed_versions`
  both read it — the second matters more than it looks: it identifies a
  payload by the package inside it, so a version it cannot find is invisible
  to `--list`, to rollback and to the uninstaller.

  This is the layout `rig-picker` already used. Both repos are now the same
  shape on disk.

  Older installs need no migration: `uninstall.py` removes
  `<modules>/ControlMe` wholesale, and `purge_per_version_installs()` already
  sweeps earlier per-version layouts.

## [1.54.0]

### Fixed

- **A failed install no longer destroys the working one.**

  `install_payload` used to `rmtree` the target and copy over it, which
  removed the running install *before* its replacement existed. A copy that
  died halfway left the `.mod` file pointing at an empty directory and Maya
  stopped loading the tool — and reinstalling the active version is the most
  common thing anyone does while developing, so it was also the most likely
  moment to hit it.

  The payload is now staged: copied into `<payload>.incoming`, stamped,
  validated, and only then swapped in — the live directory renamed aside, the
  new one put in its place, the old one deleted last. Leftover
  `.incoming`/`.old` directories from a run that died mid-swap are cleared
  first; they are never the live payload, so removing them cannot break a
  working install.

  `rig-picker` had the opposite half of this problem — it refused to install
  over an existing version at all, which was safe but made reinstalling the
  version you are working on impossible without uninstalling first. Both
  repos now stage.

### Added

- The payload describes itself: `VERSION` and `install-manifest.json` are
  written inside it, so one that somebody moved or hand-edited still says
  what it is and what an uninstall is allowed to delete, instead of the
  uninstaller working it out from where the directory happens to sit.
  `validate_payload` checks the stamp as well as the package.

- `validate_payload_at(payload, version)` takes an explicit directory, which
  is what lets the same checks run against a staged copy before it is moved
  into place.

## [1.53.0]

### Removed

- `module/scripts/userSetup.py` and its 244 lines of tests. Nothing this
  project installs runs at Maya startup any more.

  Maya executes every `userSetup.py` on `MAYA_SCRIPT_PATH`, and a module's
  own `scripts/` directory is on that path — so since v1.23.2 the payload has
  shipped one, which recreated the shelf button on every launch. It was the
  clean version of the mechanism (inside the versioned payload, removed with
  the tool, unable to collide with anything, unlike the user's own
  `userSetup.py` that older installers wrote into — see `uninstall.py:132`,
  which still cleans that up). But it was still this tool's code running on
  every Maya start, for every user, whether or not they ever opened the
  panel, where a mistake pollutes somebody else's startup.

  The rule is now simple enough to state in a sentence: the `.mod` file puts
  the package on the path, and that is where the intrusion ends. `scripts:`
  is gone from `ControlMe.mod` — the userSetup was its only reason to exist.

  `rig-picker` had never shipped one; both repos now behave the same way.

  **What this costs:** a CLI install creates no shelf button, because
  creating one needs Maya. Install by dragging `install.py` into the viewport
  and the button is made as before; install from a shell and open the tool
  with `from control_me.launcher import load; load()`. Existing users lose
  nothing — their button's command carries no version, so it keeps working;
  it just stops repairing itself if they delete it.

## [1.52.0]

### Added

- Three guards around an update, brought over from `rig-picker`'s installer,
  which had them and this one did not:

  - `check_compatibility(maya_version, python_major, has_qt_binding)` refuses
    **before anything is copied**. An install that lands and then fails to
    import on the next Maya start gives the user nothing to connect the
    failure to. `install.py` asks the live Maya and shows the reason in a
    dialog; `install_module.py` can only check when `--maya` names a version,
    since it runs outside Maya.

    The supported table deliberately differs from rig-picker's: a Maya
    *newer* than any tested is allowed through as "expected". ControlMe uses
    only bundled Python, PySide and `maya.cmds`, so an unseen release is far
    likelier to work than not, and refusing it would block the tool on
    release day for no evidence. Maya 2021 and older are refused — they ship
    Python 2.

  - `validate_payload(modules_dir, version)` checks a finished copy: that the
    package is there and that its `__version__` matches the directory it
    landed in. `install_payload`'s ordering already stopped a *half-finished*
    copy from being pointed at; this catches the copy that completed and is
    still wrong.

  - `activate(modules_dir, version)` moves the `.mod` pointer, and only after
    `validate_payload` passes. It is also the **rollback path**: payloads
    install side by side under `<modules>/ControlMe/<version>/`, so returning
    to a previous version is one call and needs no reinstall. It refuses to
    overwrite a `ControlMe.mod` that ControlMe did not write.

  `install.py` and `install_module.py` now call `activate` instead of
  `write_mod_file` directly, so every install goes through the validation.

### Note

  The four-file layout is unchanged and stays that way on purpose: two
  installers because there are two audiences (an artist who drags a file into
  the viewport, a TD who scripts), plus `module/installer.py` holding the
  Maya-free logic so it can be unit-tested, and a `userSetup.py` that rebuilds
  the shelf button on every Maya start — which rig-picker has no equivalent
  for, since its button is created at install time only.

## [1.51.0]

### Removed

- Live icon refresh (`control_me/views/icon_refresh.py`, its tests and its
  wiring in `main_view.py`) — 281 lines plus a `QFileSystemWatcher` whose
  lifetime had to be managed by hand.

  It worked: overwriting a PNG from outside Maya updated the toolbar with no
  reload, verified live before removing it. It was removed because the
  benefit it was justified by mostly is not there. Its docstring argued that
  `launcher.reload()` "would steal focus and drop the current search
  filter/selection on every save" -- but `_save_settings` already persists
  geometry, splitter, thumbnail size, projection, every checkbox, mirror
  axis, move axes, group expansion and the multipliers. What a reload really
  loses is the search text, the selection and the scroll position, and none
  of those is typically in play while someone is redrawing a toolbar icon in
  Photoshop, which is the one scenario the feature existed for.

  What it cost was not just the lines. A `QFileSystemWatcher`'s
  notifications are driven by the OS, not by Qt object lifetime, so it kept
  firing after Maya tore the panel down and called setters bound to deleted
  C++ widgets -- which is why `stop_icon_refresh` and the `destroyed` wiring
  existed, and why "Internal C++ object already deleted" showed up in test
  runs. That whole hazard class goes with it.

  Redrawing an icon now takes what it took before: a double-click on the
  shelf button. The toolbar-group chevrons are unaffected -- they were never
  part of this, since they build a fresh `QIcon` on every expand/collapse.

## [1.50.0]

### Removed

- `control_me/_qt_stub.py` — 1554 lines of hand-written fake Qt, and the
  reason a green run locally meant something different from a green run in
  CI, which has always installed PySide6.

  Measured before removing: with real PySide6 installed, **nine tests that
  passed against the stub failed**. None was an application bug. Five
  asserted on the stub's own internals -- `btn._icon._pixmap`,
  `panel._layout.children` -- attributes real Qt does not have, so they could
  never have run against it; one said so in its own comment. Three asserted
  the end state of the jog bars' 180ms recentre animation synchronously,
  which only held because the stub's QPropertyAnimation finished the instant
  it started. One passed a hand-rolled event object to a filter that hands it
  to `QObject.eventFilter`, which rejects anything that is not a real QEvent.

  Two more problems only appeared once the stub was gone: building a `QIcon`
  with no `QApplication` alive **aborts the interpreter** rather than raising,
  and `QFileSystemWatcher.addPaths` silently ignores paths that do not exist,
  so `test_icon_refresh.py` had been watching invented paths and asserting
  against a watcher that had accepted nothing.

  All nine are rewritten against real Qt.

### Changed

- `control_me/compat.py` resolves Qt on first access (PEP 562) instead of at
  import. Most of the package never touches Qt -- `maya/operations`, `model/`,
  the installers and the scripting API only want `is_maya()` -- and making
  them all drag in PySide would mean the Qt-free half of the suite could not
  run without it either. **464 tests now run on `pytest` alone**, verified
  with PySide blocked at import.

  `ensure_maya_mock()` forces Qt to load before installing its mocks: PySide
  imports shiboken itself, so once `sys.modules["shiboken6"]` is a MagicMock
  any later `import PySide6` takes the interpreter down with no traceback.
  Import order used to make that safe implicitly; now it is explicit.

- README states the measured split rather than an assumed one. Note that
  `test_control_presenter.py` needs Qt: `control_presenter.py` imports
  `QtCore`, so this presenter layer is not Qt-free the way `rig-picker`'s is.

## [1.49.0]

### Added

- `control_me/api.py` — the tool's public scripting surface, with
  `docs/scripting-api.md` as its reference. Nine functions: ask the library
  (`shapes`, `shape`) and build with it (`create`, `replace`, `mirror`,
  `color`, `reset_color`, `save_snapshot`, `load_snapshot`).

  Unlike `rig_picker.api`, which reaches the live window because the picker's
  state lives in its UI, **this needs no window open**: the shape library is
  in SQLite and every operation acts on Maya's selection, so it runs in a
  plain `mayapy` batch as a pipeline step. Every Maya import sits inside the
  function that needs it, and `tests/test_api.py` walks the AST to keep it
  that way -- checked against the source, since outside Maya a
  "not in sys.modules" assertion passes no matter what the module does.

  An unknown shape name is a no-op, not an error: `shape` and `create` return
  `None`, `replace` returns `0`. That matches `ShapeService` underneath, so a
  caller handling `None` from one handles both; the cost lands on unattended
  code, which is called out in the module docstring and the reference.

  Deliberately excluded: editing the library (rename, delete, reorder,
  duplicate, combine) and per-CV nudging. Those are gestures, not pipeline
  steps -- leaving them out keeps the surface small enough to hand to someone
  who has never seen the code.

### Fixed

- `control_me/maya/scene_snapshot.py`'s own summary line contradicted the
  module it introduced. It advertised "shape + override color + local TRS"
  while the paragraph twelve lines below correctly stated that the
  transform's TRS is deliberately neither saved nor restored -- the transform
  belongs to the rig, and a snapshot writing positions back would fight it on
  every load.

  Caught by running the API against a live Maya rather than trusting the
  docstring: the restored control kept `tx = 999`, exactly as designed and
  exactly against what the first line claimed. The wrong half had already
  been copied into the new API and its reference before the check.

## [1.48.0]

### Added

- `docs/architecture.md` — the file-by-file map of the package: what each of
  the 35 modules *owns*, the four-layer diagram, and the known debt stated
  plainly rather than left for the reader to discover.

- `tests/test_documentation.py` keeps it honest, in both directions: it fails
  when a package module has no row, and when a row names a file that is gone.
  The second half is the one that misleads hardest -- a name that no longer
  exists reads as current until someone goes looking for it.

  This is not hypothetical. Run against the tree as it stood two releases
  ago, the ghost check fails on `main.py`, which sat in `AGENTS.md`'s
  structure block after the file was deleted. It scans `AGENTS.md` as well as
  `architecture.md` for that reason: both are the map, and both rot.

### Fixed

- `AGENTS.md` told every reader -- human or agent -- to import Qt from
  `app.compat`, in two places. The package has been `control_me` since the
  rename; `app` has not existed for a long time.

## [1.47.0]

### Added

- `log_environment()` records what the tool is running on, at startup:
  version, full Python version, the Qt binding actually loaded, the Maya
  version, platform and log path. This is the block that makes a report from
  someone else's machine actionable -- a bug that only happens on Maya 2022,
  or only under PySide2, is invisible without it, and asking afterwards
  rarely works. Previously only Python's short version and `sys.platform`
  were logged.

  `launcher._show` calls it, not `setup()`. `setup()` is idempotent: it
  returns early once the logger has a handler on the right path, which is
  every hot reload after the first, since the handlers live on the
  process-wide `logging` logger and survive purging `sys.modules`. Folded
  into `setup()` the banner printed once per Maya session and never again,
  so a reload-heavy session's log described an environment several reloads
  stale. It is called after the view import, so the Qt binding reported is
  the one actually loaded rather than a guess.

  `_qt_binding()` reads `sys.modules` rather than importing a GUI toolkit to
  write a log line, and names the headless `_qt_stub` explicitly when no
  PySide is loaded -- a bare "none loaded" there reads like a broken install.

- `log_shutdown()`, called from `ControlMe.closeEvent`. Its absence is the
  useful half: a log that stops mid-session says Maya went down with the
  panel open, which is a different bug from one that reports an error and
  exits.

- `set_debug(enabled)` raises or restores the console log level at runtime.
  Only the console handler moves -- the file handler is already at DEBUG, so
  the detail is always on disk; what this buys is seeing it in the Script
  Editor without opening the file. It needs no config file, so it behaves
  identically on Maya 2022 (Python 3.7) and 2025+, which is what the
  removed `config.toml` never managed.

  This closes the question left open in v1.44.0 about restoring configurable
  log levels.

## [1.46.0]

### Fixed

- The docked tab now shows the version that is actually running.

  `show_as_workspace_control`'s force-reload path deletes the
  `workspaceControl` and recreates it passing `label=f"{WINDOW_TITLE}
  v{VERSION}"`. But the control is created with `retain=True`, which puts its
  label in Maya's saved workspace layout -- and on re-creation Maya restores
  that saved label and discards the kwarg. `deleteUI` does not clear it
  either. Only an explicit `edit=True, label=...` writes a new one, which is
  why the `exists and not force_reload` branch already had to do exactly that.

  So after every version bump the tab kept advertising whichever version was
  installed when the layout was first saved, while the widget's own
  `windowTitle` was already correct. Found live in Maya 2026 showing
  `ControlMe  v1.23.7` twenty releases later -- a stale version in the one
  place a stale version is supposed to be noticed.

  `tests/test_maya_integration.py` grew three tests around a `cmds` fake that
  reproduces the retain rule as measured in Maya, rather than one that records
  kwargs and would have reported a label the panel never shows.

## [1.45.0]

### Removed

- `main.py` is gone; the Script Editor entry point is now an import.

  It only existed to bootstrap `sys.path` before handing off to
  `control_me.launcher`, and it paid for that with a hardcoded
  `REPO_FALLBACK = r"C:\repos\maya-control-tools-dev"` -- one developer's
  clone path, committed to the repo. The fallback was needed because pasting
  a file's *contents* into the Script Editor leaves `__file__` undefined, so
  the same file had to work two ways. Nothing tested that branch.

  The launch snippets now live in README.md, where the repo path is an
  obvious placeholder the developer edits in their own paste rather than a
  tracked default pointing at someone else's disk. Maya keeps Script Editor
  tabs between sessions, so it gets pasted once. This is how rig-picker
  already works.

  `control_me/launcher.py` is untouched: its purge-based reload, the
  close-the-panel-before-purging ordering, and `package_dir()` were never the
  problem.

### Fixed

- README documented a launch that could not work: `runpy.run_path("main.py")`
  used a *relative* path, resolved against Maya's working directory, which is
  almost never the repo.
- `control_me/logging_config.py`'s docstring pointed at `standalone.py`, a
  file that no longer exists, and `main.py`. Both replaced by the real
  caller, `control_me.launcher`.

## [1.44.0]

### Changed

- `config.toml` is gone; the app version now has a single source of truth.

  The file was only ever read on Maya 2025+. `control_me/config.py` needed
  `tomllib` (Python 3.11) or a pip-installed `tomli`, but ControlMe ships
  with zero pip installs, so on Maya 2022-2024 the loader silently returned
  `{}` and the app ran entirely on the hardcoded fallbacks next to each
  `_get()` call. Editing `config.toml` there did nothing, with no warning --
  and the version had to be kept identical in two places by hand, guarded by
  a regex test.

  Now `pyproject.toml`'s `[project].version` is canonical and
  `control_me/__init__.py`'s `__version__` mirrors it for the runtime, which
  is the convention Rig Picker already uses. `tests/test_project_metadata.py`
  fails if the two drift apart. `control_me/config.py` keeps every setting as
  a plain constant and re-exports `VERSION`/`AUTHOR` from the package, so no
  caller changed.

### Fixed

- The installer no longer produces a payload directory named `0.0.0`.

  `module/installer.py`'s `read_app_version()` parsed `config.toml` with the
  same tomllib/tomli chain and fell back to `"0.0.0"` when neither was
  available -- which was every Maya before 2025. Installing from those
  versions created `<modules>/ControlMe/0.0.0/` and wrote `0.0.0` into the
  `.mod` file. It now reads `__version__` out of `control_me/__init__.py`
  with a regex, needing no parser at all, and raises rather than inventing a
  version when the literal is missing.

## [1.43.0]

### Changed

- The Replace options button now matches Rig Picker's own dropdown style,
  built the same way and checked directly against Rig Picker's live
  window in this Maya session rather than approximated from memory:

  - Its menu-indicator is the small corner-fold glyph Rig Picker's own
    Create/Align buttons use (`resources/icons/ui/corner_fold.png`,
    copied from Rig Picker's own icon set), not Qt's plain triangle.
    Confirmed pixel-identical to Rig Picker's own button at native size.
  - The two checkboxes sit inside one padded panel widget (10px
    horizontal / 6px vertical margins) instead of two bare QWidgetActions
    with none -- Rig Picker's own dropdowns (its Align menu, inspected
    live) are built the same way, one content widget with its own layout
    margins. The old popup had its checkboxes 1px from the menu's edge;
    this one doesn't.
  - The button itself went from `QToolButton` back to a plain
    `QPushButton` with `setMenu()` -- the QToolButton was never required
    (a QPushButton owns a popup menu and draws its own restylable
    menu-indicator natively; Rig Picker's own buttons are plain
    QPushButtons), and dropping it also drops a whole widget class the
    Qt-less test stub had to carry for one caller.

  `load_stylesheet()` now resolves one `{ICONS_DIR}` placeholder in
  controlme.qss into an absolute path before applying it, since the
  corner-fold icon's `url(...)` needs a real per-install filesystem path
  the static .qss text can't otherwise reach.

## [1.42.0]

### Added

- `tests/test_combine_invariants.py`: sweeps every pair (C(13, 2) = 78) of
  the built-in shape catalogue through `combine_shapes` and checks each
  result against the invariants the two reported bugs violated -- nothing
  silently dropped, every source recentred on its own shared centroid, and
  every curve's geometry finite and non-degenerate. Regular unit tests
  each pin ONE known-bad case; this catches a FUTURE built-in added with
  bad data (no usable cv_data, a degenerate single-point curve, an
  accidental huge offset) the same way, instead of it shipping unnoticed
  the way "my_control 1 + dsds" and "Circle + Cube" did before either bug
  had a name. Runs headless, no Maya/DB required -- 234 cases, ~0.7s.

  Also swept the real live library by hand (52+ shapes, 1431 real pairs,
  many already past-combine multi-curve results) the same way: zero
  failures. Not part of the permanent suite -- that database is per-machine
  state, not checked into git -- but confirms the fix generalizes past the
  13 code-level built-ins this test covers.

## [1.41.0]

### Fixed

- Combining "Circle" with anything no longer silently drops it. "Circle"
  is the one built-in shape with no persisted `cv_data` -- it is built via
  `cmds.circle()` at creation time instead, for a mathematically exact
  round curve rather than a linear-CV approximation. Every other consumer
  of a shape's data goes through that fallback, but `combine_shapes` reads
  `cv_data` directly, so it contributed zero curves for Circle: a
  "Circle + Cube" result saved to the library as just a cube, mislabeled.

  `shape_curves(None, ...)` now returns a verified default circle curve
  instead of an empty list -- the captured object-space output of a real
  `cmds.circle()` call (11 CVs, 13 knots; a periodic curve's OpenMaya
  representation wraps the first `degree` CVs onto the end, which is why
  it is not the 8 CVs `cmds.ls('.cv[*]')` shows). Verified by feeding it
  back through `Control.create_from_db` and comparing to a live circle:
  identical arc length and bounding box.

  While tracking this down, `cmds.curve(periodic=True, ...)` turned out to
  need a knot vector matching that same wrapped-CV convention, not the
  simpler sequential one that satisfies its length check -- a hand-derived
  knot vector fails outright even at the correct length. Noted here since
  it very nearly looked like a second, separate reconstruction bug; it
  is not one, `Control.create_from_db` round-trips correctly given
  correctly-captured data.

## [1.40.0]

### Fixed

- Combine no longer produces broken-looking geometry when one of the
  library shapes has CVs stored far from its own local origin. A shape's
  CVs are captured exactly as they sat in the scene (`create_control_
  from_curves` has no recentring step), so nothing guarantees they are
  anywhere near local origin -- a control living high up in a rig commonly
  is not. Every OTHER path that places a shape into a scene compensates
  for this (`drop_controls_at_origin` explicitly recentres on drop;
  `Control.create_from_db` puts the pivot on the geometry via
  `centerPivots`), so a shape looks fine everywhere except Combine, which
  concatenated raw CV data with no such step.

  Reproduced with the actual reported case ("my_control 1" + "dsds"):
  the old combined result had a 21 x 137 x 7 bounding box (one curve near
  origin, the other ~130 units away); recentring each source on its own
  centroid before joining brings it to 5.5 x 13.3 x 2, both curves
  overlaid as one control. `shape_data.recenter_curves` does the shift,
  keeping a multi-curve source's own curves in their relative arrangement
  to each other and only translating the source as a whole.

## [1.39.0]

### Changed

- "Control color" is now visually separated from the rows above it in
  Control Settings: a thin 1px rule plus extra spacing, on top of (not
  replacing) the layout's normal 6px row gap. It reads as its own section
  -- viewport state, not a CV edit like Scale/Move above it -- rather than
  packed against Move's axes row with nothing to say so. No other row's
  spacing changed.

## [1.38.0]

### Added

- "Center on pivot" in the Move row: moves each selected control's SHAPE
  onto its own rotate pivot. All three axes, ignoring the axis gates.

  The panel's existing answer to a shape sitting off its pivot moves the
  pivot instead -- `create.py` calls `cmds.xform(centerPivots=True)` on
  everything it builds. That works while the control belongs to nobody,
  and stops being available once it is rigged: by then the pivot is what
  the animator rotates around and is usually constrained or driven, so the
  shape is the only half still free to move. "Scale from center" exists to
  work around the same misalignment -- scaling pivots on the transform, so
  an off-pivot shape flies away instead of resizing in place.

  Targets the rotate pivot read in object space, not the object origin.
  Those differ on any control carrying a non-zero pivot, which is exactly
  what `centerPivots=True` produces, and centring on the origin there would
  put the shape where the rotation does not happen.

  Snapshots before moving, like every other mutating operation, so Reset
  undoes it; already-centred controls are skipped rather than writing an
  undo entry that changes nothing.

### Not added

- A "Move together" toggle mirroring "Scale together". `Scale together`
  is meaningful because scaling has a pivot, and per-control versus shared
  centroid give different results. A translation has no pivot, so the two
  readings are the same offset and the checkbox would be a no-op.

## [1.37.0]

### Fixed

- The jog bars no longer slip out from under the cursor. Pressing outside
  the handle used to synthesize `press -> setValue -> release` and swallow
  the event, so no drag ever began: miss the handle -- 9px wide, measured
  live in Maya 2026 -- and you got a one-shot jump, after which the handle
  stopped following the mouse. A press anywhere on the groove now picks the handle up and
  drags from there, and press-and-release without moving still lands the
  single jump that behaviour was for.

  Two smaller causes went with it: within 6px of the handle the press now
  grabs it where it is instead of jumping, and once the press is taken
  only the cursor's x counts -- straying vertically off a 20px-tall widget
  mid-drag no longer ends the gesture.

- Clicks land on the value they point at. The old mapping measured against
  the widget's full width rather than the groove minus the handle, so
  every click was slightly off and the extremes were unreachable.

### Changed

- The Move slider covers 3 scene units across its travel instead of 1
  (`SLIDER_UNITS_PER_SPAN`), and its Settings multiplier defaults back to
  1x. The travel is the same as before -- the 3 simply moved out of the
  multiplier and into the base -- but "1x" now means "no amplification"
  in both halves of the dialog, where Move's used to mean "a third of the
  useful travel".

- Move's axis picker is labelled "Axes", matching Scale. It has taken
  combinations (`"x"`, `"xz"`, `"xyz"`) since the pickers were unified;
  the singular label outlived the one-axis-at-a-time behaviour.

- "Replace name" and "Replace color" moved from Control Settings to a
  popup on a small arrow attached to the Replace button, without the
  sentence that used to sit next to each. They only apply at the moment you press
  Replace, so a permanent block at the bottom of the panel was paying
  standing height for a momentary setting, and the prose repeated what
  each checkbox's tooltip already said.

  The checkboxes are carried into the popup by `QWidgetAction` rather than
  rebuilt as checkable QActions, so the replace call, QSettings and the
  icon watcher keep reading the same widgets -- no second source of truth.

  The arrow is a filled triangle, not the chevron PNG the collapsible
  toolbar groups use: zoomed 5x in Maya the two were the same glyph, and
  at a group's right edge this one read as "collapse the next group". It
  also shares a zero-spacing container with the Replace button, since the
  group's own 10px spacing otherwise left it floating between the two.

## [1.36.0]

### Removed

- The two "Re-centre" checkboxes from Settings, along with the QSettings
  keys (`recentre_on_selection`, `recentre_at_ends`) that persisted them.
  Both behaviours are unconditional now; nothing about how the jog bars
  feel has changed, since both defaulted to on.

  Neither OFF state was a preference. A jog handle's position is a reading
  taken against the selection and the travel it was captured on -- "this
  much bigger than when you selected them", "this far from where the CVs
  were". Leaving it in place across a selection change made the panel
  display an edit that was never applied to the controls now selected, and
  the sibling case (`_on_move_axis_changed`, re-centring when the picked
  axes change) had always been unconditional for exactly that reason.

- `MainMenuBar`'s `_resolve_action` / `findChildren` workaround, and with
  it the `is_recentre_*` / `set_recentre_*` accessors and both QActions.
  That machinery existed solely so this settings state could be read back
  safely from a Maya selection callback once the menu bar was docked in a
  workspaceControl, where shiboken can mark a cached Python wrapper deleted
  while the QObject lives on. No state left to read, no workaround needed --
  `menu_bar.py` drops from 130 lines to 39.

- `SettingsDialog`'s `menu_bar` argument and its `_bind` method. The dialog
  bound nothing else to the menu bar, so both became empty.

### Added

- Tests pinning both behaviours now that no setting guards them:
  `test_selection_change_recentres_both_bars` and
  `test_releasing_at_an_end_restarts_the_travel` in `tests/test_main_view.py`.

## [1.30.4]

### Changed

- Redrew the Create icon (corner brackets + arrow), the first real
  round-trip through the end-to-end Photoshop pipeline: drawn, saved,
  auto-exported by `dccicon_auto_export.jsx`, picked up live by the
  icon watcher — no manual step anywhere in that chain.
- Added `control_me/resources/icons/mirror/reset.png`: a first pass at
  a Reset icon, exported the same way. Not yet wired into the UI —
  `reset_color_btn` still uses Maya's own `:/refresh.png` — and worth
  treating as a placeholder rather than final art: a solid silhouette
  with no interior detail, drawn mainly to confirm the pipeline
  produces a usable file end to end.

## [1.30.3]

### Fixed

- The icon live-refresh watcher (v1.29.1) kept running after Maya tore
  the panel down (`workspaceControl` repopulation does
  `setParent(None)` + `deleteLater()`), because a `QFileSystemWatcher`'s
  notifications are OS-driven and don't stop just because the widgets
  they used to update are gone. In practice: as soon as the real
  Photoshop automation exported an icon for the first time, this
  spammed the log with `RuntimeError: Internal C++ object ...
  already deleted` — once per file-backed icon, on every future save,
  for the rest of the Maya session (it never crashed anything; each
  icon's setter call was already wrapped in its own try/except).
- `control_me/views/icon_refresh.py` gains `stop_icon_refresh()`,
  wired to the panel's `destroyed` signal exactly like the existing
  scriptJob cleanup a few lines above it — disconnects the watcher's
  signals and schedules it for deletion the moment the panel goes away,
  so no notification arriving after that point ever reaches a setter
  again.
- Verified with two tests: one confirms `stop_icon_refresh()` itself
  silences a watcher (a regression check — fails without the fix), the
  other confirms `main_view.py` actually calls it when `destroyed`
  fires. The headless Qt stub gained `QObject.deleteLater()` and a real
  `disconnect()` on its signal stub to make both testable.

## [1.30.2]

### Changed

- Dropped "ControlMe" from every name in the shared Photoshop engine
  (`dcc-environment/photoshop/`) — it's shared infrastructure, meant for
  any project, so nothing installed once and globally in Photoshop's
  own Scripts folder should carry the name of whichever project
  happened to need it first. Renamed with a neutral `dccicon_` prefix:
  - `controlme_engine.jsxinc` → `dccicon_engine.jsxinc`, and its four
    callers (`setup_icons`, `export_icons`, `auto_export`,
    `check_structure`) the same way.
  - The internal global `CONTROLME_ICON_MANIFEST` → `DCCICON_MANIFEST`;
    the schema string `"controlme-icons-v1"` → `"dccicon-manifest-v1"`.
  - The manifest filename every hook looks for: `controlme-icons.jsxinc`
    → `dccicon-manifest.jsxinc`. This repo's own manifest, produced by
    `scripts/build_photoshop_scripts.py`, renamed to match.
  - User-facing `alert()` text in the engine no longer says "ControlMe"
    either.
- Re-verified: both Node harnesses against the renamed engine, and a
  new end-to-end check loading the actual renamed engine together with
  this repo's actual renamed manifest — confirms the two still resolve
  each other correctly, not just individually.

## [1.30.1]

### Changed

- Moved the generic Photoshop engine (`controlme_engine.jsxinc` and its
  four callers) out of this repo entirely, into the sibling
  `dcc-environment/photoshop/` — it has no per-project data, so it has
  no reason to be generated by, or live inside, any one project. This
  repo now only produces its own `controlme-icons.jsxinc` manifest.
  `scripts/build_photoshop_scripts.py` shrank accordingly. See
  `dcc-environment/photoshop/README.md` for the (one-time, still
  unchanged) Photoshop install steps.
- Re-verified both Node harnesses (the layer-tree logic and the
  no-manifest/wrong-filename gate) against the engine at its new
  location — same files, same results.

## [1.30.0]

### Changed

- Rebuilt the Photoshop automation as a generic **engine + per-project
  manifest**, replacing the four scripts generated with this repo's
  absolute paths baked in. Photoshop-side setup (Presets/Scripts +
  Script Events Manager) is now done ONCE, ever, and works unchanged
  for any future project that carries its own manifest — nothing to
  reconfigure per repo.
  - `scripts/photoshop/engine/` — installed once, has no per-project
    data: `controlme_engine.jsxinc` (shared logic) plus
    `controlme_setup_icons.jsx`, `controlme_export_icons.jsx`,
    `controlme_auto_export.jsx` (Save hook), `controlme_check_structure.jsx`
    (Open hook).
  - `control_me/resources/icons/controlme-icons.jsxinc` — this repo's
    own data (icon list, canvas size), versioned in git beside
    `icons.psd`. A different project carries its own instead.
  - Every hook's first move is `controlme_manifestForDocument()`: look
    for a manifest next to the document just saved/opened, and check
    its filename against what that manifest declares. No manifest, or
    the wrong filename, and the hook does *nothing* — opening or
    saving any unrelated `.psd`, anywhere, is a complete no-op. That is
    what makes installing the engine once, globally, safe.
  - ExtendScript has no native `JSON.parse` (confirmed against Adobe's
    own forums — it's ES3, and JSON was never backported). The
    manifest sidesteps that instead of adding a JSON polyfill: JSON
    syntax is a valid subset of a JS object literal, so the manifest
    is `var CONTROLME_ICON_MANIFEST = {...};`, loaded via
    `$.evalFile()` — the same mechanism ExtendScript's own `#include`
    has always used for sharing globals across files.
  - No absolute, machine-specific paths anywhere in the manifest: a
    reference PNG's location is derived the same way an exported one's
    is (`<manifest's folder>/<category>/<name>.png`), not stored, so
    cloning this repo to a different path or machine needs no
    regeneration.
- Verified against the actual generated files (not a hand-retyped
  copy) with a Node harness: `controlme_findChild` / `isRedrawn` /
  `findMissingGroups` against fake layer trees, and
  `controlme_manifestForDocument`'s no-manifest / wrong-filename /
  unsaved-document / matching cases against a fake filesystem — the
  exact gate this change was for.

## [1.29.1]

### Added

- ControlMe's file-backed toolbar icons (Create, Replace, Duplicate,
  Remove, the two Replace-options checkboxes, and the window icon) now
  refresh live when their PNG changes on disk — redrawing an icon and
  saving in Photoshop shows up in an already-open panel without a manual
  `launcher.reload()`. `control_me/views/icon_refresh.py` installs a
  `QFileSystemWatcher` per panel, watching both each file and its
  containing directory (a directory-level fallback for the OS silently
  dropping a per-file watch, which some applications trigger by
  replacing a file's inode rather than writing into it).
- Deliberately lighter than `launcher.reload()`, which rebuilds the
  whole panel — that would steal focus and drop the current search
  filter/selection on every Photoshop save, worse than the manual step
  it would replace. This only re-applies the icon(s) affected.
- The toolbar-group chevrons already re-read their file on every
  expand/collapse and needed no changes.
- Verified in Maya: overwriting `create.png` with different pixel data
  while the panel was open updated the button's pixmap to match, with no
  reload — checked pixel-for-pixel against the new file, not just that
  something changed.

## [1.29.0]

### Added

- `scripts/check_icon_ink.py` — measures every icon's mean alpha and
  opaque coverage, cropped to its own bounding box so padding can't
  dilute the number, and flags anything reading as an outline with a
  hollow interior rather than a solid silhouette (the class of problem
  the Create icon's v1.28.2 redraw fixed). Exit code reflects the
  result, so it's callable from a script or a periodic check, not just
  read by a person.
- Run today, it flags 6 of 9 icons below 60% coverage, `create.png`
  included at 57.3% — a real, if borderline, result: its circle
  dominates the bounding box while the plus/arrow occupy a small
  fraction of it, not the same hollow-outline problem the six 1254x1254
  legacy icons still have.

## [1.28.3]

### Added

- `scripts/photoshop/check_structure_icons.jsx` — the other half of the
  automation: attached to Photoshop's "Open Document" event, it warns
  (once, with an alert) if an icon group is missing when `icons.psd`
  opens — most likely renamed by hand, which `export_icons.jsx` could
  otherwise only report as "not redrawn", indistinguishable from simply
  not having drawn it yet. Silent when the structure matches.
- Both hooks now share one `isIconsDocument()` path guard, moved into the
  common preamble.

### Investigated

- Whether icons could export on Close instead of Save: no. Photoshop's
  own "Close Document" Script Events Manager event fires *after* the
  document is already gone — `activeDocument` isn't available — so
  there is nothing left to read pixels from by the time it runs. Ctrl+S
  while working is what both hooks rely on; closing via the "save
  changes?" prompt does not trigger either one (per Adobe's own known
  issue on that path skipping the Save event too).

## [1.28.2]

### Changed

- Redrew the Create icon (blue circle + plus + arrow), replacing the
  shapes-trio version from v1.25.0. Drawn and exported through the icon
  authoring pipeline added in v1.25.0.

## [1.28.1]

### Changed

- "Create Control" toolbar button retitled **Create Control from
  Selection**, with its tooltip spelling out every selection it accepts
  — curve transforms, mesh edges, faces, vertices, or a whole mesh
  object — and that curves take priority when both are selected. The
  underlying behaviour is unchanged.

## [1.28.0]

### Added

- `scripts/photoshop/auto_export_icons.jsx` — the icon export, wired to
  Photoshop's own Save instead of run by hand. Attach it once via
  `File > Scripts > Script Events Manager` on the "Save Document" event
  and every Ctrl+S in `icons.psd` exports whatever was redrawn, no dialog.
  A path guard makes it a no-op for any other document, so it's safe to
  attach globally rather than something to remember to detach. Results go
  to `control_me/resources/icons/_photoshop_export.log`; a real failure
  still pops an alert. `build_photoshop_scripts.py` now generates and
  prints setup instructions for all three `.jsx` files together.

### Changed

- `export_icons.jsx`'s export logic is now a shared block reused by both
  the interactive script and the new automatic one, so a fix to how an
  icon is exported can't apply to only one of them.

## [1.27.1]

### Fixed

- `setup_icons.jsx` would not run: Photoshop rejected it with *"Illegal
  use of reserved word 'native'"*. ExtendScript is ES3, which reserves a
  set of words later JavaScript never used, and the generated icon list
  had `native` as a bare object key. Keys are now quoted, and that field
  is emitted as `fixedSize` so reading it back cannot reintroduce the
  error either.
- The generator now scans everything it emits for ES3 reserved words and
  refuses to write a file that uses one. Nothing downstream catches this
  class of error — a JavaScript linter runs at ES5 or later, where these
  are ordinary identifiers — so it looked valid right up until Photoshop
  refused it in a dialog naming only a line number.

## [1.27.0]

### Fixed

- **Scene snapshots silently dropped controls that shared a short name.**
  Entries were keyed by short name while building the file, so two
  controls called the same under different parents — left/right groups,
  two characters in one scene — collapsed onto one entry and only the
  last reached disk. No error, no warning; the control was simply absent
  from a backup nobody would check until they needed it. Entries are now
  keyed by full path.
- Loading those same duplicates reported them as ambiguous and skipped
  them. They now resolve by identity or full path.

### Changed

- Snapshot format is now **v2**: each entry records the control's `uuid`
  and full `path` alongside its `name`, and loading tries UUID → full
  path → exact name → same name in another namespace. A name is user
  data that changes whenever somebody renames something; a UUID is
  identity. This means a control renamed since the save is still found,
  and a snapshot taken from `charA:` can be applied to `charB:` — which
  matters because Maya renames a namespace on its own when a rig is
  referenced twice.
- The namespace step is deliberately last, so it can never take over a
  control that any earlier step already matched, and `LoadResult` now
  reports how each control was found. Anything matched loosely is also
  logged as a warning.
- **v1 snapshots still load**, and saving over one upgrades it in place
  rather than duplicating every control it already held.

## [1.26.0]

### Added

- **Move** row in Control Settings: offset the selected controls' CVs
  along one object-space axis, with the same jog-bar feel as Scale — one
  undo chunk per drag, a distance field for exact values, and a reset
  that restores just that axis. Only the CVs move, so the transform, its
  pivot and everything driving it are untouched, the same guarantee
  Scale and Rotate already make.
- The axis picker is exclusive, unlike Scale's checkboxes. Scaling
  several axes at once is the common case; offsetting two at once only
  moves the shape diagonally, so picking a second axis releases the
  first.

### Fixed

- Settings saved during the restore itself could overwrite settings not
  yet restored. Restoring a widget makes it emit its own change signal,
  and several of those are wired to `_save_settings`, which then wrote
  the defaults of every widget still waiting to be read. The failure was
  silent and depended on restore order, so adding a setting could break
  an unrelated one; saving is now a no-op until the restore completes.

### Changed

- The headless Qt stub now delivers a close event from `close()`, gained
  `QPropertyAnimation`/`QEasingCurve`/`QAbstractAnimation`, checkable
  `QPushButton`, `QButtonGroup` and `QDoubleSpinBox`. The close event in
  particular means teardown paths — saving settings, freeing scriptJobs,
  closing an undo chunk left open by an interrupted drag — are reachable
  from a test for the first time.

## [1.25.0]

### Added

- An icon authoring pipeline, so redrawing an icon no longer means
  clicking through an export dialog once per icon:
  - `scripts/build_icons_kra.py` builds `icons.kra` from a declarative
    spec — one group per icon, holding an empty layer to draw on over a
    reference copy of the icon it replaces. The structure lives in
    version control as data, so the working file can be rebuilt.
  - `scripts/export_icons.py` exports every redrawn icon in one run and
    can reload ControlMe in Maya afterwards. Icons that still hold only
    reference art are skipped, so it is safe to run at any point.
  - `scripts/krita_export_icons.py` does the same from inside Krita, for
    binding to a shortcut with the Ten Scripts plugin.
  - `scripts/build_photoshop_scripts.py` generates two ExtendScript
    files from that same icon list, for authoring in Photoshop instead:
    one creates or syncs `icons.psd`, the other exports it. Generated
    rather than hand-written so they cannot drift from the spec, and
    idempotent so re-running only ever adds what is missing.

### Changed

- Redrew the Create icon as solid shapes. The previous artwork was an
  outline with a hollow interior, which cost it most of its ink at the
  26px the toolbar draws it at: mean alpha went from 96 to 193, and
  opaque coverage from 38% to 76%.
- `icons.kra` is now the 256x256 working document the pipeline builds.
  The file it replaces was an A4 print canvas whose every layer was
  empty — nothing was lost.

## [1.24.8]

### Fixed

- A scale-slider drag session can no longer strand an open Maya undo
  chunk. The session opens the chunk on `sliderPressed` and closes it on
  `sliderReleased`, so a missing release event left the chunk open for
  the rest of the Maya session, breaking Ctrl+Z globally. Two paths are
  now covered: `scale_drag_start` closes any session still open before
  starting a new one, and `MainView.closeEvent` ends an active drag when
  the panel is torn down mid-gesture.

## [1.24.7]

### Changed

- Renamed `control_me/logger.py` → `logging_config.py`, matching Rig
  Picker's own file for the same concept — the last of the folder/file
  naming mismatches between the two projects found in today's
  comparison. Kept ControlMe's existing internal pattern (a shared `log`
  singleton other modules import, `setup()`) rather than adopting Rig
  Picker's different per-module `getLogger(__name__)` approach — that's
  an architecture change, not a naming one, and wasn't part of what was
  asked for.

  No behavior change. Every import updated across `control_me/`,
  `tests/`, and the folder listings in `AGENTS.md`/`README.md`.

  Verified in Maya 2026: reload succeeds, and a real log line was
  written through `control_me.logging_config.log` to the actual log file
  on disk.

## [1.24.6]

### Changed

- Removed `control_me/core/`. Its Maya-touching files (`control.py`,
  `control_creation.py`, `om2_utils.py`, `scene_snapshot.py`, `color.py`,
  `operations/`) moved to a new top-level `control_me/maya/`; its pure
  files (`shape_data.py`, `shape_service.py`, `shapes.py`) joined the
  existing `control_me/model/`. Matches Rig Picker's own top-level
  `maya/`/`model/` split exactly (not nested under a `core/`), rather
  than a smaller `core/maya/` + `core/data/` version that would have
  been less faithful to it — part of keeping every app's folder layout
  similar enough to work from a single template, not sharing code
  between the two projects.

  No behavior change. `control_me/maya/` is now the only place
  `maya.cmds`/`OpenMaya` gets imported; `control_me/model/` is pure logic
  with no Maya import anywhere, making the MVP boundary a folder
  boundary rather than something you have to already know.

  Verified in Maya 2026: reload succeeds, and a real control was created
  through `control_me.maya.operations` (`drop_controls_at_origin`) and
  colored through `control_me.maya.color` — not just that the modules
  import, that the moved code actually runs against a live Maya session.

## [1.24.5]

### Changed

- Renamed `control_me/presenters/` → `presenter/` and `control_me/models/`
  → `model/` (singular), to match Rig Picker's own folder naming — part
  of keeping the two sister projects' structure similar enough that
  switching between them doesn't mean learning two different layouts.
  No behavior change; every import updated (`main_view.py`,
  `groups_view.py`, `images_view.py`, and their tests).

## [1.24.4]

### Changed

- The installer now installs each version into its own directory,
  side by side (`<modules>/ControlMe/<version>/`), and only repoints
  `ControlMe.mod` at the new payload once the copy has fully
  succeeded. A failed or partial install (disk full, interrupted copy)
  now leaves the version that was already working untouched and still
  loading, instead of leaving a half-written install in place. Modeled
  on Rig Picker's own installer, scaled down: no compatibility-check or
  uninstall-manifest layer, just the core payload-then-pointer ordering.

  `module/installer.py` gained `payload_dir`, `install_payload`,
  `installed_versions`, and `active_version`. Uninstalling is
  unaffected — it already removed the whole `ControlMe/` folder
  regardless of what's inside it.

  Verified with a test that fails when the ordering is reversed
  (`write_mod_file` before `install_payload`): with a real failure
  injected into `shutil.copytree`, the previously-active version stayed
  active and installed.

## [1.24.3]

### Changed

- "Settings" now opens a window instead of dropping down a menu, on
  request to match Rig Picker's own Settings dialog. Rig Picker's version
  uses a sidebar of categories over several pages (Maya-Preferences
  shaped); ControlMe's handful of settings today (two checkboxes and a
  scale-step choice) don't need one yet, so this is one page, no sidebar
  — the point being matched is "Settings opens a window", not the
  category chrome around it.

  `SettingsDialog` (new, `views/settings_dialog.py`) is non-modal and
  built once — closing it hides rather than destroys it, the same
  "nothing to commit, nothing to discard" shape the old live-applying
  menu already had. Its checkboxes and combo are two-way bound to the
  very same `QAction`s the old menu items were
  (`recentre_on_selection_action` / `recentre_at_ends_action` /
  `scale_step_group`) rather than owning any state of their own, so
  QSettings persistence and the presenter don't have to learn about a
  second source of truth.

  Verified against the live docked panel in Maya 2026: triggering the
  action shows the dialog, toggling its checkbox drives the real
  underlying setting, and closing hides the window without destroying it.

## [1.24.2]

### Added

- Drag-to-reorder the shape library, persisted to the database. Only in
  the outliner (the left text panel) — the icon grid already drives its
  own manual drag out to the Maya viewport (`_DraggableList`, deliberately
  left off Qt's built-in drag machinery so that gesture doesn't compete
  with a reorder), so the two would fight over the same mouse gesture on
  the same widget. The outliner has no drag behavior of its own, so Qt's
  native `InternalMove` drag-and-drop reordering can be used there
  directly. A drag in the outliner reorders the icon grid to match too.

  Turned off while a search filter is active: the visible rows are then a
  subset of the library, and a drag within that subset doesn't correspond
  to a real position in the full order.

  `database/manager.reorder_shapes` sets `sort_order` from a complete
  ordered list of names — `sort_order` already existed as a column
  (`duplicate_shape` already relied on it to insert a copy right after
  its source); this is the first thing to let a person set it directly.

  Verified against the real database in Maya 2026, including that the
  new order survives a full reload of the panel — the same reorder swap
  applied, reloaded from scratch, and read back unchanged, confirming
  it's genuinely persisted rather than only held in the open panel's
  memory.

## [1.24.1]

### Added

- "Scale together" checkbox in Control Settings. With 2+ controls
  selected, scaling now pivots the whole selection on one shared
  centroid instead of each control resizing about its own pivot/centroid
  independently. Takes priority over "Scale from center" when both are
  checked and more than one control is selected; with a single control
  there is only one pivot either way, so it has no effect there and
  falls back to the existing per-control behavior.

  The shared centroid is computed in world space
  (`_scale_cvs_about_shared_world_centroid`, `core/operations/cv_ops.py`)
  rather than each control's own object space, since combining several
  controls' CVs into one center only means the same thing across
  controls that may each have a different orientation or scale if it's
  done in a common frame.

  Verified with real curves in Maya 2026, checked against hand-computed
  expected positions rather than just "it ran without error": two
  2-point curves at x=[0,2] and x=[10,12], scaled together by 2x on X,
  land at exactly x=[-6,-2] and x=[14,18] — the shared centroid (x=6)
  stays fixed and both curves move relative to it, not their own
  individual centers. Confirmed through all three call paths
  (`scale_selected_cvs`, `ScaleDragSession`, and the helper directly),
  and confirmed the single-selection case correctly falls back to
  ordinary per-control scaling.

## [1.24.0]

### Added

- "Combine" context-menu action: select 2+ library shapes and merge
  their curves into one new multi-curve shape. Enabled only with 2 or
  more shapes selected; disabled (not hidden) otherwise, so the action
  stays discoverable rather than vanishing depending on selection.

  Each source can itself already be single- or multi-curve, so combining
  a 2-curve shape with a 1-curve shape yields 3 curves, not a
  shape-of-shapes. `shape_curves()` (new, in `core/shape_data.py`)
  normalizes any of the three stored cv_data formats into the flat
  per-curve list `save_custom_shape`'s `shapes_data` already expects.

  A source shape with no explicit CV data (the built-in circle is a
  native Maya circle, stored with `cv_data = None`) contributes zero
  curves rather than erroring — confirmed against the real database:
  combining Circle with Square produced a result containing only
  Square's curve, which is correct given Circle has no curve data to
  contribute, but worth knowing if a combine looks like it "lost" a
  shape.

  Verified against the real database in Maya 2026: combining Square with
  Triangle 1 (both have explicit CVs) produced a genuine 2-curve v2
  shape, persisted under a name/label built from both sources.

## [1.23.10]

### Changed

- Renaming several selected library shapes at once now prompts once for
  a base name and numbers each shape from it (Name 1, Name 2, ...),
  instead of Qt's inline editor only ever renaming the single
  right-clicked item — reported by hand as "I type one name and every
  selected control changes to that same name." A single selection is
  unaffected: it still starts ordinary inline text editing.

  Verified against the real database in Maya 2026: renaming two selected
  shapes produced two distinct entries with incrementing names, both
  persisted.

## [1.23.9]

### Fixed

- Duplicating a library shape now places the copy right next to the
  shape it came from, instead of always at the end of the library.
  `duplicate_shape` in `database/manager.py` already inserted the new
  row right after the source in `sort_order` — the UI's granular update
  (`add_shape_item`, used to avoid re-rendering every icon on every
  duplicate) ignored that and always appended. `add_shape_item` now
  takes an optional `after_key` and inserts at that position in both the
  icon grid and the outliner; `ControlPresenter.duplicate_shapes` returns
  the source key alongside the new one so the view knows where to put it.

  Verified against the real database in Maya 2026: duplicating a shape
  midway through a 25-item library placed the copy immediately after it,
  in both panels, with the count updated correctly.

## [1.23.8]

### Fixed

- Dragging several selected shapes into the viewport no longer loses the
  selection *during* the drag, before the drop even happens. Reported by
  hand: the highlighted icons visibly cleared mid-gesture.

  A real drag delivers many small `mouseMoveEvent`s before crossing
  `QApplication.startDragDistance()`, not one big jump — v1.23.6 and
  v1.23.7 were tested and verified against a single big jump, which
  never exercised this path. Every one of those small moves used to fall
  through to Qt's own `QAbstractItemView.mouseMoveEvent` via `super()`,
  since this view leaves `dragEnabled` off and drives its own drag
  separately. That default per-pixel handling can narrow an existing
  multi-selection on its own, well before this method ever decides a
  real drag has started. These moves are now swallowed outright instead
  of being delegated, so Qt's own item-view logic never touches
  selection during the pre-drag portion of the gesture.

## [1.23.7]

### Fixed

- Dragging several selected library shapes into the viewport no longer
  clears the selection down to one item afterward. The synthetic
  `mouseReleaseEvent` sent right after `QDrag.exec_()` (needed to clear
  Qt's rubber-band state, since the drag's own press never got a matching
  release) goes through Qt's *default* release handler, which treats it
  as an ordinary click and collapses a multi-selection — confirmed
  against real PySide6 in Maya: 2 selected items dropped to 1 right after
  that release, every time. The dragged selection is now snapshotted
  before the release and restored right after.

  `v1.23.6`'s create-multiple fix itself was already correct — a
  multi-key payload does create one control per key — but this made it
  easy to mistake "the library selection changed" for "only one shape
  was actually created," since the visible symptom looked the same at a
  glance.

## [1.23.6]

### Fixed

- Dragging several selected library shapes into the Maya viewport now
  creates one control per selected shape. The drag previously only ever
  read the single item under the cursor and ignored the rest of the
  selection — `_create_control_from_drop` and everything below it
  already expected and handled a multi-key payload; only the drag's
  starting point in `images_view.py` was still hard-coded to one item.

  Kept today's positioning behavior unchanged: every created control is
  still centred at world origin (0, 0, 0), same as a single-item drop —
  separating multiple controls automatically is a follow-up, not part of
  this fix.

  The selection logic is split into `_DraggableList._drag_keys()`,
  tested directly rather than through `QDrag.exec_()` (which blocks
  waiting for a drop target and cannot run headless). Verified end to
  end in Maya: dragging two selected shapes creates two transforms in
  the scene, not one.

## [1.23.5]

### Fixed

- Reading or writing the two "Re-centre..." Settings actions, or the
  ticked scale-step preset, no longer crashes with
  `RuntimeError: Internal C++ object (PySide6.QtGui.QAction) already
  deleted` once the panel is docked in a Maya workspaceControl. This hit
  every Maya selection change (`_on_scene_selection_changed`) and every
  settings save (`_save_settings`, and by extension collapsing/expanding
  any toolbar group, since that saves settings too).

  Root cause, confirmed in Maya rather than assumed: the QAction objects
  created in `MainMenuBar.__init__` stay genuinely alive once docked —
  their original signal connections keep firing — but shiboken
  independently marks the *Python wrapper* cached on
  `self.recentre_on_selection_action` etc. as deleted. A fresh wrapper
  for the exact same live QAction, obtained via `findChildren`, remains
  valid. `MainMenuBar` now exposes `is_recentre_on_selection()` /
  `is_recentre_at_ends()` / `set_recentre_on_selection()` /
  `set_recentre_at_ends()`, each resolving a live wrapper on every call
  instead of trusting the one cached at construction time, and
  `scale_step()` / `set_scale_step()` now read the ticked preset through
  `QActionGroup.actions()` / `checkedAction()` for the same reason. The
  headless test stub has no such staleness (nothing there is backed by
  real C++ objects), so the lookup falls back to the cached attribute
  when the live-tree search comes up empty.

  Verified in a live docked panel: the exact four call sites that used to
  raise now run clean, including a real group-collapse round trip, while
  the originally cached wrapper remains provably invalid throughout —
  confirming the fix routes around the corruption rather than
  coincidentally avoiding it.

## [1.23.4]

### Fixed

- Collapsing a toolbar group now hides its label along with its buttons,
  leaving a bare chevron behind — the same shape Rig Picker's disclosure
  groups have. The label used to live outside the collapsible container
  and stay standing, which is what the module's own docstring claimed
  mirrored Rig Picker while actually diverging from it: there, the label
  is a child of the widget its toggle hides. A collapsed group is now
  identified by its chevron's tooltip rather than by standing text.

  Verified against real PySide6 in Maya, not just the test stub, since
  the two differ on how a hidden parent affects a child's own
  `isHidden()`/`isVisible()`: collapse hides the label, expand brings it
  back — a child hidden in its own right would not have reappeared with
  its parent, which is why the label is explicitly re-shown on expand
  rather than relying on Qt's visibility propagation.

## [1.23.3]

### Changed

- `load()` and `reload()` now report which copy of the package they
  loaded, both in the log and in the value the shelf button prints. A
  module install, a repo clone and an older clone can all be importable
  at once, and `sys.path` order decides which one wins — so "why don't I
  see my changes?" was previously unanswerable from the UI.

## [1.23.2]

### Fixed

- The shelf button is given a resolvable icon path. It carried the bare
  name `controls_tool.png`, which only resolves through the
  `XBMLANGPATH` entry a module install adds; running from a repo clone,
  or installing while Maya is already open, left Maya drawing an empty
  button without reporting anything.

## [1.23.1]

### Changed

- One shelf button instead of two: single click opens the panel, double
  click reloads it. Maya fires the single-click command on the first
  click of a double click as well, so a double click runs `load()` and
  then `reload()` — harmless, since the reload rebuilds the panel either
  way.
- The button's annotation now doubles as its tooltip and spells out both
  clicks, so the reload is discoverable rather than hidden.
- Both installers remove the standalone Reload button added in v1.23.0,
  but only when its command is unmistakably ours.

## [1.23.0]

### Added

- `control_me.launcher` with `load()` and `reload()`. The shelf buttons
  and `main.py` now share one implementation instead of each carrying a
  copy of the logic, so fixing the reload no longer means re-creating a
  shelf button by hand.
- A second shelf button, **Reload**, created alongside the existing
  ControlMe button by both installers.

### Changed

- `reload()` deletes the workspaceControl *before* purging
  `control_me.*` from `sys.modules`. The other order leaves Maya
  destroying widgets whose classes are no longer importable, which takes
  the application down rather than raising — there is a test pinning the
  ordering.
- `main.py` is now a thin wrapper: find the repo, put it on `sys.path`,
  delegate to the launcher.

### Fixed

- Neither installer will overwrite a shelf button whose command points at
  another tool. Both matched on the `ControlMe` annotation alone, and
  duplicating a shelf button copies its annotation — so a duplicate that
  had been re-pointed at a different tool was a candidate for being
  silently overwritten on every Maya startup. The command now has to look
  like ours as well.

### Note

- Installation still does not touch the user's own `userSetup.py`. The
  only `userSetup.py` involved ships inside the module and is picked up
  through the `.mod` file's `scripts:` entry.

## [1.22.10]

### Fixed

- Toolbar group chevrons render at their native 7x20 instead of being
  squeezed into a 10x10 square. `QIcon` preserves aspect ratio, so the
  square size scaled them to fit by height and halved them; with glyphs
  3px and 4px wide, that put one of them on a sub-pixel width where
  antialiasing nearly erased it — which is why the collapsed chevron
  looked smaller than the expanded one.

## [1.22.9]

### Fixed

- The console log handler is no longer suppressed by handlers belonging
  to other tools. `setup()` checked whether *any* `StreamHandler` was
  attached to the `controlme` logger before adding its own, but pytest's
  capture handlers (and potentially Maya's) are `StreamHandler`
  subclasses on that same logger — so when one of those got there first,
  ControlMe ran with no console output at all. Its own handler now
  carries an ownership marker and only that marker counts.

## [1.22.8]

### Changed

- Toolbar icons now render at 26x26 inside the same 30x30 button, up
  from 22x22. Measured against Rig Picker: these icons are hollow
  outlines where its are solid silhouettes, so they carry less ink at
  the same box size (mean alpha 68-85 against its 95) and read smaller
  next to it. Redrawing them filled is the real fix; this closes part
  of the gap in the meantime.

## [1.22.7]

### Changed

- The toolbar no longer shows a horizontal scrollbar when the dock is
  narrower than the expanded groups. The row still scrolls with
  Shift+wheel, and collapsing a group with its chevron remains the
  intended way to fit a narrow panel. Removing the bar also frees the
  height that was reserved for it, so the toolbar row is 38px instead
  of 52px.

## [1.22.6]

### Changed

- Create/Replace/Duplicate/Remove toolbar buttons now use the project's
  own bold PNGs (`resources/icons/controls/`) instead of Maya's resource
  icons (`:/circle.png`, `:/polyRetopo.png`, `:/duplicateCurve.png`,
  `:/trash.png`), which read noticeably smaller and thinner than Rig
  Picker's icons at the same size due to their own internal padding.
  Mirror and Reset still fall back to Maya's icons pending custom art.

## [1.22.5]

### Changed

- Toolbar group headers (the collapsible Mirror/etc. sections) now use
  Rig Picker's own overflow chevron glyphs (`resources/icons/ui/`)
  instead of Maya's `teDownArrow`/`teRightArrow`, matching the sibling
  project's collapsible-toolbar look it already mirrors structurally.

## [1.22.4]

### Changed

- Moved static assets into `control_me/resources/`: icons to
  `resources/icons/` and the stylesheet to `resources/styles/`. Code
  (`styles/palette.py`, `views/`, `core/`, ...) stays outside
  `resources/`, separating shipped static assets from logic. No
  user-facing behavior change.

## [1.22.3]

### Changed

- Renamed the app's Python package from `app` to `control_me` (directory,
  every internal import, the installer's payload layout, and the
  drag-in installer/live-reload entry points). No user-facing behavior
  change — the installed module still loads as "ControlMe" from the same
  `.mod` file and shelf button.

## [1.22.2]

### Changed

- Reorganized `app/icons/` into per-command subfolders (`controls/`,
  `mirror/`) instead of one flat folder, matching how the toolbar itself
  groups Create/Duplicate/Remove/Replace vs. Mirror. Updated the two
  already-wired icon paths (`controls/replace_name_control.png`,
  `controls/replace_control_color.png`) accordingly. Added
  `.claude/skills/krita-icon-export/` documenting the Krita export
  pipeline and its bridge constraints (no reparent-into-group op, exported
  filename always matches the Krita layer name, a layer must not share its
  parent group's name).

## [1.22.0]

### Added

- Settings menu holding the scale bar's behaviour: whether it re-centres on a
  selection change, whether it re-centres at an end stop, and how much travel
  one doubling costs. Built from checkable actions and an exclusive preset
  submenu rather than embedded widgets, because a `QMenu` closes on the first
  click inside a `QWidgetAction` and a slider in there would be unusable.
- `QActionGroup` in `app.compat`, with the same `QtWidgets`/`QtGui` split
  PySide2 and PySide6 apply to `QAction`.

### Fixed

- `closeEvent` no longer raises when Maya has already destroyed the widget's
  C++ side, which happened when closing a stale panel during workspaceControl
  teardown.

## [1.21.0]

### Changed

- The scale slider became a jog bar. Travel maps exponentially (`2^(pos/50)`),
  so half a span doubles or halves and a full span quadruples or quarters —
  equal travel either way is now an exact inverse. The range is symmetric,
  putting the detent in the true middle instead of at 31%, and the handle
  stays where it is dropped rather than springing back on release.
- The bar re-centres when the Maya selection changes, via a `SelectionChanged`
  scriptJob, since its reading describes the controls you just left. Running
  into an end keeps the scale applied and restarts the travel, so scaling has
  no ceiling.

### Removed

- The slider's min/max range fields, which made the range asymmetric and
  contradicted the jog idiom.

### Fixed

- `_populate_workspace` matched old widgets with `findChildren(ControlMe)`.
  A hot reload rebinds `ControlMe` to a fresh class, so widgets built from the
  old one were never found and stayed embedded, holding their scriptJobs open.
- Selection watch installation is idempotent, clearing stale jobs first. Qt's
  destruction signals do not reliably reach Python when Maya tears a panel down
  from C++, so jobs previously accumulated on every reload.

## [1.20.0]

### Changed

- Adopted Maya's native palette, read from `QPalette` in a live session. The
  key correction is that Maya gives panels and inputs different colours —
  panels `#444444`, input fields `#2b2b2b` — where the stylesheet had painted
  everything with the input colour, making the tool read darker than the panels
  docked beside it. The accent moved to Maya's Highlight, `#5285a6`, and the
  slider handle to its pale grey bar.

### Fixed

- Checkbox indicators disappeared under a `QCheckBox` stylesheet rule: setting
  any property switches the widget to full stylesheet painting, after which the
  indicator needs its own rules and a check image.

## [1.19.1]

### Fixed

- Shape thumbnails filled their pixmap with an opaque tile a shade off the
  panel, so every shape sat in a faintly visible grey box and a selected item
  showed that box punched through its highlight. They are drawn on a
  transparent ground now.

## [1.19.0]

### Changed

- The toolbar's first row is icon-only with tooltips, matching Rig Picker's:
  30×30 flat buttons with 22×22 icons and a `#5285a6` hover.
- Each toolbar group (Control, Orient, Mirror, Library, Color) collapses behind
  a disclosure chevron, with its label kept outside the collapsing container so
  a folded group stays reachable. Mirror, Library and Color start folded.
- The toolbar row scrolls horizontally, so every group stays reachable however
  narrow the dock is.
- The project's own toolbar icons, all variations of one crosshair glyph and
  indistinguishable at 22px without a label, gave way to Maya resource icons
  chosen to differ in silhouette and colour.

### Removed

- The responsive toolbar-density mechanism, which existed only to drop button
  labels on a narrow window.

## [1.16.0]

### Fixed

- `pytest tests/` killed the interpreter under mayapy: `maya.standalone`
  creates a `QGuiApplication`, which cannot host `QWidget`s, and constructing
  one aborts rather than raising. Widget tests skip instead.
- The `maya` pytest marker was applied to every test in the repo, since pytest
  hands `pytest_collection_modifyitems` the whole session. `-m "not maya"`
  therefore deselected everything and `-m maya` filtered nothing.
- `get_user_data_dir()` caught only `ImportError`, but `maya.cmds` imports
  fine while Maya is uninitialised, and `internalVar` is missing there — so
  startup raised `AttributeError` instead of using the fallback, taking the log
  and database down with it.
- Three test modules shadowed the shared `qapp` fixture.

## [1.15.0]

### Changed

- Extracted the headless Qt stub from `app/compat.py` into `app/_qt_stub.py`,
  taking that module from 1132 lines to 80.
- Split `create_widgets()` (281 lines) into seven per-section builders.
- Routed the last direct `ShapeService` calls in the view through the
  presenter; the view no longer references the service at all.

### Fixed

- The app could not import on Maya 2022: three modules used `str | None` in
  runtime-evaluated signatures without `from __future__ import annotations`,
  which raises `TypeError` on Python 3.7–3.9, despite `target-version = "py37"`.

## [1.14.0]

### Fixed

- Restored a `show_as_workspace_control` re-export that `ruff --fix` had
  silently dropped, breaking `main.py`, `install.py` and `userSetup.py`.

## [1.13.2]

### Fixed

- Completed the headless Qt stub so `test_main_view` runs without PySide.

## [1.13.1]

### Fixed

- Mirror rebuilds the opposite shape when left/right topology differs.

## [1.13.0]

### Added

- Mirror controls, either onto an L/R counterpart or flipped in place.

## [1.12.4]

### Added

- Global install of ControlMe for every installed Maya version.

## [1.12.3]

### Added

- Scale controls about their own centre rather than the transform pivot.

## [1.12.2]

### Removed

- Edit Mode and Select Hierarchy.

## [1.12.1]

### Fixed

- Snapshot load no longer rebuilds unchanged shapes.

## [1.12.0]

### Removed

- mGear integration and live sync.

## [1.11.2]

### Added

- Scene controls snapshot: merge save, local-space CVs, in-place CV update.

## [1.10.17]

### Added

- Edit-mode axis scale, plus mGear sync polish.

## [1.10.4]

### Added

- mGear live sync.

### Changed

- Unified the dark backgrounds across panels.

## [1.10.3]

### Fixed

- Stripped dev-repo references from publicly synced files.

## [1.10.2]

### Fixed

- Clean-slate public sync and gaps in `sync-public.json`.

## [1.10.1]

### Added

- Uninstaller.

### Fixed

- Installer bugs.

## [1.10.0]

### Added

- Toolbar button icons, collapsible UI, click-to-jump on the scale slider.

## [1.9.0]

### Added

- Optional mGear Extract Controls integration.

## [1.8.0]

### Added

- Control Settings panel, with replace-name and replace-colour options.

## [1.7.1]

### Added

- Search filter synced to the image grid.

## [1.7.0]

### Added

- MVP presenter layer; double-click to apply.

### Fixed

- Scale after replace.
