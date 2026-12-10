# ControlMe architecture — code map

Reference for picking the project back up without re-reading the code: what
each file does, how responsibilities are split, and what's missing.

**How reliable each part of this document is:** the *file-by-file map* is
guaranteed up to date — `tests/test_documentation.py` fails if a package
module has no row here, and also if a row names a file that no longer
exists. The rest (the one-screen architecture, the known debt) is prose
with no guard: it's the design intent, it ages slower than the code, but
nobody guarantees it.

## The architecture on one screen

**MVP (Model-View-Presenter) with Maya's boundary in its own package.**

```text
              ┌──────────────────────────────────┐
              │  views/   (Qt, PySide2/6)        │  imports: model, presenter
              │  panel, outliner, thumbnail      │  does NOT import: maya.cmds*
              │  grid, toolbar, dialogs          │
              └───────────────┬──────────────────┘
                     calls ↓  │
              ┌───────────────┴──────────────────┐
              │  presenter/                      │  imports: model, maya/ (lazy)
              │  orchestration, in-flight state   │  does NOT import: Qt
              │  (CV snapshots, drag sessions)    │
              └──────┬────────────────┬──────────┘
                     │                │
           ┌─────────┴──────┐   ┌─────┴───────────────────┐
           │  model/        │   │  maya/                  │
           │  pure data,    │   │  cmds + API 2.0,        │
           │  SQLite,       │   │  one responsibility     │
           │  search        │   │  per file               │
           │  (no Qt/Maya)  │   │                         │
           └────────────────┘   └─────────────────────────┘
```

\* Exception: `views/maya_integration.py` does use `maya.cmds` and
`maya.OpenMayaUI` — it's Maya UI (workspaceControl, parenting the window,
viewport drop), not scene logic. Scene logic always goes through `maya/`.

**Why it's split this way:** `model/` is tested as plain Python and `maya/`
is mocked, so most of the suite runs with bare `pytest` on any machine.

**Known debt, no sugar-coating:**

- `views/main_view.py` is ~3800 lines and remains the largest file in the
  repo. The evaluations under `docs/evaluations/` have been flagging it for
  months.

## File-by-file map

### Package root

| File | What it does |
|---|---|
| `control_me/__init__.py` | `__version__` and `__author__` as literals — the runtime source of truth, mirroring `[project].version` in `pyproject.toml`. Imports nothing, so `config.py` can import from here without a cycle. |
| `api.py` | Stable scripting surface for library queries/operations and scene snapshots, plus `save_controls_snapshot` / `load_controls_snapshot` for explicit component scopes. Needs no window. Library operations use the selection and SQLite; component snapshots use explicit controls and no library database. Presenter UI methods remain internal. |
| `config.py` | The app's constants, all flat. Nothing is parsed at runtime: Maya 2022 ships Python 3.7 and 2024 ships 3.10, neither with `tomllib`, and ControlMe installs without pip — a config file read on import wouldn't work on most supported versions. Re-exports `VERSION`/`AUTHOR` from the package so no caller has to change. |
| `paths.py` | Where the user writes: `get_user_data_dir()` is a single folder for everything — database and logs together — at the OS's roaming location (`%APPDATA%\ControlMe\` on Windows, `~/Library/Application Support/ControlMe/` on macOS, `~/.config/ControlMe/` on Linux). ControlMe is a single-user tool with no roaming-profile deployment, so splitting logs (regenerable) from the database (to preserve) into local/cache buys nothing here and just adds one more folder to find. Before 1.64.0 the database lived under `~/Documents/maya/controlme/` (a Maya convention, not the OS's); `get_user_data_dir()` migrates an existing database there once, without touching or deleting the old copy. `_legacy_user_data_dir()` guards against an importable but not-yet-initialized `maya.cmds` (mayapy before `standalone.initialize()`), where the module exists but `internalVar()` isn't callable. |
| `launcher.py` | Opening and reloading the panel. `load()` reuses what's already imported; `reload()` closes the panel, moves the repo to the front of `sys.path`, purges `control_me.*` from `sys.modules`, and re-imports. **Order matters**: close before purging, because purging first leaves Maya destroying widgets whose class is no longer importable and takes the whole app down with it. `package_dir()` reports which copy on disk won — the answer to "why don't I see my changes?". |
| `logging_config.py` | The one place that hooks handlers: a per-user rotating file, console at INFO so it doesn't clutter the Script Editor, and a `sys.excepthook` that logs unhandled exceptions before Qt swallows them. `log_environment()` is the startup block (version, Python, Qt binding, Maya version) that makes a report from another machine actionable; it's called by `launcher._show`, not `setup()`, because `setup()` is idempotent and would make it fire once per Maya session. `set_debug()` bumps only the console to DEBUG on the fly. |
| `compat.py` | The PySide2/PySide6 abstraction and Maya detection. Every view imports Qt from here, never from PySide directly. Qt resolves **on first access** (PEP 562), not on import: half the package that never touches Qt (`maya/operations`, `model/`, the installers) only wants `is_maya()`, and forcing it to drag in PySide would leave the Qt-less suite unable to run without it. `ensure_maya_mock()` forces Qt to load before installing its mocks, because PySide imports shiboken internally and a mocked `shiboken6` in `sys.modules` crashes the interpreter with no traceback. |

