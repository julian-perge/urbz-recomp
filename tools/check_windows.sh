#!/usr/bin/env bash
# Proof that the native Windows build runs the owner's disc into the city, and the frame times
# the game has there. Run it from MSYS2 or Git Bash after build.bat.
#
#   tools/check_windows.sh [build|city|perf|all]     (default: all)
#
# build  out/build/release/Urbz.exe exists, was made from assets/default.xbe and has its game
#        code DLL beside it. The check does not build: run build.bat first.
# city   city [vulkan|d3d12|d3d11]. The built game boots that XBE in the named renderer (without
#        a name: vulkan, then d3d12), is walked from the boot movies through Create-an-Urb into
#        the city with scripted pad pulses (URBZ_STEP), and the frame it presents on the rooftop
#        where the game starts is not black. The frame is written to
#        <evidence>/city-<renderer>.png.
# perf   perf <renderer> <label> [options]. The same walk. The Urb stands on the rooftop and the
#        game waits for the player, so every run draws the same frames. The check reads the lines
#        the game logs once a second with XBE_PERF and writes their median, lowest and highest
#        value to <evidence>/perf-<label>.json.
#        Options: --seconds N (default 30), --uncapped (no frame cap and no vsync),
#        --draws N (fail when the scene does not have about N draws per frame, 801 here),
#        --env NAME=VALUE (a switch for the game, can be given more than once).
# all    build, then city in vulkan and in d3d12.
#
# Each run mutes the sound (XBE_MUTE). Evidence goes to $URBZ_EVIDENCE_DIR, or out/evidence
# when that is unset. Each mode prints PASS or FAIL lines and exits 0 only when every
# criterion of the mode passed.
set -uo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

MODE="${1:-all}"
BIN="out/build/release/Urbz.exe"
XBE="assets/default.xbe"
WANT_SHA1="${URBZ_XBE_SHA1:-5712b6a3e2eaaacfcae228cf6154ade499a0033c}"
EVIDENCE="${URBZ_EVIDENCE_DIR:-out/evidence}"

fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }

need_xbe() {
    [ -f "$XBE" ] || fail "$XBE is missing"
    local got
    got="$(sha1sum "$XBE" | cut -d' ' -f1)"
    [ "$got" = "$WANT_SHA1" ] || fail "$XBE has SHA-1 $got, expected $WANT_SHA1"
    pass "$XBE has SHA-1 $got"
}

need_binary() {
    [ -f "$BIN" ] || fail "no built game at $BIN: run build.bat"
    LC_ALL=C grep -a -q -F "$WANT_SHA1" "$BIN" || fail "$BIN was not built from the XBE with SHA-1 $WANT_SHA1"
    pass "$BIN was built from the XBE with SHA-1 $WANT_SHA1"
    [ -f "${BIN%.exe}.dll" ] || fail "no game code at ${BIN%.exe}.dll: run build.bat"
    pass "${BIN%.exe}.dll is there"
}

check_build() {
    need_xbe
    need_binary
}

drive() {
    command -v uv >/dev/null || fail "uv is not on PATH"
    uv run --quiet tools/windows_drive.py "$@"
}

check_city() {
    local renderer="$1"
    need_xbe
    need_binary
    drive city --bin "$BIN" --stage "out/check/city-$renderer" --evidence "$EVIDENCE" --renderer "$renderer"
}

check_perf() {
    [ "$#" -ge 2 ] || { echo "usage: tools/check_windows.sh perf <renderer> <label> [options]" >&2; exit 2; }
    local renderer="$1" label="$2"
    shift 2
    need_xbe
    need_binary
    drive perf --bin "$BIN" --stage out/check/perf --evidence "$EVIDENCE" --renderer "$renderer" --label "$label" "$@"
}

case "$MODE" in
    build) check_build ;;
    city)
        if [ "$#" -ge 2 ]; then
            check_city "$2"
        else
            rc=0
            for r in vulkan d3d12; do ( check_city "$r" ) || rc=1; done
            exit "$rc"
        fi
        ;;
    perf) shift; check_perf "$@" ;;
    all)
        rc=0
        for m in build "city vulkan" "city d3d12"; do
            echo "=== tools/check_windows.sh $m ==="
            # shellcheck disable=SC2086
            ( "$SELF" $m ) || rc=1
            echo
        done
        if [ "$rc" -eq 0 ]; then echo "ALL PASS"; else echo "SOME CHECKS FAILED"; fi
        exit "$rc"
        ;;
    *) echo "usage: tools/check_windows.sh [build|city|perf|all]" >&2; exit 2 ;;
esac
