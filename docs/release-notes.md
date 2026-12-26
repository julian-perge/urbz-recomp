# Release notes

This release works with [RecompLauncher](https://recomplauncher.com) on Windows and Linux. The
[README](https://github.com/julian-perge/urbz-recomp#readme) has the steps, the disc that you
need and what your computer needs.

## What is new since v0.6.0-jp.2

- RecompLauncher installs the game, sets it up from your disc and updates it. The game's settings
  are on its page there.
- When RecompLauncher started the game, a controller can quit it. Press both sticks in and hold
  them for one second, then choose **Quit**. Save in the game first.
- Without RecompLauncher, the game opens a launcher of its own. You choose your disc and the
  settings there.
- Choose **Modern** or **Original** under **HUD** on the game's page. The modern HUD now shows
  button names in the tutorial. For example, press **[A]** to start the Power Social.
- With Direct3D 12, the game keeps its compiled shaders for the next start.

On Linux, v0.6.0-jp.2 crashed on the first start in both tests of a new install. Starting the game
again worked. The crash did not recur in six fresh starts with the newer SDK. The cause is unknown.

## Keep your saves from v0.6.0-jp.2

Your saves stay in the folder `hdd` beside the program. To take them along, close the game and copy
`hdd/E` into `recompdata/hdd`.

`recompdata` is in the game's folder in RecompLauncher. The game makes `recompdata/hdd` when it
starts for the first time after the setup. To open that folder, choose **Game Settings** on the
game's page, then **Open** in the row **Saves**. Copy your saves before you save a new game, because
the copy can replace a save in the same slot.

Without RecompLauncher, copy `hdd/E` into the folder `hdd` beside the new program.

## Known limits

- After **Create Urb**, the game can get stuck on "Loading, please wait..."
  ([#61](https://github.com/julian-perge/urbz-recomp/issues/61)). Close the game and start again.
  Once you reach the city, save early. The game stalled once in about 45 Windows runs in December
  and in none of 13 runs on December 25.
- A screen wider than 16:9 gets a 16:9 picture with black bars.
- On a GNOME desktop, such as Ubuntu, RecompLauncher's Big Picture mode can stay hidden when the game
  closes. Press Alt+Tab to bring it back.
- Texture packs and HDR work on Windows only.
- There is no macOS package.

## What nobody has tested

- A real controller. The tests used a virtual one.
- The sound. The tests ran without it.
- An AMD card and the Steam Deck.
- A long play session.

When something breaks, open an
[issue](https://github.com/julian-perge/urbz-recomp/issues) and add the log. To open its
folder in RecompLauncher, choose **Game Settings** on the game's page, then **Open** in the row
**Logs**.