### `model/` — pure data (no Qt, no Maya)

| File | What it does |
|---|---|
| `shapes.py` | The built-in shape library: CV points, degree, knots and whether the curve is closed, for each control. Ones made with `cmds.circle()` are marked `"type": "circle"` and built separately. |
| `shape_data.py` | Encoding and decoding what's stored in the database: gathers the `json.loads`/`json.dumps` calls that used to be scattered between views and operations. |
| `shape_service.py` | The facade that decouples views from the database. Views receive a `ShapeService` on construction and call here instead of importing the manager directly. `get_shape_curves`/`rename_curve`/`set_curve_color`/`reset_curve_color` operate on a single curve of a combined control (the "Sub-shapes" menu), not on the whole row. With `history=True` (the panel) it keeps the library Undo/Redo stacks: each step snapshots the whole library and records a fingerprint of the result, and Undo/Redo raises `LibraryChangedElsewhere` (clearing the history) when the library no longer matches, i.e. a script or another Maya changed it. |
| `search.py` | The outliner's tag filtering. |
| `edge_paths.py` | Pure graph code that merges mesh edges into as few continuous polylines as possible (Euler trails via Hierholzer, gaps bridged along existing edges). Used by `create_control_from_edges` for branching wireframes such as spheres; `merge_linear_shapes` does the same on captured `shapes_data` for Create from curves. |

### `database/` — persistence

| File | What it does |
|---|---|
| `manager.py` | SQLite: the built-in shapes seeded on first launch, and custom ones saved from the Maya selection, with its schema-version counter and migrations. `update_curve_name`/`update_curve_color` touch a single curve inside a combined shape's v2 payload (no schema migration: they're just more optional keys in the same JSON, same as per-curve `"color"`). |

### `maya/` — everything that touches `maya.cmds` / OpenMaya

| File | What it does |
|---|---|
| `control.py` | The `Control` class: the bridge between the shape library and Maya nodes. |
| `control_creation.py` | The creation use-cases pulled out of the view — parsing and converting the Maya selection, outside the widgets. |
| `color.py` | The single source of truth for shape-level color overrides (`overrideEnabled`, `overrideRGBColors`, `overrideColor*`) on NURBS curves. Used by replace, mirror, snapshots, and the recolor buttons. |
| `curve_swap.py` | Gives a control new curves while keeping the curve shape nodes it has, so what a rig hangs on them (IK/FK visibility drivers, custom attrs, the utility nodes feeding them) survives. Replace, Mirror and snapshot loading all reshape through `swap_curves`; `driven_reason` says when a control's curves are part of the rig and must not be reshaped. |
| `om2_utils.py` | The fast path using `maya.api.OpenMaya` (API 2.0) for geometry: skips the MEL interpreter and works against the C++ objects directly. Always imported inside Maya, never standalone. |
| `scene_snapshot.py` | Saves/restores object-space curves and per-shape colors, never TRS. Public scoped API entry points delegate here for strict component saves/loads: explicit controls, exact names, absent-record preservation, preflight, and opt-in disconnected-shape rebuild. Legacy whole-scene APIs retain their permissive matching behavior. |

