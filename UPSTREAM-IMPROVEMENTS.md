# Upstream improvement shortlist

Status as of 2026-12-12, against Aether UI main `3aa8ff60`. Four of the eight items landed in Aether UI. Voxael pins that revision and uses the public APIs for button content, mapped-window checks, and picker selection. Ae3D is already pinned to main `ee69c46b`, which includes merged PR #1442, with aephysics `4063540c`.

## P1 — remove brittle seams and unblock reliable cross-platform testing

1. **Aether UI button content (landed).** Voxael uses `button_set_content` for toolbar icons and catalog swatches. Aether UI sizes each button to its content plus padding and routes input to the button. The label remains its accessible name.
2. **Ae3D CPU canvas depth layer (awaiting the Ae3D maintainer’s decision).** Voxael’s vertex function carries card ordering in an otherwise unused UV component. Keep that vertex attribute until Ae3D provides an explicit depth-layer or depth-bias API.
3. **AetherUiDriver mapped windows (landed).** `GET /windows` now returns `id`, `title`, `live`, and `mapped`. The native-window test requires a live window with `mapped: true`. A headless window is live with `mapped: false`. Backends that cannot determine visibility return `null`.

## P2 — make common UI and standard-library work portable

4. **AppKit and UIKit canvas readback (landed).** Pixel reads and PNG writes reuse the rendered canvas until it changes. Upstream measured 576 reads of a 384×384 canvas dropping from 160 ms to 0.05 ms with identical pixels. Voxael benefits through the dependency pin.
5. **Aether UI picker selection (landed).** The catalog uses one picker and one change handler for native selection and Up/Down navigation. `picker_set_selected` fires the handler once when a valid index changes. Setting the same index, setting an out-of-range index, and adding items leave the handler idle. `picker_get_selected` returns −1 with no items.
6. **Locale-aware date formatting and Unicode casing (partial).** Aether already provides `std.unicode` casefolding. Unicode upper/lower mapping is planned for a later Aether release. Locale-aware date names are unplanned, so Voxael retains `src/locale.c`.

## P3 — useful capabilities with broader scope

7. **Ae3D CPU canvas strokes (awaiting the Ae3D maintainer’s decision).** Voxael retains the triangle strips in `lib/diorama/module.ae` for strokes and dashed controls.
8. **Shared native-view contract (unplanned).** Aether UI provides `gpuview` as a cross-platform GPU surface. Voxael renders through the CPU canvas.

Upstream ran the new specs on GTK4 and Win32 under Wine and passed the full Linux Aether UI CI suite with Aether 0.974.0. AppKit passed headless C-level checks. UIKit was compile-checked, and Android was outside that validation. See [PORTING.md](PORTING.md) for Voxael’s platform results.
