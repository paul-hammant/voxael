#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
ui_root=$(cd "${AETHER_UI_ROOT:-$repo/../aether-ui}" && pwd)
engine_root=$(cd "${AE3D_ROOT:-$repo/../ae3d}" && pwd)
compiler=$(command -v "${AETHER_AE:-ae}")
compiler=$(cd "$(dirname "$compiler")" && pwd)/$(basename "$compiler")
if ! grep -Fq 'pair_flat_rgb' "$engine_root/src/ae3d/cpucanvas/module.ae" ||
   ! grep -Fq 'new_samples' "$engine_root/src/ae3d/cpucanvas/module.ae"; then
    echo "Apply build-support/ae3d-flat-rgb.patch and build-support/ae3d-sample-grid.patch to the selected ae3d checkout first." >&2
    exit 1
fi
source "$repo/build-support/require-aether.sh"
require_aether "$compiler"

cd "$repo"
mkdir -p build
export AETHER_CACHE_DIR="${AETHER_CACHE_DIR:-$repo/build/cache}"
export AETHER_CFLAGS_EXTRA="${AETHER_CFLAGS_EXTRA:-} $(pkg-config --cflags gtk4 epoxy)"
export AETHER_LDFLAGS_EXTRA="${AETHER_LDFLAGS_EXTRA:-} $(pkg-config --libs gtk4 epoxy)"

"$compiler" build tests/rustle.ae --quick \
    --lib "$repo/lib" \
    --lib "$engine_root/src" \
    --lib "$engine_root/deps/aephysics" \
    --lib "$ui_root" \
    --extra "$ui_root/backend/aether_ui_no_control.c" \
    --extra "$ui_root/backend/aether_ui_system_extras.c" \
    --extra "$ui_root/backend/aether_ui_gtk4.c" \
    --extra "$ui_root/backend/aether_ui_sni.c" \
    --extra "$repo/src/pointer.c" \
    --extra "$repo/src/locale.c" \
    -o build/test-rustle
