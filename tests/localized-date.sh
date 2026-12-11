#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
compiler=${CC:-cc}
temporary=$(mktemp -d)
wine_prefix=
cleanup() {
    if [[ -n $wine_prefix ]] && command -v wineserver >/dev/null; then
        WINEPREFIX="$wine_prefix" wineserver -k >/dev/null 2>&1 || true
    fi
    rm -rf "$temporary"
}
trap cleanup EXIT
mkdir -p "$repo/build"
"$compiler" "$repo/src/locale.c" "$repo/tests/localized-date.c" \
    -o "$repo/build/test-localized-date"
LC_ALL=C "$repo/build/test-localized-date" "THU  10  DEC" "MON  5  OCT"

if command -v localedef >/dev/null && \
    [[ -r /usr/share/i18n/locales/fr_FR && -r /usr/share/i18n/charmaps/UTF-8.gz ]]; then
    mkdir -p "$temporary/locales"
    localedef --no-archive -i fr_FR -f UTF-8 "$temporary/locales/fr_FR.UTF-8"
    LOCPATH="$temporary/locales" LC_ALL=fr_FR.UTF-8 \
        "$repo/build/test-localized-date" "JEU.  10  DÉC." "LUN.  5  OCT."
else
    echo "French UTF-8 locale sources unavailable; non-English locale case skipped."
fi

if command -v localedef >/dev/null && \
    [[ -r /usr/share/i18n/locales/tr_TR && -r /usr/share/i18n/charmaps/UTF-8.gz ]]; then
    mkdir -p "$temporary/locales"
    localedef --no-archive -i tr_TR -f UTF-8 "$temporary/locales/tr_TR.UTF-8"
    LOCPATH="$temporary/locales" LC_ALL=tr_TR.UTF-8 \
        "$repo/build/test-localized-date" "PRŞ  10  ARA" "PZT  5  EKI"
else
    echo "Turkish UTF-8 locale sources unavailable; locale-independent casing case skipped."
fi

mingw=${MINGW_CC:-x86_64-w64-mingw32-gcc}
if command -v "$mingw" >/dev/null && command -v wine >/dev/null && command -v winepath >/dev/null; then
    wine_prefix="$temporary/wine-prefix"
    runtime="$temporary/wine-runtime"
    mkdir -p "$runtime"
    chmod 700 "$runtime"
    "$mingw" "$repo/src/locale.c" "$repo/tests/localized-date.c" \
        -o "$repo/build/test-localized-date.exe"
    windows_binary=$(WINEPREFIX="$wine_prefix" XDG_RUNTIME_DIR="$runtime" WINEDEBUG=-all \
        winepath -w "$repo/build/test-localized-date.exe")
    WINEPREFIX="$wine_prefix" XDG_RUNTIME_DIR="$runtime" WINEDEBUG=-all \
        wine "$windows_binary" "THU  10  DEC" "MON  5  OCT"
fi
