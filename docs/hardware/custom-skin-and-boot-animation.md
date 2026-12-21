# Own skin and boot animation on the card

How to give the 2011 unit (Clarion QY7, EU or US card) a new look: the
player skin (backgrounds, buttons, icons) and the opening animation shown
while it starts. Both live on the SD card; nothing in the unit is changed.
Tested in the emulator (EXP-2026-12-18-H152, EXP-2026-12-18-H153), not yet in
a car.

What can be changed and what cannot:

| Part | Where | Changeable |
| --- | --- | --- |
| Menu pictures: background, buttons, icons | `\SystemSD2\SkinChange\001\substance.skn` (TFAT volume at card offset `0x1C8400400`) | yes, `tools/skin_recolour.py` |
| Opening animation | raw slot at card offset `0x5c00000` (the FAT file `OPNG/.../OIXXEVNI.001` is a copy the unit does not read) | yes, `tools/opng.py card` |
| Text colours and fonts | object tree of the skin, not pictures | not yet |
| Key beeps | made by the audio microcontroller, no sample on the card | no |
| Guidance voice | vendor archives, codec unknown | no |
| Map POI icons (parking, food, EV plug ...) | raw RGB555 records in `Navi.exe` (CE image A) | colours, `tools/navi_icons.py` |
| Car position arrow, lane arrows | PNG in CE image A | colours, `tools/rom_png.py` |

Work on a **copy** of your card image (`dd` it off the card, see
[`eu-card-on-us-unit.md`](eu-card-on-us-unit.md)), keep the factory parts as
shown below, try the result in the emulator
([`../emulator/README.md`](../emulator/README.md)), then write the image back
to the card and lock it with the unit's PIN (step 8 of that page).

## 1. Skin

### Ready-made: green grid

`skins/green-grid/` holds 382 drawn pictures (see its README).

```bash
python3 tools/skin_recolour.py CARD.img --save-skn factory.skn     # keep the factory skin first
python3 tools/skin_recolour.py CARD.img --from-skn factory.skn --perm green \
    --replace skins/green-grid --write
```

`--perm green` turns every remaining blue picture green and keeps orange;
`--perm rgb` keeps the factory colours; `--perm rbg` (or any order of r, g,
b) swaps channels.

### Your own pictures

1. List the pictures and their sizes:
   `python3 tools/skin_recolour.py CARD.img --list > images.txt`
   (number, width x height, format, size). Format `0x20` is PNG, `0x37` is an
   RGB565 picture (the 800 x 480 background is number 381 on the EU 2011
   card).
2. Find what a screen uses: `docs/format/skins.md` lists the MENU, list,
   BACK and background numbers; a button is three pictures in a row (left,
   middle that is stretched, right), one triple per state (normal, pressed,
   selected, disabled).
3. Draw `NNNN.png` files of exactly the listed width and height (8-bit RGB or
   RGBA, not interlaced) into a folder; transparency is kept. A format `0x20`
   picture must go onto the card as RGBA: the firmware reads an RGB PNG as if
   it had an alpha channel and never fills it, so the head unit shows random
   coloured dots and pieces of earlier screens through it (the emulator shows
   it black). The tool turns an RGB PNG into an opaque RGBA one by itself
   (`made RGBA: N ...`).
4. Put them in: `python3 tools/skin_recolour.py CARD.img --from-skn
   factory.skn --perm rgb --replace MYFOLDER --write`. A picture of the wrong
   size, or a number that does not exist, stops the tool before anything is
   written.

Limit: the new pictures must fit the room the factory file has (the tool
prints `section 3 uses X of Y bytes`; Y is 4,579,316 B on the EU 2011 card).

### Back to factory

```bash
python3 tools/skin_recolour.py CARD.img --from-skn factory.skn --perm rgb --write
```

## 2. Boot animation

The animation is 35 pictures of 800 x 480 shown for 400 ms, 33 x 70 ms and
2,290 ms (5 s in all).

Ready-made: the green grid skin comes with a boot log animation,
`skins/green-grid/boot/OIXXEVNI.001` (frames in `skins/green-grid/boot/frames/`):

```bash
python3 tools/opng.py card CARD.img --save factory-anim.001      # keep the factory animation
python3 tools/opng.py card CARD.img --write skins/green-grid/boot/OIXXEVNI.001
```

Own pictures:

```bash
python3 tools/opng.py card CARD.img --save factory-anim.001      # keep the factory animation
python3 tools/opng.py frames factory-anim.001 -o frames/          # f00.png .. f34.png, to look at or edit
# draw your own f00.png .. f34.png (800 x 480) into myframes/
python3 tools/opng.py build --like factory-anim.001 --frames myframes/ -o mine.001
python3 tools/opng.py card CARD.img --write mine.001
```

`build --durations 400,70,...` sets other times (one per picture); only the
factory count and times were tested.

Size: the unit loads at most 4,197,888 B. The pictures are run-length coded,
so flat colours are cheap and smooth gradients or anti-aliased text are not:
the factory logo animation is 1.6 MB, a 35-frame boot log in six flat colours
is 2.3 MB, the same with anti-aliased text 2.9 MB. A single pixel loses its
lowest green bit (the format uses it as a flag); runs keep it.

Back to factory: `python3 tools/opng.py card CARD.img --write factory-anim.001`.

## 3. Map icons and arrows (green theme)

The POI icons on the map and the car / lane arrows are not in the skin: they
sit in the firmware image A on the card (stored twice, each copy with a
checksum). The two tools change their colours in place, write both copies
and fix both checksums; nothing moves (EXP-2026-12-18-H154).

```bash
python3 tools/rom_png.py CARD.img green --write      # car arrow (2D and 3D view) red -> green, lane arrows white -> green
python3 tools/navi_icons.py CARD.img green --write   # map POI glyphs grey -> green, blue icons -> green
python3 tools/navi_icons.py CARD.img replace skins/green-grid/map-icons --write   # then: own Bootstrap POI icons
```

Both are safe to run twice. Keep a copy of the card image from before: the
only way back is that copy (or `dd` of the two image-A regions,
`0x200000` and `0x2000000`, from it).

## 4. Check before the car

- Emulator: the skin loads with `AUI SKN: Load Time = … Skins = 36905` in the
  debug log; the animation shows before `Please wait...`.
- The image still passes the usual card checks; the skin and the animation do
  not touch the map files.
