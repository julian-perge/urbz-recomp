# Frame rate and game speed

On Linux, the city clock advanced 0.7926 to 0.7942 game minutes per real second
with the [test package at 20462af](https://github.com/julian-perge/urbz-recomp/commit/20462afc9118a3b614ff44598e70ca53c42ea30d).
The test covered 30, 60, 120, 144 and 240 fps, **Your display's rate** and **No limit**.
Without a limit the game reached 1171 fps.

The [camera check](../tools/camera_check.py) held the right stick for 0.12 seconds to zoom
and 0.5 seconds to turn. Each number is the mean of five holds.

| Limit (fps) | Zoom (game units) | Turn (degrees) |
| --- | --- | --- |
| 60 | 9.22 | 49.89 |
| 144 | 9.10 | 49.95 |
| 240 | 9.31 | 49.97 |
