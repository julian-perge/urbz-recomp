# How the game reads the controller and draws

Read this before you change `src/common/input_kbm.cpp`, a hook on the camera, or the cheats. The addresses
are those of `default.xbe`. They were compared with the recompiled code and the bytes of the XBE on
2027-01-01, except where a line says otherwise.

## From the controller to the game

The game has one way in, an Xbox controller. `XInputGetState` is called at `0x1921C0`, once for each pad and
pass of the pad manager `sub_001929B0`. So the keyboard and the mouse have to become a controller too.

`sub_001923A0` turns the state into the game's own button word. A face button or a trigger counts as pressed
for every value above 0.

| Button | Bit | Button | Bit |
| --- | --- | --- | --- |
| White | `0x1` | Left stick click | `0x200` |
| Black | `0x2` | Right stick click | `0x400` |
| Left trigger | `0x4` | Start | `0x800` |
| Right trigger | `0x8` | Up | `0x1000` |
| Y | `0x10` | Right | `0x2000` |
| B | `0x20` | Down | `0x4000` |
| A | `0x40` | Left | `0x8000` |
| X | `0x80` | Left stick up, right, down, left | `0x10000`, `0x20000`, `0x40000`, `0x80000` |
| Back | `0x100` | Right stick up, right, down, left | `0x100000`, `0x200000`, `0x400000`, `0x800000` |

## Actions

The game asks for an action and not for a button. The table at `0x2E0FB8` has 58 rows of an action and a
button mask, and `sub_000118B0` installs it. `sub_0001CAA0` asks whether an action was just pressed, and
`sub_0001CA30` whether it is held.

| Action | Buttons | Use |
| --- | --- | --- |
| 1, 2, 3, 4 | The D-pad and the left stick: up, down, left, right | Move in menus. So the keys of both work there |
| 13, 14 | White, black | Choose another target |
| 15 | The four directions of the right stick | The camera. It stands still while a menu has claimed them (`0x1F9A6`, `0x1FC80`) |
| 34, 35 | The triggers | The speed of the game |

No row has the click of a stick. The uses of 13, 14, 34 and 35 come from a reading of 2026-10-14, and no run
has shown them.

## The camera

The camera reads the right stick as a number and not as a direction. `sub_0001F970` turns it by the X axis.
`sub_0001FC20` changes the distance at `+0x450` by the Y axis, and takes the pitch and the field of view from
that distance. So there is no separate tilt, and the mouse wheel acts on the Y axis.

## Cheats

The **Cheats** section of the F1 panel enters eight of the game's twelve codes. Each code also works on the
controller, when each button follows within a second of the one before. The game writes the table in
`sub_0004A300`, and the comment at the top of `src/game/cheats.cpp` says how a code takes effect.

| Row | Buttons | Row in the F1 panel | Effect |
| --- | --- | --- | --- |
| 0 | Left Y Down A X | Cheat gnome | The gnome appears |
| 1 | White B R L Black | | The gnome gives money |
| 2 | R L Down Black Left B | Fill all motives | The gnome fills the motives |
| 3 | L Black Right X Left | Acquire skill | The gnome gives nine objects for skills |
| 4 | R Left B Down White | | Opens all districts |
| 5 | Black Up Y Down R | Unlock all socials | |
| 6 | Black Down R L Down Y | | Moves the clock 6 hours ahead |
| 7 | L R A Down Black | Max physical | |
| 8 | L B A Black Down Y | Max mental | |
| 9 | Y Down Black A B | Max artistic | |
| 10 | Down Black Right X Left | Power social | The gnome gives all items for power socials |
| 11 | L R R L Right | | Plays a sound |

L and R are the triggers. The buttons are read from the code. The effects come from the scripts of the cheat
gnome on the disc, and no run has shown those of rows 1, 4, 6 and 11.

## Drawing

The game does not draw everything through Direct3D. `sub_001DF070` writes vertex constants straight into the
list of commands for the graphics chip (`0x1DF09D`), and the functions at `0x24EE60`, `0x24EEA0`, `0x24EF00`
and `0x24EF50` write the vertices of 2D elements there. The SDK reads this list before each draw
(`Walk` in `sdk/runtime/xdk/d3d8.cpp`). In October 2026 an SDK that
skipped parts of it showed a black scene after the title, and menus without text.
