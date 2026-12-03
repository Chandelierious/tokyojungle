# launcher.ini switches without a control in the launcher

The launcher writes the settings from its dialog to `launcher.ini`. The entries
below are read from the same file but have no control yet. Add them by hand.

| Section | Key | Effect |
| --- | --- | --- |
| `[game]` | `skip_tutorial=1` | Same as the "Skip the Survival tutorial" checkbox: a new save is not sent into the tutorial. It stays playable from the Story list. |
| `[video]` | `aspect=21:9` | Camera aspect (`W:H` or a number from 1 to 4). Default: the primary monitor's aspect in full screen, 16:9 in a window. `off` keeps 16:9. |
| `[experiments]` | `vblank_hz=120` | Emulated refresh rate, 30 to 480. `display` uses the primary monitor's current rate. The PS3 game ran at 60. The game takes its time step from the real clock, so most logic keeps its speed; anything counted in frames does not. |
| `[env]` | `NAME=value` | Sets any `TJ_*` or `LAJUNGLA_*` environment switch for the game, e.g. a diagnostic. |

## Diagnostics used for the wide-screen work

- `TJ_DRAW_LIST_DUMP=<n>`: every n-th frame (1 means every 600th), up to 16
  times, write that frame's draw list to `logs\stderr.log` as `[TJ-DRAWLIST]`
  lines: vertex-program hashes, target, viewport, depth and blend state,
  texture, bounds of the input positions, the `mtx` constants and the squeeze
  applied. `prog=` is a hash of the vertex program itself and can be matched
  against the 75 vertex programs stored in the executable.
- `TJ_HUD_SQUEEZE=<x scale or auto>`: experimental un-stretch of the 2D layer.
  A draw is scaled horizontally about the screen centre when its vertex
  program reads `mtx` (constants 0..3), `mtx` has no perspective, the draw
  targets a display buffer and it is not a quad spanning the full width.
  `auto` uses 16:9 divided by the camera aspect.
  - `TJ_HUD_SQUEEZE_TARGET=any`: also squeeze draws into other targets.
  - `TJ_HUD_SQUEEZE_TARGET=<hex>,...`: squeeze only draws into these colour
    targets (`surf=` in a capture).
  - `TJ_HUD_SQUEEZE_VS=<hex>,...`: squeeze exactly the vertex programs with
    these `prog=` hashes instead of using the automatic rule.
  - `TJ_HUD_SQUEEZE_FULL=<x0>,<x1>`: with `_VS`, the input x range that marks
    a full-width quad of a program without `mtx`.

Known limits of the squeeze: scissor rectangles are not adjusted, and 2D
elements the game positions from 3D points (markers over world objects) move
toward the centre with everything else.
