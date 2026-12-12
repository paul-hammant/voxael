#!/usr/bin/env bash

# Shared compiler-version preflight for Voxel's native and RexxAE builds.
require_aether() {
    local compiler=$1 output version major minor patch
    if ! output=$("$compiler" --version 2>&1); then
        echo "Could not query Aether compiler: $compiler" >&2
        return 1
    fi
    version=${output%%$'\n'*}
    if [[ ! $version =~ ^ae[[:space:]]+([0-9]+)\.([0-9]+)\.([0-9]+)([[:space:]]|$) ]]; then
        echo "Could not read the Aether version from: $version" >&2
        return 1
    fi
    major=${BASH_REMATCH[1]}
    minor=${BASH_REMATCH[2]}
    patch=${BASH_REMATCH[3]}
    if (( major == 0 && minor < 984 )); then
        echo "Voxel requires Aether 0.984.0 or later; found $major.$minor.$patch." >&2
        echo "Set AETHER_AE to a newer compiler (for example: AETHER_AE=/path/to/ae ./build.sh)." >&2
        return 1
    fi
}
