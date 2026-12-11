# Voxel

Build floating islands, plant trees, and watch wildlife explore in a standalone isometric sandbox. Voxel runs in an ordinary desktop window using Aether UI. Its 3D geometry is drawn into a depth buffer by ae3d's CPU canvas.

## Build and run

Use Aether **0.975.0 or later** (the minimum supported version). The latest tested compiler is **Aether 0.979.0**. The exact dependency set pinned by CI—Aether UI `b818848e`, Ae3D `d8c3ef5c`, its aephysics submodule `e15ca74c`, and Voxel's CPU color-stream, flat-RGB, and sample-grid patches—passes GTK/X11 and CPU-only Wayland gameplay and rendered regressions, plus Win32 cross-build and gameplay checks under Wine. Hosted FreeBSD 15.1 and native Windows workflows also pass; current Linux validation is in progress and the latest AppKit run is pending. See [PORTING.md](PORTING.md) for the full matrix and limits. The commands below create isolated dependency checkouts at the tested commits, leaving any existing sibling checkouts untouched:

```sh
tmpdeps="$(mktemp -d)"
trap 'rm -rf "$tmpdeps"' EXIT
git clone https://github.com/aether-lang-dev/aether-ui.git "$tmpdeps/aether-ui"
git -C "$tmpdeps/aether-ui" checkout --detach b818848eca4c210d3dbb70e430ee26fc0f6e942c
git clone --no-checkout https://github.com/aether-lang-dev/ae3d.git "$tmpdeps/ae3d"
git -C "$tmpdeps/ae3d" checkout --detach d8c3ef5c240d802bbbab6b9275d80b6fe0ed5e58
git -C "$tmpdeps/ae3d" submodule update --init deps/aephysics
test "$(git -C "$tmpdeps/ae3d/deps/aephysics" rev-parse HEAD)" = e15ca74c5bce8bccdb9e949fc352b7af1d4b8ea5
git -C "$tmpdeps/ae3d" apply "$PWD/build-support/ae3d-flat-rgb.patch"
git -C "$tmpdeps/ae3d" apply "$PWD/build-support/ae3d-sample-grid.patch"
AETHER_AE=/path/to/ae AETHER_UI_ROOT="$tmpdeps/aether-ui" AE3D_ROOT="$tmpdeps/ae3d" ./build.sh
./build/voxel
```

Replace `/path/to/ae` with an Aether 0.975.0 or newer compiler. Run `build/voxel.exe` on Windows. Set `VOXEL_TARGET=x86_64-windows` to cross-build that executable from Linux.

| Desktop | Build dependencies |
| --- | --- |
| Linux or FreeBSD | C compiler, GTK4, libepoxy, and pkg-config |
| macOS | Xcode command line tools |
| Windows | MSYS2 / MinGW |

The Voxel renderer uses the ae3d CPU canvas and does not need GLFW, Vulkan, or hardware GPU acceleration. The full AetherUiDriver gameplay suite passed on Linux with GTK4 over X11 and through a CPU-only Weston/Pixman Wayland compositor at 1×, 2×, and 3× CPU render quality; those driver runs keep the app headless. A mapped-window Wayland AetherUiDriver check verifies the rendered scene and drives selection, toolbar Raise, and preview Right/Return placement. A separate production-app check captures the real window through Weston/Pixman and confirms the saved world renders at 1×, 2×, and 3×. The mapped driver check also passes at all three CPU render scales. The Win32 production executable also renders its saved world in a mapped Wine/Xvfb window; the Win32 AetherUiDriver gameplay suite and dialogs pass under Wine. The Linux workflow runs GTK, mapped and headless Wayland, production-app Wayland rendering, gameplay scripting, rendered-frame regressions, and Win32 cross-builds with headless and mapped Wine production/gameplay checks. The native-window regression now checks the OS window list on AppKit, Win32, and X11; the macOS AppKit and native Windows workflows run their native checks, and the FreeBSD GTK workflow runs the X11 check plus native GTK catalog-keyboard, vector-toolbar, and imported-world-dialog checks under Xvfb; both paths passed locally. The latest recorded hosted FreeBSD 15.1 and native Windows workflows passed; the Linux workflow was in progress and the newest AppKit run was queued. Native macOS execution is not yet verified. The shared world/gameplay regression executable also cross-builds for Linux ARM64 (glibc and musl), Linux x86-64 musl, macOS x86-64 and ARM64, and FreeBSD x86-64 and ARM64.

