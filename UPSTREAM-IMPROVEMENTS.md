# Upstream improvement shortlist

These are candidate improvements identified while porting Voxael. They were observed against the dependency revisions recorded in [PORTING.md](PORTING.md); recheck the current upstream APIs before filing. None is a claim that upstream has not already changed. No issues have been opened from this list.

## P1 — remove brittle seams and unblock reliable cross-platform testing

1. **Aether UI: public custom content for buttons.** Voxael attaches AeVG toolbar symbols with private `aether_ui_widget_set_child_impl`. Add a supported per-button child/content builder that works across GTK, AppKit, and Win32. This removes a private ABI dependency while allowing accessible, keyboard-operable symbolic controls. Evidence: [PORTING.md, Aether UI notes](PORTING.md).
2. **Ae3D: public per-mesh depth layer or depth-bias input.** Voxael stores card ordering in an otherwise unused UV component because the CPU canvas has no per-mesh layer control. Add an explicit field/API and a regression for overlapping animated cards. Evidence: [PORTING.md, Ae3D notes](PORTING.md).
3. **Aether UI Driver: report OS-mapped visibility.** `/windows` currently reports registered windows; it cannot establish whether a window is visible on screen. Add a cross-backend mapped/visible state (or an explicit unsupported result) so app launch tests need not enumerate windows through X11, Win32, and AppKit-specific APIs. Evidence: `tests/native-window.py` and [PORTING.md](PORTING.md).

## P2 — make common UI and standard-library work portable

4. **Aether UI: cache AppKit canvas readback.** AppKit pixel reads replay the full canvas for each sample, making pixel-grid reads scale poorly. Cache a rendered surface for repeated reads, with invalidation on canvas changes, matching GTK/Win32 behavior. Evidence: [PORTING.md, AppKit readback finding](PORTING.md).
5. **Aether UI: expose picker selection control.** The picker builder has change notification but no selected-index setter. Add a selected item/index property with a change callback so programmatic catalog navigation can use the picker instead of parallel buttons and page stacks. Evidence: [PORTING.md, picker DSL finding](PORTING.md).
6. **Aether standard library: locale-aware date formatting and Unicode case mapping.** `strftime` uses fixed English names, and `string.to_upper` is byte-oriented. Add locale-aware date-name formatting and Unicode casing APIs so applications can avoid platform-specific C shims. Voxael currently bridges these in `src/locale.c`.

## P3 — useful capabilities with broader scope

7. **Ae3D CPU canvas: line/path stroke primitive.** The canvas lacks a line primitive, so Voxael approximates QML strokes and dashed controls with triangle strips. A width-aware stroke/path API would reduce duplicated tessellation and improve consistent edge coverage. Evidence: `lib/diorama/module.ae` and [PORTING.md, raster notes](PORTING.md).
8. **Aether UI: shared native-view integration contract.** `native_view_available()` is false for GTK and AppKit and true for Win32, leaving no common native engine surface/swapchain path. Define a backend-neutral native-view lifecycle only if cross-platform GPU-backed scenes are a product goal; Voxael currently works through the CPU canvas without it. Evidence: [PORTING.md, native view finding](PORTING.md).

The highest-value first contributions are the public button-content API, the Ae3D depth-layer API, and mapped-window state in AetherUiDriver: each replaces a concrete workaround already used by Voxael.
