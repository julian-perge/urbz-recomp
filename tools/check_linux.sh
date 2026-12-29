#!/usr/bin/env bash
# Check that the native Linux build draws the Create-an-Urb room from the owner's disc.
#
#   tools/check_linux.sh [build|scene|speed|all]     (default: all)
#
# build  ./build.sh exits 0, and the built Urbz is an x86-64 ELF executable that was
#        made from assets/default.xbe. It holds none of the game's translated code.
# speed  Walk to the city once. Compare the HUD clock and SDK speed at all seven limits,
#        plus zoom, turn and pause menu repeats at 60, 144 and 240 fps.
# scene  The built game boots that XBE on an empty hard disk with its bridge on (XBE_BRIDGE).
#        tools/scene_walk.py walks it into the Create-an-Urb room. The game must draw the room
#        and present a lit 3D scene (<evidence>/scene.png). Then the F1 panel (<evidence>/panel.png),
#        the mouse cursor, the icon and the exit are checked as in tools/check_macos.sh scene.
# all    build and scene.
#
# scene needs uv and a desktop session. It writes the xbe-drive calls of the walk to
# <evidence>/scene-walk.log and the game log to <evidence>/scene.log.
# URBZ_STATES names a file of states for the walk in place of tools/states.toml.
#
# Evidence goes to $URBZ_EVIDENCE_DIR, or out/evidence when that is unset. Each mode prints
# PASS or FAIL lines and exits 0 only when every criterion of the mode passed.
set -uo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

MODE="${1:-all}"
BIN="out/build/linux-release/Urbz"
XBE="assets/default.xbe"
WANT_SHA1="${URBZ_XBE_SHA1:-5712b6a3e2eaaacfcae228cf6154ade499a0033c}"
EVIDENCE="${URBZ_EVIDENCE_DIR:-out/evidence}"

fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }

need_xbe() {
    [ "$(uname -s)" = "Linux" ] || fail "host is $(uname -s), this check is for Linux"
    [ -f "$XBE" ] || fail "$XBE is missing"
    local got
    got="$(sha1sum "$XBE" | cut -d' ' -f1)"
    [ "$got" = "$WANT_SHA1" ] || fail "$XBE has SHA-1 $got, expected $WANT_SHA1"
    pass "$XBE has SHA-1 $got"
}

count_linked_game_objects() {
    ninja -C "$(dirname "$BIN")" -t commands -s "$1" | tr ' ' '\n' | grep -c '/x86_recomp[^/]*\.o$'
}

need_binary() {
    [ -f "$BIN" ] || fail "no built binary at $BIN: run tools/check_linux.sh build"
    [ -x "$BIN" ] || fail "$BIN is not executable"
    local kind
    kind="$(file -b "$BIN")"
    case "$kind" in
        ELF\ 64-bit*executable*x86-64*) pass "$BIN: ${kind%%, dynamically*}" ;;
        *) fail "$BIN is not an x86-64 ELF executable: $kind" ;;
    esac
    LC_ALL=C grep -a -q -F "$WANT_SHA1" "$BIN" || fail "$BIN was not built from the XBE with SHA-1 $WANT_SHA1"
    pass "$BIN was built from the XBE with SHA-1 $WANT_SHA1"
    local functions in_library in_executable
    functions="$({ nm "$BIN"; nm -D "$BIN"; } 2>/dev/null | grep -c -E ' (__imp__)?sub_[0-9A-Fa-f]{8}$')"
    [ "$functions" -eq 0 ] || fail "$BIN holds $functions sub_ symbols of the game's translated code"
    in_library="$(count_linked_game_objects Urbz.so)"
    [ "$in_library" -gt 0 ] || fail "the build files name no game code in $BIN.so, so they prove nothing about $BIN"
    in_executable="$(count_linked_game_objects Urbz)"
    [ "$in_executable" -eq 0 ] || fail "$BIN is linked with $in_executable files of the game's translated code"
    pass "$BIN holds no sub_ symbols and is linked with none of the game's translated code"
}

check_build() {
    need_xbe
    mkdir -p out/check
    echo "--- ./build.sh (log: out/check/build.log) ---"
    ./build.sh > out/check/build.log 2>&1
    local rc=$?
    tail -n 12 out/check/build.log
    [ "$rc" -eq 0 ] || fail "./build.sh exited $rc"
    pass "./build.sh exited 0"
    need_binary
    pass "build"
}

check_run() {
    need_xbe
    need_binary
    command -v uv >/dev/null 2>&1 || fail "uv is not installed (tools/linux_drive.py runs through uv)"
    uv run --quiet --script tools/linux_drive.py "$MODE" --bin "$BIN" --stage "out/check/$MODE" --evidence "$EVIDENCE"
    local rc=$?
    [ "$rc" -eq 0 ] || fail "$MODE (driver exited $rc)"
    pass "$MODE"
}

case "$MODE" in
    build) check_build ;;
    scene|speed) check_run ;;
    all)
        rc=0
        for m in build scene; do
            echo "=== tools/check_linux.sh $m ==="
            ( "$SELF" "$m" ) || rc=1
            echo
        done
        if [ "$rc" -eq 0 ]; then echo "ALL PASS"; else echo "SOME CHECKS FAILED"; fi
        exit "$rc"
        ;;
    *) echo "usage: tools/check_linux.sh [build|scene|speed|all]" >&2; exit 2 ;;
esac