### `maya/operations/` — one responsibility per file

| File | What it does |
|---|---|
| `__init__.py` | Re-exports the package's public API, so the rest of the code imports from `control_me.maya.operations` instead of the submodules. |
| `undo.py` | The undo-chunk context manager, so a whole operation undoes with a single Ctrl+Z. No-op outside Maya. |
| `create.py` | High-level creation: from mesh edges, from existing curves, or from the library via drag-and-drop. |
| `replace.py` | Swapping a control's shape for one from the library while preserving size, offset and orientation. |
| `mirror.py` | Mirroring a control's shape onto its opposite-side counterpart, or flipping it in place when no counterpart exists. Settings' manual L/R token (`_SIDE_TOKENS` remains as a fallback) is tried first in `mirror_name()`; `detect_side_tokens()` guesses that pair by scanning scene names and counting real counterparts. |
| `cv_ops.py` | Rotating and scaling CVs per control, CV snapshot/reset, and the scale-drag session. |
| `color_ops.py` | The color actions on the selection: pick a colour, colour by side (L/R/centre), reset, and curve line width. |
| `shape_ops.py` | Copy the last-selected control's shape onto the other selected controls, and match their size to it. |
| `edge_helpers.py` | Grouping mesh edges into connected paths, the step before building the curve. |
| `_geometry.py` | Flat-axis detection and the reorientation table, shared by `create` and `replace`. |
| `_cv_io.py` | Reads and writes a curve's CV positions (`read_cvs`, `write_cvs`, `offset_cvs`, `object_pivot`) with `xform`/`setAttr`, so no CV edit uses `cmds.move`/`rotate`/`scale` on CVs: in Aztek those select the CVs and give a different result than Maya. Shared by `cv_ops` and `replace`. |
| `_selection.py` | `selected_transforms()`: resolves the current selection to transforms, promoting a selected shape to its parent instead of dropping it (what plain `cmds.ls(selection=True, transforms=True)` used to do). Shared by `replace`, `mirror`, `cv_ops` and `color_ops`. |

### `presenter/`

| File | What it does |
|---|---|
| `control_presenter.py` | `ControlPresenter`: the orchestration between the view and the operations. Owns transient state (CV snapshots, in-flight drag sessions, selection-sync guards) and Maya's lazy imports, so the view stays declarative: build widgets, wire signals, delegate. |

### `views/` — Qt