Voxel does not read Omarchy or another desktop theme directly. Its foreground, toolbar symbols, and selection controls follow system light/dark changes. Set optional `VOXEL_ACCENT` and `VOXEL_FOREGROUND` environment variables to six-digit RGB values (with or without `#`) to override the accent and foreground across operating systems. The CPU renderer defaults to a 2×2 depth-tested sample grid per output pixel for smoother edges. Choose 1×, 2×, or 3× in **Settings → Rendering quality**; higher settings use more CPU and memory, while 1× keeps the single-sample path for lower-power machines. Voxel uses at most four render threads, automatically capped by the online CPU count. Set `VOXEL_RENDER_THREADS=1` through `4` to cap it explicitly in a container with a smaller CPU quota than its reported CPU count. The quality choice is saved separately from the world, and `VOXEL_RENDER_SCALE` overrides it at startup.

To cross-build for Windows x86-64, install the Aether Zig toolchain and MinGW-w64's `x86_64-w64-mingw32-gcc` with its import libraries, then run `VOXEL_TARGET=x86_64-windows ./build.sh`.

## Build your world

The toolbar uses AeVG symbols. Hover over a toolbar button to see its action name. Hover over or select a piece to reveal its in-scene controls and the outline of its connected island. Drag the outer outline to move the island, or use its rotate and remove controls. A first launch with no save opens an empty scene, matching the original app; choose **Starter island** in Settings for the example world.

| Action | Control |
| --- | --- |
| Place a piece | Choose a catalog item, then click the scene, click its live preview, or use **Place in staging area**. Catalog buttons show 3D swatches. Click a different swatch to select it, then click it again to stage it. With the preview focused, Left and Right browse pieces, Up and Down change category, and Return places the previewed piece. A block placed on a block face inherits its scale. Right-click or choose **Select** to leave placement mode. |
| Move one piece | Choose **Select**, then drag it. Away from magnetic snap targets it moves freely and may overlap other pieces. Near an unoccupied block slot, it snaps to a side or the top and can change elevation. |
| Move an island | Drag its outer border after hovering over or selecting a piece, hold **Ctrl** or **Alt** while dragging a piece, or choose **Island**. Nearby pieces connected on the same or adjacent levels move together, including locked pieces attached to an unlocked drag root. |
| Edit the selection | Use **Raise**, **Lower** (down to elevation zero), **Turn left**, **Turn right**, **Lock / unlock**, or **Remove**. A lock blocks direct single-piece movement, resizing, and removal; connected-island actions still include locked members, as in the original. To resize any unlocked piece, drag its corner or use **Smaller** or **Larger**. An island turns about its centre. |
| Change the view | Drag empty sky to pan, use the wheel or zoom buttons to zoom, and choose **Center** to fit the current scene. **Next world** cycles through imported screens in the same window; wildlife keeps moving on the other screens. |
| Change animation | **Low** runs wildlife, lantern glow, fountain spray, and campfire effects. **High** adds tree sway and seasonal particles and updates the props more often. **Off** holds the ambient scene. Trees still rustle when clicked and the clock still updates. |
| Change render quality | In **Settings**, choose 1× for the least CPU work, 2× for the default edge smoothing, or 3× for smoother edges at higher CPU cost. The preference is saved separately from the world. |
| Replace the world | Press **Empty world** or **Starter island** twice. |

The catalog contains 10 blocks, 5 trees, 5 animals, 8 props, and a floating clock. Animals take short walks across exposed modular block surfaces. Bridge and stepping-stone props remain decorative, matching the QML surface scan. Chickens peck after a walk, foxes and cats may sit, and sheep and pigs do not add those post-walk actions. Islands and individual pieces can also float independently.

World edits save automatically to `$XDG_STATE_HOME/voxel/world.json` when set, otherwise to `~/.local/state/voxel/world.json` on Linux and FreeBSD, `~/Library/Application Support/Voxel/world.json` on macOS, or `%LOCALAPPDATA%/Voxel/world.json` on Windows. Set `VOXEL_WORLD` to use any other save file. Rendering quality is stored separately in `settings.json` in the same per-user Voxel state directory; use `VOXEL_SETTINGS` to choose another preference file.

