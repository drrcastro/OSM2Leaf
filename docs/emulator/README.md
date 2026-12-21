# Emulator

The QEMU `-M ze0` machine that lived here (`tools/qemu-ze0/`, `tools/ze0_*.py`,
`tools/ze0_peers/`, the guides in this directory) was removed on 2026-12-08
(H151). It is in the Git history up to the commit before that removal.
Experiment records that name those files describe the tree of their day.

Emulation continues in
[neutrinus/leaf-hu-emulator](https://github.com/neutrinus/leaf-hu-emulator),
a QEMU fork with the machine `clarion-qy7`. Its guide is
`docs/clarion/clarion-qy7.md` in that repository.

## Why

On the same card image the fork shows a clean screen, opens the menus through
the MENU key (vehicle CAN) and runs the destination search, none of which
`-M ze0` did
([EXP H150, addendum 2026-12-08](../experiments/EXP-2026-11-25-H150-osm2clarion-pilot.md),
[EXP H151](../experiments/EXP-2026-12-08-H151-remove-ze0-qemu.md)).

## Running a card there

```sh
mkdir build && cd build
../configure --target-list=sh4-softmmu --disable-werror --enable-plugins --disable-docs
ninja qemu-system-sh4 qemu-clarion contrib-plugins qemu-img
cd ..
build/qemu-clarion --read-only --headless --no-network NOR CARD \
    -qmp unix:/tmp/hu.sock,server=on,wait=off
python3 scripts/clarion/qmp.py /tmp/hu.sock shot screen.png
python3 scripts/clarion/qmp.py /tmp/hu.sock tap 268 390
```

- `NOR` is a unit flash image. The anonymous image of this repository
  (`python3 tools/unitflash_anon.py build`, files in `firmware/unit-flash/`)
  works once the fork has its built-in loader for images without boot
  loaders (fork branch `builtin-loader`). A complete dump of a unit works on
  the fork as it is; it is private and never committed here.
- A dump taken with the update tool can carry the update flag: the first
  screen then asks whether to cancel the update. Answer Yes (`tap 268 390`);
  the launcher restarts into the normal boot.
- An EU card on a US unit image needs the same card patches as on the car:
  `card_mapcode.py`, `ze0_consent.py`, `audio_transplant.py`,
  `rbds_eu_skin.py` (FM radio), and SRAM area 0
  of the flash image erased (`0x400000`-`0x45FFFF`).
- MENU is host key `n`, MAP is `m` (QMP `send-key`). Screen coordinates are
  not flipped.

## What was not carried over

Host-side tools written against `-M ze0` (GDB helpers, guest process list,
SD read trace, PC sampler, coverage plugin, SSI audio capture) have no
counterpart in the fork yet. They are in the Git history if one is needed
again.
