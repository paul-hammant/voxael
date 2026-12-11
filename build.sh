#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

source build-support/require-aether.sh
compiler=$(command -v "${AETHER_AE:-ae}")
require_aether "$compiler"

ui_root=$(cd "${AETHER_UI_ROOT:-../aether-ui}" && pwd)
engine_root=$(cd "${AE3D_ROOT:-../ae3d}" && pwd)
test -f "$engine_root/deps/aephysics/aephysics/native/module.ae" || { echo "Initialize ae3d’s aephysics submodule first." >&2; exit 1; }
if ! grep -Fq 'pair_flat_rgb' "$engine_root/src/ae3d/cpucanvas/module.ae" ||
   ! grep -Fq 'pair_mesh_color' "$engine_root/src/ae3d/cpucanvas/module.ae" ||
   ! grep -Fq 'pair_mesh_flat_rgb' "$engine_root/src/ae3d/cpucanvas/module.ae" ||
   ! grep -Fq 'new_samples' "$engine_root/src/ae3d/cpucanvas/module.ae"; then
    echo "The selected ae3d checkout needs pair_flat_rgb, pair_mesh_color, pair_mesh_flat_rgb, and new_samples (use the pinned revision or apply the compatibility patches)." >&2
    exit 1
fi
backend="$ui_root/backend"
output=build/voxel
control=aether_ui_no_control.c
if [[ "${AETHER_UI_WITH_DRIVER:-0}" == 1 ]]; then
    control=aether_ui_test_server.c
    output=build/voxel-test
fi
sources=(--extra "$backend/$control" --extra "$backend/aether_ui_system_extras.c"
    --extra "src/pointer.c" --extra "src/locale.c")
target_flag=""
if [[ -n "${VOXEL_TARGET:-}" ]]; then
    case "$VOXEL_TARGET" in
        x86_64-windows) target_flag="--target=$VOXEL_TARGET" ;;
        *) echo "Unsupported Voxel cross target: $VOXEL_TARGET" >&2; exit 1 ;;
    esac
fi

case "${VOXEL_TARGET:-$(uname -s)}" in
    Linux|FreeBSD)
        cflags=$(pkg-config --cflags gtk4 epoxy)
        ldflags=$(pkg-config --libs gtk4 epoxy)
        sources+=(--extra "$backend/aether_ui_gtk4.c" --extra "$backend/aether_ui_sni.c")
        ;;
    Darwin)
        cflags="-fobjc-arc"
        ldflags="-Wl,-framework,AppKit -Wl,-framework,Foundation -Wl,-framework,QuartzCore -Wl,-framework,CoreText -Wl,-framework,ImageIO -Wl,-framework,OpenGL"
        sources+=(--extra "$backend/aether_ui_macos.m")
        ;;
    MSYS*|MINGW*|CYGWIN*|x86_64-windows)
        cflags=""
        ldflags=""
        win_libs=(comctl32 gdiplus oleaut32 oleacc uxtheme gdi32 user32 ole32 uuid shell32
            shlwapi msimg32 dwmapi windowscodecs opengl32 imm32 comdlg32 winmm advapi32)
        if [[ "$control" == aether_ui_test_server.c ]]; then win_libs+=(ws2_32); fi
        sources+=(--extra "$backend/aether_ui_win32.c")
        if [[ -n "${VOXEL_TARGET:-}" ]]; then
            # Aether 0.975's cross linker does not forward custom link flags.
            # Its extra inputs can carry the Windows import archives directly.
            # libgcc supplies the x86 dispatch probe emitted by the Aether compiler.
            mingw=${VOXEL_MINGW_CC:-x86_64-w64-mingw32-gcc}
            for lib in "${win_libs[@]}" gcc; do
                archive=$("$mingw" "-print-file-name=lib$lib.a")
                if [[ ! -f "$archive" ]]; then
                    echo "Missing MinGW archive lib$lib.a for $VOXEL_TARGET" >&2
                    exit 1
                fi
                sources+=(--extra "$archive")
            done
            export ZIG_GLOBAL_CACHE_DIR="${ZIG_GLOBAL_CACHE_DIR:-$PWD/build/zig-global}"
            export ZIG_LOCAL_CACHE_DIR="${ZIG_LOCAL_CACHE_DIR:-$PWD/build/zig-local}"
        else
            printf -v ldflags ' -l%s' "${win_libs[@]}"
        fi
        output+=.exe
        ;;
    *) echo "No Aether UI desktop backend for $(uname -s)" >&2; exit 1 ;;
esac

mkdir -p build
export AETHER_CACHE_DIR="${AETHER_CACHE_DIR:-$PWD/build/cache}"
export AETHER_CFLAGS_EXTRA="${AETHER_CFLAGS_EXTRA:-} $cflags"
export AETHER_LDFLAGS_EXTRA="${AETHER_LDFLAGS_EXTRA:-} $ldflags"
build_args=(build src/main.ae \
    --lib "$ui_root" --lib "$engine_root/src" --lib "$engine_root/deps/aephysics" \
    "${sources[@]}")
if [[ -n "$target_flag" ]]; then build_args+=("$target_flag"); fi
"$compiler" "${build_args[@]}" -o "$output" "$@"
