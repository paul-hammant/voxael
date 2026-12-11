#!/usr/bin/env bash
# Run under a private X11 display, e.g. xvfb-run -a bash tests/gtk-world.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
sandbox=$(mktemp -d "${TMPDIR:-/tmp}/voxel-gtk-test.XXXXXX")
export VOXEL_WORLD="$sandbox/default.json" GDK_BACKEND=x11
unset VOXEL_IMPORT WAYLAND_DISPLAY GTK_IM_MODULE
legacy="$sandbox/widgets.json"
# GtkFileChooserNative adds the configured .json suffix to the entered name.
saved="$sandbox/import"
saved_world="$saved.json"
cat >"$legacy" <<'JSON'
{"animationLevel":"none","widgets":[{"id":"one","style":"voxel-block-grass","screen":"Internal","x":119.4,"y":210,"scale":3.6},{"id":"two","style":"voxel-clock","screen":"External","x":419.25,"y":10,"scale":1.0}]}
JSON
cp "$legacy" "$sandbox/original.json"

./build/voxel >"$sandbox/app.log" 2>&1 &
app_pid=$!
cleanup() {
    local result=$?
    if ((result != 0)); then
        printf 'GTK test files: %s\n' "$sandbox" >&2
        ls -la "$sandbox" >&2
        if [[ -s "$sandbox/app.log" ]]; then cat "$sandbox/app.log" >&2; fi
        if command -v xdotool >/dev/null 2>&1; then
            focused=$(xdotool getwindowfocus 2>/dev/null || true)
            if [[ -n "$focused" ]]; then
                printf 'Focused X11 window %s: ' "$focused" >&2
                xdotool getwindowname "$focused" >&2 || true
            fi
            while IFS= read -r window; do
                printf 'Visible X11 window %s: ' "$window" >&2
                xdotool getwindowname "$window" >&2 || true
            done < <(xdotool search --onlyvisible --name '.' 2>/dev/null || true)
        fi
        if [[ -s /tmp/voxel.core ]] && command -v gdb >/dev/null 2>&1; then
            gdb --batch -ex bt ./build/voxel /tmp/voxel.core >&2 || true
        fi
    fi
    kill "$app_pid" 2>/dev/null || true
    wait "$app_pid" 2>/dev/null || true
}
trap cleanup EXIT
find_window() {
    local title="$1"
    local id
    id=$(timeout 10 xdotool search --sync --onlyvisible --name "^$title$" | head -1)
    test -n "$id"
    printf '%s\n' "$id"
}
click() {
    xdotool mousemove --window "$main" "$1" "$2" click 1
}
check_world() {
    python3 - "$VOXEL_WORLD" "$1" "${2:-}" <<'PY'
import json
import sys
import time

path, expected_style, expected_y = sys.argv[1:]
deadline = time.monotonic() + 5.0
last = None
while time.monotonic() < deadline:
    try:
        with open(path) as f:
            world = json.load(f)
        last = world["pieces"][-1] if world["pieces"] else None
        if (last is not None and last["style"] == expected_style and
                (expected_y == "" or last["y"] == int(expected_y))):
            break
    except (OSError, json.JSONDecodeError):
        pass
    time.sleep(0.05)
else:
    raise AssertionError((expected_style, expected_y, last))
PY
}
main=$(find_window Voxel)
xdotool windowfocus "$main"
sleep 0.5

# Start from Grass, advance once, switch to Trees and advance to Oak.
# Return on the focused preview must place the same object it shows.
click 966 292
xdotool key Down sleep 0.15 key Right sleep 0.15 key Return
check_world voxel-tree-oak

# X11's top-level window includes the title bar, so this lands at the Raise
# button's window-content centre after the decoration offset.
click 134 30
check_world voxel-tree-oak 1

xdotool key ctrl+o
chooser=$(find_window 'Open a Voxel world')
xdotool windowfocus --sync "$chooser"
sleep 0.2
xdotool key ctrl+l sleep 0.2 type --clearmodifiers "$legacy"
xdotool key Return
destination=$(find_window 'Save imported world as')
xdotool windowfocus --sync "$destination"
sleep 0.4
xdotool key ctrl+l
sleep 0.2
xdotool type --clearmodifiers "$saved"
sleep 0.2
xdotool key Return
for attempt in {1..50}; do
    if test -s "$saved_world"; then break; fi
    sleep 0.1
done
cmp "$legacy" "$sandbox/original.json"
python3 - "$saved_world" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    w = json.load(f)
assert w["version"] == 3 and w["animationLevel"] == "none", w
assert w["screens"] == ["Internal", "External"], w
assert [(p["id"], p["screen"]) for p in w["pieces"]] == [("one", "Internal"), ("two", "External")], w
PY
echo "GTK catalog keyboard, vector toolbar click, and imported world dialogs passed."
