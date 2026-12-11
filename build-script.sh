#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

compiler=$(command -v "${AETHER_AE:-ae}")
compiler=$(cd "$(dirname "$compiler")" && pwd)/$(basename "$compiler")
source build-support/require-aether.sh
require_aether "$compiler"
rexx_root=$(cd "${REXXAE_ROOT:-../rexxae/RexxAE}" && pwd)
rexx_build="$PWD/build/rexxae"
host=$(uname -s)
mkdir -p "$rexx_build"
export AETHER_CACHE_DIR="${AETHER_CACHE_DIR:-$PWD/build/cache}"

target_flags=()
build_windows_runner() {
    (
        cd "$rexx_root"
        "$compiler" build "${target_flags[@]}" --emit=lib src/engine.ae \
            -o "$rexx_build/rexxae.dll"
    )
    cp "$rexx_build/rexxae.dll" build/rexxae.dll
    sed 's/^import rexxae$/import rexxae_host as rexxae/' \
        src/script.ae > build/script-win.ae
    "$compiler" build build/script-win.ae "${target_flags[@]}" \
        --extra src/rexxae_loader.c -o build/voxel-script.exe "$@"
}

case "${VOXEL_TARGET:-}" in
    x86_64-windows)
        case "$host" in
            MSYS*|MINGW*|CYGWIN*) build_windows_runner "$@"; exit 0 ;;
        esac
        export ZIG_GLOBAL_CACHE_DIR="${ZIG_GLOBAL_CACHE_DIR:-$PWD/build/zig-global}"
        export ZIG_LOCAL_CACHE_DIR="${ZIG_LOCAL_CACHE_DIR:-$PWD/build/zig-local}"
        target_flags=(--target=x86_64-windows)
        build_windows_runner "$@"
        exit 0
    ;;
    "") ;;
    *) echo "Unsupported Voxel runner target: $VOXEL_TARGET" >&2; exit 1 ;;
esac

case "$host" in
    Linux|FreeBSD) library=librexxae.so ;;
    Darwin) library=librexxae.dylib ;;
    MSYS*|MINGW*|CYGWIN*) build_windows_runner; exit 0 ;;
    *) echo "Voxel's RexxAE build supports Linux, FreeBSD, macOS, and Windows hosts." >&2; exit 1 ;;
esac

(
    cd "$rexx_root"
    "$compiler" build --emit=lib src/engine.ae -o "$rexx_build/$library"
)
"$compiler" build src/script.ae --lib "$rexx_build" -o build/voxel-script "$@"
