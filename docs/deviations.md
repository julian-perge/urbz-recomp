# Where the port changes the original game

The port runs the game's own code, recompiled from the disc. This file lists each place where
the port changes what that code does, the rules that decide such a change, and the known
differences that nobody has changed yet. The addresses are those of `default.xbe`.

The runtime that stands in for the console's hardware and system software is not listed here.
See [sdk.md](sdk.md) for it.

## The rules

Julian set these rules on 2026-12-28 for The Sims Bustin' Out
([bustinout-recomp#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). They hold for
The Urbz too ([#119](https://github.com/julian-perge/urbz-recomp/issues/119)).

1. **A higher frame rate makes the picture smoother. It changes no speed.** Everything takes
   the time that it takes on the console at 60 Hz. A PAL disc has 50 Hz as its reference. This
   port runs the NTSC disc only, and its code has one tick size, 1/60 s (`0x18E0E9`).
2. **The kind of code decides how it keeps its speed.**
   - Code that multiplies by the frame time at `[0x2E2A80]` stays as it is.
   - Code that moves something by a fixed step in each frame gets its step scaled by the frame
     time.
   - Code that counts frames for something that is on or off, for a timer or for the clock of a
     script runs on a tick of 60 Hz.
3. **What the original game does at 60 Hz stays**, also when a player reports it as a fault.
   It changes only when evidence shows that the original game does something else. Evidence is the
   game's code in Ghidra.
4. **Each change gets a row in this file**, in the pull request that makes the change.
   `blood run recomp.main -- docs` fails when a file in `src/game` replaces a function that this
   file does not name.

## Changes to the speed of the game

| Function | The original game | The port | Switch |
| --- | --- | --- | --- |
| `sub_0018E360`: the frame step | Counts the time of a frame in whole ticks of 1/60 s, with at least one tick, so the game runs faster above 60 fps | Counts ticks of 1 ms, so the world moves by the time that passed. The ceiling of 0.25 s for one frame stays | `URBZ_NO_STEP=1` runs the original |
| `sub_0001FC20`: the camera zoom | Moves the camera by the stick's value in each frame | The step is scaled by the frame time | `URBZ_NO_ZOOM=1` |
| `sub_0018D6D0`: the repeat of a held button | Counts its delay in calls, two in each frame | The delay follows the frame time | `URBZ_NO_REPEAT=1` |
| `sub_0001D530`: the repeat of a held direction in a menu | Repeats faster at a higher frame rate | Runs at most 60 times a second for each direction | `URBZ_NO_UIGATE=1` |
| `sub_0001F0E0`: the return of an idle camera | Gains the same speed in each frame | The gain is scaled by the frame time | `URBZ_NO_IDLECAM=1` |
| `sub_0001F320`: the camera of a fixed shot | Moves by a fixed step in each frame | The step is scaled by the frame time | `URBZ_NO_SHOTCAM=1` |
| `sub_000FB840`: the update of the sound scripts | Adds 1 to two clocks and steps each script, once in each frame | Runs at most 60 times a second | `URBZ_NO_CONSOLE_RATE=1` |
| `sub_000B3B90`: the update of the sound manager | Adds 1 to a clock of its own in each frame | That clock goes up at most 60 times a second. The rest runs in each frame | `URBZ_NO_CONSOLE_RATE=1` |
| `sub_0012F2D0`: the interaction menu | Opens and closes in 8 frames, and scrolls in 5 | While it counts these frames, it runs at most 60 times a second. While it waits for a button, it runs in each frame | `URBZ_NO_CONSOLE_RATE=1` |
| `sub_001302E0`, `sub_00130640`: the action queue on the HUD | Moves an entry in or out in 10 frames | The countdown goes down at most 60 times a second. The buttons are read in each frame | `URBZ_NO_CONSOLE_RATE=1` |
| `sub_00020880`: the camera that follows the Urb | Closes 0.3 of the distance outside its free area in each frame | Closes the share that gives the same speed at every frame rate | `URBZ_NO_CONSOLE_RATE=1` |
| `sub_0017E400`, `sub_0017C1E0`: the height of a selection cursor | Closes 0.3 of the height that is left in each frame | As the row above | `URBZ_NO_CONSOLE_RATE=1` |
| `sub_000BD250`: the fades of sounds and music | Turns the length of a fade into a count, 1 for each 33 ms, and takes 1 in each frame. At 60 fps a fade so takes half of the length that was asked for | The count goes down at most 60 times a second, and the two volume steps of the music are scaled by the frame time. At 60 fps a fade keeps the length that it has in the original | `URBZ_NO_CONSOLE_RATE=1` |

Below 60 fps the rows with a tick keep one step in each frame, as in the original. The scaled steps
follow the frame time there, so they keep the speed that they have at 60 fps. The two volume steps of
the music are the exception: below 60 fps they stay as in the original.

`URBZ_NO_STEP=1` also gives the rows of `URBZ_NO_CONSOLE_RATE` their original rate, because nothing
then measures the frame time for them.

[frame-rate.md](frame-rate.md#code-that-counts-frames-2026-12-29) explains the last seven rows and
has their measurements. [status.md](status.md#frame-rate-and-game-speed) has the research for the
others.

## Other changes

| Function | The original | The port | Switch |
| --- | --- | --- | --- |
| `D3DDevice_InsertCallback` at `0x24E320` | Writes a callback into the list of commands for the graphics chip, whose interrupt runs it later | Runs the callback at once | None |
| `sub_00229760`: the walk over the HUD movie | Draws the game's own HUD | With the modern HUD, hides the parts that the port draws itself, and asks for the motive values in time | `URBZ_NO_HUDHIDE=1`, `URBZ_NO_HUDREFRESH=1` |
| `sub_00011E00`: the update of the application | Reads the cheat codes from the controller | Enters the buttons of a cheat that the player chose in the F1 panel, then runs the original | None |

Three more hooks run the original function and change nothing by default. `sub_001416C0` notes which
HUD object the movie reads. `sub_00173300` scales a stick only for the handlers named in
`XBE_BIND_SCALE`. `sub_000988B0` opens the districts on the subway only with
`URBZ_UNLOCK_DISTRICTS=1`.

## Known differences that nobody has changed yet

Both rows come from the code only. No run has shown an effect that a player can see or hear.

| What happens | Function | At 60 fps | At 240 fps |
| --- | --- | --- | --- |
| The game keeps the answer to "can the Urb use this object" for 30 to 93 frames | `0x056450`, `0x0567E0` | Asks again after 0.5 to 1.6 s | After 0.1 to 0.4 s |
| A sound waits 15 frames when 4 others are loading | `0x0BCC50` | 250 ms | 63 ms |