| File | What it does |
|---|---|
| `main_view.py` | The window: wires up the outliner, grid, toolbar and Maya operations. The largest file in the repo — see known debt. |
| `maya_integration.py` | The Maya/Qt plumbing outside the widget: resolving Maya's main window as parent, installing the viewport drop filter, and creating/restoring the `workspaceControl`. The tab label is re-applied with an explicit `edit` after creation, because with `retain=True` Maya restores the label saved in the layout and discards the one from creation. |
| `groups_view.py` | The left panel: shape outliner with search and context menu. A combined control (2+ curves) shows an arrow (`ArrowRow`) to expand it inline: `set_expanded_curves`/`collapse` insert/remove one child row per curve right below it, each with `CURVE_ROLE` (not `Qt.UserRole`) as its identity, invisible to selection/Combine/drag-reorder. |
| `preview_view.py` | The rotatable wireframe below the outliner's search bar: the same `QPainter` drawing as the grid thumbnails, but with a live rotation angle (mouse drag) instead of a fixed, named projection. Its right-click menu sets the current view as the shape's grid thumbnail. |
| `images_view.py` | The right panel: a grid of thumbnails drawn with `QPainter` from 2D projections of the CVs, with no Maya viewport or external images. A combined control shows a ▸/▾ badge painted in the thumbnail's corner (not an embedded widget, to avoid fighting the existing icon rendering); `_DraggableList` recognizes it as a click zone separate from drag-out. `set_expanded_curves` inserts, for each curve, a *placeholder* entry in `self._shapes` at the same index as its `QListWidgetItem` — so no existing position-indexed method (`update_shape_color`, `refresh_shape_data`, `set_thumbnail_size`) needed to change to coexist with child rows. |
| `base_shape_list.py` | What the outliner and grid share: one shape per `QListWidgetItem` with its key in `Qt.UserRole`, selection, inline rename, and the context-menu scaffolding. Each menu's *construction* stays in its own widget, since they differ. Emits `context_menu_about_to_show` right before the menu opens, so main_view.py can populate the dynamic "Sub-shapes" submenu (curves of a combined control) with the selection already resolved. |
| `widgets.py` | The widget primitives shared by every view. |
| `toolbar_group.py` | The toolbar's collapsible group: chevron, fixed label, and the widgets the chevron hides. Only the chevron stays outside the collapsible container, so the label disappears too when collapsed; the chevron's tooltip is what identifies the group once collapsed. |
| `menu_bar.py` | The menu bar: File / Edit / View / Help and their actions (Edit holds library Undo/Redo). |
| `settings_dialog.py` | The single-page Settings window. |
| `styles/palette.py` | The palette constants shared by the stylesheet and the styles built at runtime. These are Maya 2026's `QPalette` roles read from a live session, so the tool blends with the panels next to it instead of inventing its own theme. Two roles easy to confuse: PANELS are `#444444` and TEXT FIELDS are `#2b2b2b`. |
| `styles/__init__.py` | `load_stylesheet()`: reads `resources/styles/controlme.qss` and substitutes its `$WINDOW/$BASE/$BORDER/$HIGHLIGHT/$SLIDER_HANDLE` placeholders with `palette.py`'s values. `styles/` (code) and `resources/styles/` (the `.qss` as an asset) are two halves of the same mechanism, not two redundant things — same split as `resources/icons/` for icons. |
| `resources/styles/controlme.qss` | The actual Qt stylesheet: per-selector rules (`QPushButton`, `QSlider`, `QMenu`, etc.) with placeholders instead of hex for colors that come from `palette.py`. Never loaded directly — always through `styles/load_stylesheet()`. |

### Outside the package

These aren't `control_me/` modules, so the test doesn't require them, but
they're part of how the tool is delivered.

| File | What it does |
|---|---|
| `install_control_me.py` | Installer **and** uninstaller: drag it into the Maya viewport (opens `InstallWizard`, a single dialog with "Confirm & Install" and, when something's already installed, "Uninstall") **and** it's a CLI (`--list`, `--activate` for rollback, `--uninstall`, `--dry-run`), because `module/installer.py` resolves the Maya directory without asking `maya.cmds`. There's no separate uninstall script to drag in — one file for both install and uninstall, in both public entry points. |
| `module/install_wizard.py` | The interactive wizard (`InstallWizard`), built with only `maya.cmds` (no PySide) so it doesn't depend on whichever Qt binding a given Maya ships. Summary page (pre-flight, blocks without confirming if the `.mod` belongs to another app) → progress (real progress bar + per-file log) → result — same flow for install and uninstall. Doesn't import `control_me`, because on a first install the package doesn't exist on disk yet. |
| `module/installer.py` | The shared install/uninstall helpers, in plain Python with no Maya imports, so the logic is testable. The scripts above call into here. Three guards govern an update: `check_compatibility` rejects **before** copying anything, `validate_payload` checks the finished copy, and `activate` only moves the `.mod` pointer if that check passes — and it's also the rollback, since payloads sit side by side under `<modules>/ControlMe/<version>/`. The copy first goes to `<payload>.incoming` and is swapped in whole at the end, so a copy that fails partway doesn't destroy a working install. The package installs at `<payload>/scripts/control_me/` because Maya adds that directory to the path on its own; `package_dir()` is the single definition of that path. `clean_legacy_usersetup()` also lives here: it removes the `# ControlMe` line that older installer versions wrote into `userSetup.py`. |
