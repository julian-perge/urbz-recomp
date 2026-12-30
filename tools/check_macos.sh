#!/usr/bin/env bash
# Proof that the native macOS build exists, runs the owner's disc and reads a gamepad.
#
#   tools/check_macos.sh [build|scene|speed|pad|display|firststart|interrupt|update|tools|package|all]     (default: all)
#
# build  ./build.sh with no argument exits 0, and the built Urbz is a Mach-O executable that
#        was made from assets/default.xbe. It holds none of the game's translated code, loads
#        no library from Homebrew and runs on macOS 12.
# speed  Walk to the city once. Compare the HUD clock and SDK speed at all seven limits,
#        plus zoom, turn and pause menu repeats at 60, 144 and 240 fps.
# scene  The built game boots that XBE, is walked from the boot movies into the Create-an-Urb
#        room through its bridge (XBE_BRIDGE), and the frame it presents there is a lit 3D scene.
#        The frame is written to <evidence>/scene.png. Then the F1 panel opens for a picture
#        (<evidence>/panel.png). The bridge status must give the mouse cursor as hidden, shown and
#        hidden with the panel closed, open and closed, the log must name the icon of the disc, and
#        the panel command quit must end the game cleanly within 8 s (bustinout-recomp#176).
# pad    A virtual SDL gamepad (XBE_VIRTUAL_PAD) is attached inside the game, and START from
#        that pad alone must take the game from the title to the main menu.
# display     The game is walked into the Create-an-Urb room, and the aspect ratio, ultrawide and
#        resolution rows of the F1 panel are changed there (URBZ_PANEL). After each change the
#        picture in the window (XBE_CAPTURE_PRESENT) must have the place and size that the
#        settings give it. The panel must have no HDR row and must name fps_cap = 1 as
#        RecompLauncher does, an hdr setting must be logged as without effect, and Save must write
#        the rows to settings.toml and keep the HDR keys.
# firststart  The game as a player gets it: the executable and the compiler folder, with no
#        game code library. It must build the library from assets/ behind its progress window,
#        start on A from the gamepad, reach the Create-an-Urb room, and build nothing on the
#        second start.
# interrupt   The first-start build is stopped by a quit and then by a kill, and the start
#        after each must carry on from the files that were done. A default.xbe that is not
#        the one the game was made from must make the game ask, and build nothing.
# update After a first start, files of the compiler folder are changed and given an old date,
#        as when a newer release is unpacked over the game. The game must compile one file
#        again for a new build of the executable, and every file for a changed header.
# tools  The app that a player gets, on a Mac without Apple's developer tools and without Homebrew:
#        both are hidden from it. It must build its game code with the compiler that it brings,
#        and start the game with the MoltenVK that it brings.
# package     "./release.sh macos" makes the zip a player downloads, and release.py check must
#        accept it. Unpacked, its executable must pass the checks of build. A start with no
#        settings must open its launcher. The script of windows_drive.py clicks through the pages
#        there and presses PLAY. The game must build its code, reach the Create-an-Urb room and
#        build nothing on the second PLAY, and the signature of the app must stay valid.
#
# URBZ_SETTINGS holds lines that every mode but display and package adds to the settings.toml of
# its runs, for example URBZ_SETTINGS='aspect_ratio = "21:9"'.
#
# URBZ_BIN names another program for scene, speed, pad and display, for example the one in an
# unpacked release: URBZ_BIN=<folder>/Urbz.app/Contents/MacOS/Urbz
#
# URBZ_STATES names the file with the states that the walks wait for, in place of
# tools/states.toml. The calls of a walk go to <evidence>/<name>-walk.log.
#
# Evidence goes to $URBZ_EVIDENCE_DIR, or out/evidence when that is unset. Each mode prints
# PASS or FAIL lines and exits 0 only when every criterion of the mode passed.
set -uo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

MODE="${1:-all}"
PRESET="macos-release"
BIN="${URBZ_BIN:-out/build/${PRESET}/Urbz}"
XBE="assets/default.xbe"
WANT_SHA1="${URBZ_XBE_SHA1:-5712b6a3e2eaaacfcae228cf6154ade499a0033c}"
EVIDENCE="${URBZ_EVIDENCE_DIR:-out/evidence}"
# The executable is 10.8 MB without the game's translated code and was 19.8 MB with it.
MAX_EXE_BYTES=16000000
# CMAKE_OSX_DEPLOYMENT_TARGET in CMakeLists.txt
WANT_MINOS="12.0"

fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }

need_macos() {
    [ "$(uname -s)" = "Darwin" ] || fail "host is $(uname -s), this check is for macOS"
}

