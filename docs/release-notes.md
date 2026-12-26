# The Urbz: Sims in the City v0.6.0-jp.3

You need your own USA disc for the original Xbox. The
[README](https://github.com/julian-perge/urbz-recomp#readme) has the setup steps for
Windows, Linux and macOS.

## What is new since v0.6.0-jp.2

- This is the first version with a Mac package. It needs Apple Silicon and macOS 12 or newer.
  The compiler comes with the app. Install through [RecompLauncher](https://recomplauncher.com)
  or follow the [Safari steps with pictures](https://github.com/julian-perge/urbz-recomp/blob/master/README.md#mac-with-safari).
- In v0.6.0-jp.3, RecompLauncher offers 120 fps and **Your display's rate** alongside
  30 and 60 fps. Windows and Linux also offer 144, 240 and **No limit**.
- This is the first version with RecompLauncher support. It installs the game, sets it up
  from your disc and updates it. You can change the settings on the game's page.
- To quit with a controller after starting the game from RecompLauncher, save in the game,
  press both sticks in and hold them for one second. Then choose **Quit**.
- Without RecompLauncher, the game opens a launcher of its own. You choose your disc and the
  settings there.
- Choose **Modern** or **Original** under **HUD** on the game's page. The modern HUD now shows
  button names in the tutorial. For example, press **[A]** to start the Power Social.
- With Direct3D 12, the game keeps its compiled shaders for the next start.

On Linux, v0.6.0-jp.2 crashed on the first start in both tests of a new install. Starting the game
again worked. The crash did not recur in six fresh starts with the newer SDK. The cause is unknown.

## Where to find your saves

With RecompLauncher, open `recompdata/hdd/E` in the game's folder on any system.
Without it, open `hdd/E` beside the program on Windows or Linux. On a Mac, use
`~/Library/Application Support/Urbz/hdd/E`.

## Keep your saves from v0.6.0-jp.2

Close the game. To move to RecompLauncher, copy the `E` folder from `hdd` beside the old
program into `recompdata/hdd`.

`recompdata` is in the game's folder in RecompLauncher. The game makes `recompdata/hdd` when it
starts for the first time after the setup. To open that folder, choose **Game Settings** on the
game's page, then **Open** in the row **Saves**. Copy your saves before you save a new game, because
the copy can replace a save in the same slot.

Without RecompLauncher, copy the old `E` folder into the new `hdd` folder listed above.

## Known limits

- After **Create Urb**, the game can get stuck on "Loading, please wait..."
  ([#61](https://github.com/julian-perge/urbz-recomp/issues/61)). Close the game and start again.
  Once you reach the city, save early. The game stalled once in about 45 Windows runs in December
  and in none of 13 runs on December 25.
- The modern HUD shows a question mark for some letters and punctuation
  ([#99](https://github.com/julian-perge/urbz-recomp/issues/99)). Choose **Original** under **HUD** to use the game's font.
- After you load a save at 98th Ave, the radio can cover the last digits of the time under
  the address until the text fades ([#102](https://github.com/julian-perge/urbz-recomp/issues/102)).
- With Direct3D 12, the game can stop for one or two seconds in the city after an install, while it
  compiles shaders. In the test on Windows that happened twice. They are kept for the next start, and
  nothing is lost.
- A screen wider than 16:9 gets a 16:9 picture with black bars.
- On Windows with a high display scaling, such as 300%, RecompLauncher's setup window can hide its
  buttons. Press Tab to reach them.
- On a GNOME desktop, such as Ubuntu, RecompLauncher's Big Picture mode can stay hidden when the game
  closes. Press Alt+Tab to bring it back.
- Texture packs and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- macOS draws no point sprites.

## What nobody has tested with v0.6.0-jp.3

- A real controller. The tests used a virtual one.
- The sound. The tests ran without it.
- An AMD card and the Steam Deck.
- A long play session.

When something breaks, open an
[issue](https://github.com/julian-perge/urbz-recomp/issues) and add the log. To open its
folder in RecompLauncher, choose **Game Settings** on the game's page, then **Open** in the row
**Logs**.