On Linux, when no native save exists, Voxel automatically looks for the original Omarchy save at `~/.local/state/omarchy/voxel/widgets.json` and imports it if present. It writes the converted world to the native state path and leaves the original untouched. Set `VOXEL_IMPORT` to choose a different source explicitly. You can also use **Open world…** to open a standalone save or any Quickshell `widgets.json`; Voxel asks where to save an editable copy before switching worlds. **Save As…** copies the current world to another file and directs subsequent edits there.

The importer keeps piece IDs, free placement, overlaps, scale, elevation, rotation, locks, source screen names, and the animation setting. It reconstructs the ground anchors using the original card dimensions and leaves `widgets.json` intact. If the original Omarchy theme used a different effective spacing scale, set it when launching Voxel, for example `VOXEL_IMPORT_UI_SCALE=1.25 ./build/voxel`; this applies to both automatic first-run discovery and files opened later. The earlier Aether save format also loads. See [the original plugin documentation](LEGACY.md) for the desktop overlay.

## Script a world with RexxAE

With a sibling `../rexxae/RexxAE` checkout, build the optional headless runner and execute the sample island script. Use `REXXAE_ROOT` to point to a different checkout.

```sh
./build-script.sh
./build/voxel-script tests/island.rexx build/scripted-island.json
```

To script the running window, pass its `VOXEL_COMMAND_DIR` and a Rexx program to `--live`. The app owns the world file in this mode; each Rexx gameplay call waits for its individual queued command to be applied and saved before the script continues. This lets Rexx scripts run alongside Python command clients and AetherUiDriver without both clients editing the save file directly.

RexxAE supports loops, conditionals, and routines; the small `command.py` language is only a separate convenience client. This example uses nested loops and `IF` conditions to restore an island with a pond, crossing, trees, flowers, and wildlife, then turns on the High animation preset:

```sh
VOXEL_COMMAND_DIR=/tmp/voxel-commands ./build/voxel
./build/voxel-script --live /tmp/voxel-commands examples/island-restoration.rexx
```

`voxel-script` currently runs beside Voxel rather than inside an in-app editor; it talks to the open world through the live command queue. The self-running island-restoration scenario is a better fit for the current API than a guessing game: it demonstrates loops, conditional placement, state queries, and saved gameplay edits while creating a complete little world. Interactive games such as Hangman would first need a Rexx host-input path from the terminal or app UI, which Voxel does not expose yet.

The offline runner edits the standalone world at the given path, or starts an empty world if the file is missing. It saves atomically after the script exits successfully. Open the resulting file in Voxel to play or continue editing. The `--live` mode instead sends each function call to the running app, waits for its reply, and leaves world-file ownership with Voxel. A live command waits up to 30 seconds; if Voxel has already claimed a timed-out command, check the app's world state before retrying. `VOXEL_ADVANCE` is available only in offline scripts. The live command client also supports `animal ID` as a read-only query for walking, progress, destination, pecking, and sitting state.

| Rexx function | Behavior |
| --- | --- |
| `VOXEL_PLACE(style, x, y, z, size)` | Place a catalog style at the requested coordinates and return its ID. Overlaps are allowed like free mouse placement; positions outside the supported coordinate range return null. |
| `VOXEL_SELECT(id, island)` | Select a piece on the current screen. Pass `true` to select its connected island. |
| `VOXEL_MOVE(dx, dy, dz, turn)` | Move the selection. `dy` counts elevation levels and `turn` is −1, 0, or 1 quarter turn. |
| `VOXEL_RESIZE(size)` | Resize the selected piece within its catalog scale range. |
| `VOXEL_LOCK()` / `VOXEL_REMOVE()` | Toggle the selected piece's lock or remove the selection. |
| `VOXEL_REMOVE(id)` | Remove one named piece directly, including a locked piece. |
| `VOXEL_CLEAR()` | Clear all pieces across the world while preserving its screens and animation preset. |
| `VOXEL_NEXT_WORLD()` | Switch to the next imported screen. |
| `VOXEL_SET_ANIMATION(level)` | Set the ambient preset to `none`, `low`, or `high`. |
| `VOXEL_STATE()` | Read the current world as a typed Rexx object with its `pieces`, ordered `screens`, `activeScreen`, and `animationLevel`. |
| `VOXEL_ADVANCE(ticks)` | Offline runner only: run up to 1,200 wildlife ticks of 50 ms each and return the tick count. |
| `VOXEL_ANIMAL(id)` | Read an animal's last resting position, destination, walk progress, and walking, pecking, and sitting flags. |

