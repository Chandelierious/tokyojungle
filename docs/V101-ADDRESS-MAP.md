# Address map: v1.00 to v1.01

The port names places in the game by address. Update 1.01 moved every one of
them. This is the list of addresses the port uses outside `scripts/post_lift.py`
and `src/hle_imports.h` (the 1.01 port commit covers those two), with where each
went.

Every row was produced by `scripts/map_guest_addresses.py` from the two
decrypted ELFs. As a check, the same tool reproduces five addresses the 1.01
port commit had already found on its own: `0x1F0BC0`, `0x1E7404`, `0x153834`,
`0x1F0EBC` and `0x1EFC5C`.

| ELF | SHA-256 |
|---|---|
| v1.00 | `6d253f6429485b43b816fd6884611377626ee95db5dd9200ea58395c93a0812d` |
| v1.01 | `0929cfa2730b75200553bbb9b352d182e96ff87f2488479c71159bdf3dd6ff16` |

## What changed in the layout

- TOC: `0x00359220` to `0x00359208`.
- Code ends `0xB00` earlier; `.data` is `0xC0` shorter; BSS variables sit
  `0x80` lower.
- TOC slots are not at the same displacement in both versions. A displacement
  has to be mapped, not reused.
- The import table lost two entries (`cellGcmMapEaIoAddress`,
  `cellGcmGetTimeStampLocation`): 318 imports become 316, and the function
  descriptors that follow the table start 8 bytes lower.

## Code addresses

| v1.00 | v1.01 | Used by |
|---|---|---|
| `0x001F0EBC` | `0x001F04D8` | `main.cpp`, scene-loader join call site (releases the loading movie) |
| `0x0011E1B0` | `0x0011DFEC` | `dispatch_glue.cpp`, physics outer return address |
| `0x0011C56C` | `0x0011C3A8` | `dispatch_glue.cpp`, physics outer function |
| `0x0014BA68` | `0x0014B938` | `dispatch_glue.cpp`, physics outer function (alternate) |
| `0x001F2D3C` | `0x001F2318` | `dispatch_glue.cpp`, title callback trace |
| `0x001F10E8` | `0x001F06E4` | `tj_crt_overrides.cpp`, title gate call site |
| `0x0019AD2C` | `0x00199EF4` | `tj_crt_overrides.cpp`, depth owner trace |
| `0x00089704` | `0x00089598` | `tj_crt_overrides.cpp`, geometry trace |
| `0x001F7248` | `0x001F6824` | runtime `ppu_hle.cpp`, pad wrapper call site |
| `0x001F7620` | `0x001F6BFC` | runtime `ppu_hle.cpp`, pad wrapper call site |
| `0x001F7640` | `0x001F6C1C` | runtime `ppu_hle.cpp`, pad wrapper call site |
| `0x00213A2C` | `0x00212EC8` | runtime `sys_timer.c`, loading-wait trace |

## TOC displacements

| v1.00 | v1.01 | Points at (v1.01) | Used by |
|---|---|---|---|
| `0x1328` | `0x1310` | `0x00B5D240` | `main.cpp` fade singleton; `tj_crt_overrides.cpp` |
| `0x135C` | `0x1344` | `0x00BC9B50` | `tj_crt_overrides.cpp`, menu singleton |
| `0x08CC` | `0x08A0` | `0x00BCB754` | `tj_crt_overrides.cpp`, confirm map |
| `0x1308` | `0x12F0` | `0x00BCB774` | `tj_crt_overrides.cpp`, scene gate |
| `0x1324` | `0x130C` | `0x00BCC116` | `tj_crt_overrides.cpp`, scene gate |
| `0x1378` | `0x1360` | `0x00BCB210` | `tj_crt_overrides.cpp`, scene gate |
| `0x1550` | `0x1544` | `0x00C040D0` | `dispatch_glue.cpp`, title callback trace |
| `0x1860` | `0x1850` | `0x00C049D0` | runtime `sys_timer.c`, loading-wait trace |

## Data addresses

| v1.00 | v1.01 | What it is | Used by |
|---|---|---|---|
| `0x00C0410C` | `0x00C0408C` | flip governor mode | runtime `cellGcmSys.c` (60 FPS) |
| `0x00C0411C` | `0x00C0409C` | flip governor "ahead" count | runtime `cellGcmSys.c` (60 FPS) |
| `0x003B439C` | `0x003B42DC` | `CheckFlipMode30` toggle | runtime `cellGcmSys.c` |
| `0x003B43A0` | `0x003B42E0` | `Flip30ModeLimitNum` | runtime `cellGcmSys.c` |
| `0x0035A8B0` | `0x0035A88C` | boot-state holder (a TOC slot) | runtime `ppu_hle.cpp` trace |
| `0x005F7600` | `0x005F7580` | job chain | `tj_present.cpp` stall snapshot |
| `0x002C7000` | `0x002C6500` | embedded SPU task ELF | runtime `cellSpurs.c` |
| `0x002C9A00` | `0x002C8F00` | embedded SPU task ELF | runtime `cellSpurs.c` |

The two task ELF addresses are file offsets plus `0x10000`; both offsets hold
an ELF header in the v1.01 file.

## Import table tail

`src/import_resolver.h` has two loops that run past the end of the import
table and overwrite the code address of the function descriptors behind it.
On v1.00 that reaches seven descriptors, `0x3428E0` to `0x342910`. With the
bounds unchanged on v1.01 it reaches an eighth, the descriptor of
`func_000102E4` at `0x342910`, which data at `0x351230` points to. The bounds
are now `0x342908`, so v1.01 touches the same seven functions v1.00 does.

## Not mapped

- The test-only save probe in `tj_crt_overrides.cpp` (`TJ_TITLE_SAVE_PROBE`)
  still checks v1.00 addresses and refuses to run. Its starter function
  `0x001AC41C` has no unique match in v1.01.
- Addresses that appear only in comments.
