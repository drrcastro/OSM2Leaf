# EXP-2026-12-18-H154: map POI icons, car arrow and lane arrows recoloured green

Status: done (emulator, L4). Car test: not done.

## Question

Marek (2026-12-18): "wymień proszę ikonki i strzałki" for the green grid
theme (EXP H152). Where do the map POI icons, the car position arrow and the
lane arrows live, and can they be changed without moving anything?

## Method

1. Card: the Poland test card with the H152 skin (`out/skin-test.img`,
   ephemeral, not committed).
2. Skin and `BICON001` first: OpenCV masked template match of the map
   screenshot against all 3,120 skin images and the 103 `BICON001` PNG
   (scratch `match3.py`): no POI icon matches.
3. ROM A PNG: `\x89PNG` scan of image A (0x200000, length from the NKOK
   header): 612 PNG, all 8-bit RGBA, 4-byte aligned. Sizes 95x95 (128),
   95x56 (48), height 124 (lane arrows, 9 widths), junction views, 3D
   landmarks. No POI icon.
4. Emulator RAM: QMP `pmemsave` of the 256 MiB RAM (0x08000000) with the map
   on screen; screenshot rows of three icons (plug, i, P) encoded as RGB555
   LE found in the 2DG display lists (`BITBLTA` inline source, colour key
   0x7c00). The same rows as **big-endian** RGB555 found once on the card, at
   0xf45b48 = `Navi.exe` sec0 + 0x2b6948 (`cerom.py memmap`).
5. Record walk in `Navi.exe` sec0: `00000000 00000065 u16 a u16 b` + a*b BE
   RGB555 + 4 bytes; consecutive records chain exactly (445 of 462 gaps are
   16 bytes). 456 chained records: 30x30 TMC signs and menu icons, 22x24 map
   POI glyphs (stride 24, i.e. the two u16 are height, width), 32x32 / 42x42
   pins, flags and the EV plug, 24x24, 11x11 and a few odd sizes.
6. Tools (stdlib, `--selftest`):
   - `tools/rom_png.py list|extract|green`: PNG in image A, recolour in place,
     a PNG only replaced by one that fits its room (PNG length + zero padding
     before the next PNG), rest zeroed; both copies (0x200000, 0x2000000) and
     both SUM4 words written. `car`: red <-> green swap (shading kept; refuses
     a second run, the swap is its own inverse). `lanes`: white -> #3cff78.
     If the re-packed PNG is too long, colour steps of 2, 4, 8, 16 are tried
     (alpha exact).
   - `tools/navi_icons.py list|green`: the 22x24 set: grey glyph -> theme
     green x1.5, key 0x7c00 kept; every other record: green = max(g, b),
     blue = min(g, b). In place, both copies, SUM4.
7. `skin_recolour.py`: RGB565 assets use the colour key 0x03ff
   (0,124,248) for transparency; `--perm green` turned it green, which drew
   solid green blocks (the bottom-left square on the map, images 1350/1351,
   1360/1361, 1889-1908). Fixed: `KEY565` is left alone.

## Controls

- Positive: after `--write`, both SUM4 words match (the tools re-check), the
  emulator boots the card and draws the map with the new icons (Wrocław,
  t15 run grid14/grid15).
- Negative: a second `rom_png.py green --set car` leaves the arrows green
  (guard); `navi_icons.py green` twice changes nothing (selftest).
- The masked template match missed the icons because they are not images of
  the skin, not because of scaling: the same search finds the skin ZOOM
  buttons once the right images are in the set.

## Observations

- `rom_png.py green`: 309 PNG recoloured, 0 kept (176 car arrows,
  133 lane arrows), with colour step 2 or more where needed.
- `navi_icons.py green`: 456 records.
- Map in the emulator: POI glyphs are green on dark green; the key 0x7c00 is
  still drawn as a red frame around them in the emulator (it was red before
  the change too: the emulator draws these inline blits without the key).
- The car arrow is not drawn by the emulator on the map screens used here,
  so the green car arrow and lane arrows are checked only as pictures
  (preview in project files, not in the repo), not on screen.
- The green block at the bottom left of the map is gone after the `KEY565`
  fix.

## Interpretation

Map POI icons are raw BE RGB555 records in `Navi.exe`, not files on the map
partition; the car and lane arrows are PNG in image A. Both can be changed in
place with fixed sizes and a SUM4 fix, the same way `ze0_consent.py` patches
image A (which is known to boot on the car, L5). Whether the unit treats
0x7c00 as transparent (as the colour key suggests) or draws the red frame like
the emulator is open: a car check answers it.

## Commands

```bash
python3 tools/rom_png.py CARD.img list
python3 tools/rom_png.py CARD.img green --write          # car + lanes
python3 tools/navi_icons.py CARD.img list
python3 tools/navi_icons.py CARD.img green --write
python3 tools/rom_png.py --selftest && python3 tools/navi_icons.py --selftest
```

No vendor pixels are committed: the tools change the card's own pictures.

## Addendum (2026-12-18): own POI icons

Marek: the recoloured factory glyphs are not readable enough; use Bootstrap
Icons. `navi_icons.py replace DIR` writes `NNN.png` (RGBA, alpha < 128 ->
key 0x7c00) into record NNN, size checked, both copies, SUM4. 63 drawings in
`skins/green-grid/map-icons/` (55 POI at 24 x 22 and 8 EV charger icons at 42/32, opaque dark tile with a cut corner,
so the key question does not arise for them). Checked on the map in the
emulator (run grid16).

Second version (Marek: more colours, parking blue like the signs): white glyph
on a tile coloured by kind (table in `skins/green-grid/map-icons/README.md`).
Checked on the map in the emulator (run grid18).