Selection and editing functions return whether the action succeeded. The runner uses a fixed random seed for repeatable wildlife scenarios. The saved animal position is its editing anchor. A script error or nonzero exit leaves the save as it was.

Native world saves use version 3 and store the ordered screen list separately from the pieces, so an emptied imported screen stays available from **Next world**. Versions 1 and 2 and original Quickshell saves remain readable; their screen order is reconstructed from their piece entries.

## Send commands to the running window

Give the app and command client the same command directory. With the driver build, keep the existing AetherUIDriver port while sending commands. Each session uses its own command directory.

```sh
AETHER_UI_WITH_DRIVER=1 ./build.sh
VOXEL_COMMAND_DIR="$PWD/build/live-commands" AETHER_UI_TEST_PORT=9222 ./build/voxel-test
```

From another terminal:

```sh
python3 command.py --dir build/live-commands place rock at 3,0,-2
python3 command.py --dir build/live-commands --timeout 60 place rock at 3,0,-2
python3 command.py --dir build/live-commands state
```

`rock` is an alias for Stone. Coordinates are world `x,y,z`, with integer elevation `y`. The reply includes the piece ID or requested state, any error, and whether the world is saved. The same client supports `select ID [island]`, `move dx,dy,dz [turn]`, `resize SIZE`, `lock`, `remove [ID]`, `clear`, `animation off|low|high`, `next-world`, and the read-only `animal ID` query. The animal query reports its last resting position, destination, walk progress, and walking, pecking, and sitting flags. `remove ID` targets that piece even when locked; plain `remove` acts on the current selection. The running app serializes commands with UI actions and waits for an active drag or file dialog to finish. The client cancels an unclaimed request after 10 seconds by default; use `--timeout 60` to leave it queued during a longer interaction. Window controls, Python commands, and `voxel-script --live` edit the same running world through the serialized queue; offline Rexx scripts operate on a separate save file.

## Tests

The world test exercises cluster editing and save compatibility without a display. Pass it a disposable file path.

```sh
python3 tests/catalog-parity.py
python3 tests/cloud-parity.py
python3 tests/command-client.py
ae build tests/world.ae --quick -o build/test-world
./build/test-world build/test-world.json
```

The ae3d CPU-render regression checks 2×2 sample coverage on a shared triangle edge and a half-covered silhouette pixel, QML-projected block outline widths, cloud painter order, tree rustle, Sakura petals, Oak acorn colors, Pine snow, Birch pollen, chicken peck, imported-scale hops, and animal depth ordering at rest, during hops, and after recovery. Its helper builds against the GTK canvas backend on Linux and requires Aether 0.975 or newer. Set `AETHER_AE` if `ae` resolves to an older compiler.

```sh
AETHER_AE=/path/to/ae ./tests/build-rustle.sh
./build/test-rustle
```

AetherUIDriver exercises canvas placement, pointer dragging, hover and selection handles, single-piece and island rotation, island movement from the dashed border, toolbar edits including the elevation-zero floor, lock protection, multi-screen Quickshell imports, empty imported screens surviving clear and later placement, a live chicken patrol between connected blocks, selecting that chicken during a hop and verifying progress continues, and a narrow-window shrink/expand that keeps rendering the world and restores a user-adjusted split position. Its `animal ID` read-only command reports walk progress for this check. It also sends live placement, animation, and clear commands while checking that UI, automation, and save state agree. The Settings flow checks that the first Empty world or Starter island click leaves the save untouched, the second confirms the replacement, and the animation preset survives both operations. It atomically edits the active save while Voxel is open, checks that the scene reloads without rewriting the edit, verifies malformed JSON leaves the last valid scene and file intact, confirms deleting the active save clears the scene, and edits the save during a drag to ensure release does not overwrite the external change. Its loopback server is built only into `build/voxel-test`. On GTK, run it in a private display.

