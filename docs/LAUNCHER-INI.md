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
  lines: vertex-program hash, target, viewport, depth and blend state, texture,
  bounds of the input positions and two constant banks.
- `TJ_HUD_SQUEEZE=<x scale or auto>`, `TJ_HUD_SQUEEZE_VS=<hex hashes>`,
  `TJ_HUD_SQUEEZE_FULL=<x0>,<x1>`: scale the draws of the listed vertex
  programs horizontally about the screen centre (experimental un-stretch of
  the 2D layer). `auto` uses 16:9 divided by the camera aspect. Quads whose
  input positions span the whole `x0..x1` range are left alone.