need_xbe() {
    [ -f "$XBE" ] || fail "$XBE is missing"
    local got
    got="$(shasum -a 1 "$XBE" | cut -d' ' -f1)"
    [ "$got" = "$WANT_SHA1" ] || fail "$XBE has SHA-1 $got, expected $WANT_SHA1"
    pass "$XBE has SHA-1 $got"
}

# The binary exists, is Mach-O, and carries the SHA-1 of the XBE it was recompiled from.
need_binary() {
    [ -f "$BIN" ] || fail "no built binary at $BIN"
    local kind
    kind="$(file -b "$BIN")"
    case "$kind" in
        *Mach-O*executable*) pass "$BIN: $kind" ;;
        *) fail "$BIN is not a Mach-O executable: $kind" ;;
    esac
    [ -x "$BIN" ] || fail "$BIN is not executable"
    LC_ALL=C grep -a -q -F "$WANT_SHA1" "$BIN" || fail "$BIN was not built from the XBE with SHA-1 $WANT_SHA1"
    pass "$BIN was built from the XBE with SHA-1 $WANT_SHA1"
    # Every function of the game's translated code is named sub_<address>. The names would show
    # that the code is in the executable, and so would its size.
    local functions size
    functions="$(nm "$BIN" 2>/dev/null | grep -c -E ' _(__imp__)?sub_[0-9A-Fa-f]{8}$')"
    [ "$functions" -eq 0 ] || fail "$BIN holds $functions sub_ symbols of the game's translated code"
    size="$(wc -c < "$BIN")"
    [ "$size" -lt "$MAX_EXE_BYTES" ] || fail "$BIN is $size bytes, too large for an executable without the game's code"
    pass "$BIN holds no sub_ symbols and is $size bytes"
    if otool -L "$BIN" | grep -E '/opt/homebrew|/usr/local'; then
        fail "$BIN loads a library from Homebrew (lines above)"
    fi
    pass "$BIN loads only libraries of macOS"
    local minos
    minos="$(otool -l "$BIN" | awk '/LC_BUILD_VERSION/{found=1} found && /minos/{print $2; exit}')"
    [ "$minos" = "$WANT_MINOS" ] || fail "$BIN is built for macOS $minos, expected $WANT_MINOS"
    pass "$BIN is built for macOS $minos and later"
}

check_build() {
    need_macos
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

run_driver() {
    local mode="$1"
    shift
    need_macos
    need_xbe
    need_binary
    command -v uv >/dev/null 2>&1 || fail "uv is not installed (tools/macos_drive.py runs through uv)"
    mkdir -p "$EVIDENCE"
    uv run --quiet --script tools/macos_drive.py "$mode" --bin "$BIN" --stage "out/check/$mode" --evidence "$EVIDENCE" "$@"
    local rc=$?
    [ "$rc" -eq 0 ] || fail "$mode (driver exited $rc)"
    pass "$mode"
}

# The app of the zip that a player gets, unpacked into out/check. The zip lies in a folder of its
# own, because release.py check looks at the names of all files beside it.
unpack_app() {
    local zip="Urbz-v0.0.0-jp.0-macos-arm64.zip" folder="out/check/package"
    ./release.sh macos || fail "./release.sh macos exited $?"
    rm -rf "$folder"
    mkdir -p "$folder/unpacked"
    mv "$zip" "$folder/"
    ditto -x -k "$folder/$zip" "$folder/unpacked" || fail "$zip does not unpack"
    BIN="$folder/unpacked/Urbz.app/Contents/MacOS/Urbz"
}

check_tools() {
    need_macos
    unpack_app
    run_driver tools
}

check_package() {
    need_macos
    unpack_app
    uv run tools/release/release.py check out/check/package/*.zip || fail "release.py refuses the zip"
    EVIDENCE="$EVIDENCE/package"
    run_driver launcherstart
    pass "package"
}

case "$MODE" in
    build) check_build ;;
    scene|speed) run_driver "$MODE" ;;
    firststart) run_driver firststart ;;
    interrupt) run_driver interrupt ;;
    update) run_driver update ;;
    tools) check_tools ;;
    package) check_package ;;
    pad) run_driver pad ;;
    display) run_driver display ;;
    ab) shift; run_driver ab "$@" ;;
    verify) shift; run_driver verify "$@" ;;
    all)
        rc=0
        for m in build scene pad display firststart interrupt update tools package; do
            echo "=== tools/check_macos.sh $m ==="
            ( "$SELF" "$m" ) || rc=1
            echo
        done
        if [ "$rc" -eq 0 ]; then echo "ALL PASS"; else echo "SOME CHECKS FAILED"; fi
        exit "$rc"
        ;;
    *)
        echo "usage: tools/check_macos.sh [build|scene|speed|pad|display|firststart|interrupt|update|tools|package|all]" >&2
        echo "       tools/check_macos.sh ab|verify [options]   (tools/macos_drive.py --help lists them)" >&2
        exit 2
        ;;
esac