The driver also checks restoring and saving the CPU render-quality preference. To verify that an explicit environment setting takes precedence over the saved choice, run:

```sh
VOXEL_TEST_RENDER_SCALE=1 python3 tests/ui-driver.py build/voxel-test
```

To launch a non-headless GTK window, check its rendered world, and drive scene selection, **Raise**, and preview placement, run this under Xvfb:

```sh
xvfb-run -a env GDK_BACKEND=x11 python3 tests/native-window.py
```

To run the broader gameplay interactions in a mapped X11 window, use:

```sh
xvfb-run -a -s '-screen 0 1366x900x24' env GDK_BACKEND=x11 \
  VOXEL_RENDER_THREADS=1 VOXEL_TEST_RENDER_SCALE=1 \
  python3 tests/ui-driver.py build/voxel-test --visible-gameplay
```

This covers gameplay against the visible window, including selection, placement, island editing, wildlife, live commands, and external save changes. Window-manager-dependent narrow-window staging and split recovery remain in the headless driver suite, which can set the app's window size deterministically.

Install `xdotool` to have this check also confirm the X11 window is mapped and visible.

Set `VOXEL_VISIBLE_SCREENSHOT=/path/to/window.png` to retain the latest frame, including when the render assertion fails.

Run `python3 tests/wayland-driver.py` to execute the headless AetherUiDriver gameplay suite with GTK connected to native Wayland through a private CPU-only Weston/Pixman compositor. It requires Weston but does not require a GPU or Pillow.

To exercise the complete gameplay suite at the lower-power 1× CPU render quality over Wayland, run:

```sh
VOXEL_TEST_RENDER_SCALE=1 python3 tests/wayland-driver.py
```

```sh
AETHER_UI_WITH_DRIVER=1 ./build.sh
xvfb-run -a env GDK_BACKEND=x11 python3 tests/ui-driver.py
```

To check actual GTK window presentation and mapped-window gameplay over a no-GPU Wayland compositor, run `python3 tests/wayland-visible.py` with Weston and Pillow installed. The test starts Weston with Pixman, leaves the Voxel window mapped, captures a screenshot through AetherUiDriver, clicks the scene and raises the block, then browses the preview and places Stone with Right and Return. Set `VOXEL_VISIBLE_SCREENSHOT=/path/to/window.png` to retain that screenshot for visual inspection. The same mapped check passes at the lower-power 1× CPU render scale:

```sh
VOXEL_RENDER_SCALE=1 python3 tests/wayland-visible.py
```

The same GTK suite also passes with the higher-quality 3× CPU render path:

```sh
xvfb-run -a env GDK_BACKEND=x11 VOXEL_RENDER_SCALE=3 python3 tests/ui-driver.py
```

With the Windows cross-build prerequisites above and Wine installed, run the same suite against the Win32 backend:

```sh
VOXEL_TARGET=x86_64-windows AETHER_UI_WITH_DRIVER=1 ./build.sh
VOXEL_TARGET=x86_64-windows ./build-script.sh
python3 tests/ui-driver.py --wine
python3 tests/ui-driver.py --wine --live-rexx
```

To verify the ordinary Win32 production window under Wine, install Xvfb, xdotool, ImageMagick, and Pillow. This launches the non-driver executable on a saved world and checks that the mapped window paints its grass block. The mapped AetherUiDriver check confirms scene selection, hover handles appearing and clearing as the real cursor enters and leaves the canvas, **Raise**, preview navigation, and placement:

```sh
xvfb-run -a env VOXEL_TEST_RENDER_SCALE=3 python3 tests/win32-production.py
xvfb-run -a env VOXEL_TEST_RENDER_SCALE=3 python3 tests/win32-visible.py
```

Set `VOXEL_VISIBLE_SCREENSHOT=/path/to/window.png` to retain the captured window for inspection.

To exercise Win32's native Open and Save As dialogs under Wine, including importing a Quickshell world and checking that the original remains unchanged, run:

```sh
xvfb-run -a python3 tests/win32-dialogs.py build/voxel-test.exe
```

The modifier-drag check keeps a real Ctrl or Alt press held while AetherUIDriver sends the canvas gesture. This covers the QML shortcut that moves a connected island without switching to **Island** mode.

```sh
xvfb-run -a -s '-screen 0 1366x900x24' python3 tests/modifier-drag.py
```

To test a Rexx-built island in the window, run the scripting suite first and pass its output to the driver suite. The driver checks that an unlocked island root can lift and rotate a locked member, while preserving its lock, the distant tree, and the original scripted save.
The Rexx wildlife regression also verifies that selecting an animal leaves its current hop running, while a subsequent move adopts its visible pose.

```sh
./build-script.sh
python3 tests/script-world.py --output build/scripted-test-world.json
xvfb-run -a env GDK_BACKEND=x11 python3 tests/ui-driver.py build/voxel-test build/scripted-test-world.json
```

The Linux driver suite also checks that a Rexx script and the Python command client can place different pieces concurrently through one live app queue:

```sh
xvfb-run -a env GDK_BACKEND=x11 python3 tests/ui-driver.py build/voxel-test --live-rexx
```

On Linux, the Rexx runner links the built RexxAE library. To cross-build and exercise the Windows runner under Wine, build the DLL adapter and use the same gameplay regression suite:

```sh
VOXEL_TARGET=x86_64-windows AETHER_AE=/path/to/ae ./build-script.sh
python3 tests/script-world.py --wine
```

The Windows runner loads `rexxae.dll` from beside `build/voxel-script.exe`. On Windows/MSYS2, `./build-script.sh` builds this DLL and runner with the native Aether/MinGW toolchain; `.github/workflows/windows.yml` exercises both the native UI and script runner. The Linux, macOS, FreeBSD, and Windows jobs have no recorded Actions result yet.

The GTK smoke test also covers physical preview keys, a click on the Raise icon, and native file pickers. Its Quickshell import check confirms the source file stays intact and the version 3 save retains the imported screen order. After building the regular app, run `xvfb-run -a -s '-screen 0 1366x900x24' bash tests/gtk-world.sh` with `xdotool` and Python 3 installed.

With Pillow installed, run `xvfb-run -a -s '-screen 0 1366x900x24' env GDK_BACKEND=x11 python3 tests/animation-visual.py` after building the driver binary. It checks source palette pixels for every animal and tree species, all four flowers, the bench, streetlamp, fence, bridge, stepping stones, fountain, and campfire. The tree, lamp, and stepping-stone detail colors use a separate larger-zoom AetherUiDriver scene so small source colors are not hidden by the crowded panorama's low pixel coverage. The suite also compares rendered fixtures on Low, High, and Off, and checks a tree rustle while the preset is Off.

`python3 tests/theme-appearance.py` uses AetherUiDriver's appearance event to switch a clock scene between light and dark and verifies the scene foreground and toolbar symbols update. It requires the driver build and a private GTK display. After a Windows cross-build, `python3 tests/theme-appearance.py --wine` checks the same event path on Win32.

Run `xvfb-run -a -s '-screen 0 1366x900x24' env GDK_BACKEND=x11 python3 tests/clock-visual.py` to compare all 37 native 3×5 glyphs with QML and check rendered time/date colors, order, and the QML's translucent digit-face outlines.

Run `bash tests/localized-date.sh` to check the QML date format with the host locale. It also builds temporary French and Turkish UTF-8 locales when `localedef` and locale sources are installed; the Turkish case checks that date-name formatting is locale aware while uppercasing remains locale independent. When MinGW and Wine are available, it cross-builds and runs the Win32 formatter too.

Run `xvfb-run -a -s '-screen 0 1366x900x24' env GDK_BACKEND=x11 python3 tests/block-visual.py` to check all ten block face palettes, including a custom crystal accent.

Time geometry preparation, CPU rasterization, and sample resolve without a display using your own saved world or the 1,383-piece benchmark island. It reports median and p95 per phase at fitted and 3× camera zoom. With the current per-sample grid renderer, coverage resolves directly into the output during rasterization, so the separate resolve phase may report zero; that work is included in raster time. The benchmark uses the selected `VOXEL_RENDER_SCALE` (default 2) and excludes UI presentation and wildlife simulation.

```sh
python3 tests/large-island.py > build/large-island.json
./build/voxel --benchmark build/large-island.json
```

The [porting notes](PORTING.md) track issues and tradeoffs found in Aether, Aether UI, and ae3d. Voxel is licensed under the [MIT License](LICENSE).
