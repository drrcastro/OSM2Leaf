# EXP-2026-12-18-H152: a recoloured player skin drawn by the unit software in the emulator

- **Status:** done
- **Date:** 2026-12-18
- **Sample:** `substance.skn` of the EU 2011 card
  (`LEAF_2011-2012_QSD-309-101_navi158_eu.img`, card SHA-256 `105e2032…76307`),
  8,724,512 B, SHA-256
  `69e101c68796d6e35f1cc507dc0d1c8f22ff77d5b7bb6d67ee3d838578d58621`. The
  recoloured file has SHA-256
  `30e143859a01be1f2b12d26c2fd5494df3dfd18d972c915652f33fe9678b4661` with the
  interpreter below (the bytes depend on the zlib build; the pixels do not).
- **Tools:** `python3 3.13.18`; `python3 tools/zlibinfo.py` prints `zlib 1.3,
  runtime 1.3 (stock, not the pinned reference 1.3.1)`, no byte-identical
  recompression is claimed; `tools/skin_recolour.py` (new),
  `tools/skn_info.py`; fork `neutrinus/leaf-hu-emulator` (`qemu-clarion`,
  machine `clarion-qy7`) with the owner's unit flash.
- **Claims:** none new (the format facts are in `docs/format/skins.md`)
- **Supersedes:** none
- **Superseded by:** none

## Question

Does the unit software draw a `substance.skn` whose images were all changed
and whose section 3 was packed again, and how does the object tree name an
image?

## Hypothesis

The object tree names each image by the file offset of its length word, so a
skin whose images changed size loads when those words are rewritten.
**Falsifier:** the emulator shows the factory colours, stops at the skin load
(`Only SKN file format is supported`), or draws broken images.

## Inputs

| Item | Value |
| --- | --- |
| Image / file | whole-Poland card built on the EU 2011 image (EXP H150), patched with `card_mapcode.py`, `ze0_consent.py`, `audio_transplant.py` |
| SHA-256 | skin file as above |
| Offset(s) / VA(s) | TFAT16 volume at card offset `0x1C8400400`; object tree `0x30..0x3f3058`; section 3 at `0x3f4000`; section 4 at `0x851ffc` |
| Repo tool | `tools/skin_recolour.py` |

## Method

1. **Sample and hash.** As above.
2. **Commands.**

   ```bash
   python3 tools/skin_recolour.py --selftest
   python3 tools/skin_recolour.py CARD.img --save-skn factory.skn --perm rbg --write
   python3 tools/skn_info.py tfat CARD.img
   ```

   then the card is booted in `qemu-clarion` and the MENU, Destination and
   Charging Station screens are captured over QMP.
3. **Controls.** *Positive*: the same card before the change shows the blue
   factory skin on the same screens (EXP H150, 2026-12-17). *Negative*: the
   self-test refuses an asset that no record names and a skin whose images do
   not fit section 3; a first card with only 1,698 of 3,004 PNG changed showed
   exactly those parts changed (BACK button, accents) and the rest blue.
4. **Scope.** One skin file (EU 2011), one transform (channel order `rbg`),
   three screens plus the map. Not covered: text colours (not images), a file
   that grows past its 267 clusters, slots `002`..`004`, the car.
5. **Falsifier.** As in the hypothesis.

## Observations

- Image records. Of 36,849 records in the object tree, 3,120 are 28 bytes
  long with a zero word at `+20`; the word at `+24` is the file offset of one
  asset's length word, and every one of the 3,120 assets of section 3 is named
  by exactly one such record (3,104 of record type 0, 16 of type 128). Other
  words in the tree that equal an asset offset (457) sit unaligned inside
  large records and are coincidences. Fields: `+8` u16, u8 format, u8 0;
  `+12` u16 width, u16 height (equal to the PNG's own size on the 3,004 PNG).
- Formats. `0x20` PNG (3,004); `0x37` a zlib stream of width x height
  little-endian RGB565 pixels (109; the first is the 800 x 480 background);
  `0x07`/`0x17` raw (7, left alone).
- Sizes. The factory PNG streams are zlib level 9: packing the same filtered
  bytes again gives 3,992,479 B against 3,992,670 B. A channel permutation of
  the filtered bytes gives 3,989,688 B. With the 13 `iCCP`, 13 `pHYs`, 13
  `cHRM` and 3 `tEXt` chunks dropped, the recoloured section 3 uses 4,437,856
  of 4,579,316 B, so the file keeps its length and its cluster chain.
- Emulator. `AUI SKN: Load Time = 302 ms, Skins = 36905` as with the factory
  file. MENU, Destination, the charging station list and the map buttons are
  green where they were blue, the selected row is pink where it was orange,
  icons have their channels swapped; no broken image. Text colours (title,
  `UNITED KINGDOM`, the greyed `History`) did not change.

## Interpretation

The hypothesis holds at L4: the skin runtime takes a repacked skin, and an
image is named by offset, so images may change size as long as section 3 does
not grow. Text colours live in the object tree and are a separate decode. A
skin larger than the file needs the TFAT chain extended (both FAT copies and
the directory entry) and the section-4 tag and trailer moved; not tried.
Skin slots `002`..`004` and who calls `CApi_SetSkinID` remain open.

## Addendum 2026-12-18 (2): new images, not only new colours

Question: does the unit software draw images that were drawn from scratch
(other pixels, other packed sizes) when they replace factory images of the
same width and height?

Method.

1. `tools/skin_recolour.py` gained `--list` (number, size, format, offset of
   every image in file order), `--replace DIR` (`DIR/NNNN.png` replaces image
   `NNNN`; an RGB565 image is converted from the PNG with a small PNG reader)
   and `--out-skn`. `--perm rgb` leaves the other images alone.
2. Which images a screen uses was found by matching every image of the skin
   against a screenshot of that screen (opaque pixels only), then by runs of
   same-height images in file order.
3. 355 images were drawn (`skins/green-grid/`): background, button slices,
   icons, scroll buttons, BACK, title line.
4. Card: Poland card with the three unit patches, as in the first part.
   `python3 tools/skin_recolour.py CARD --from-skn factory.skn --perm rbg --replace skins/green-grid --write`
   and a boot in leaf-hu-emulator with the owner's unit flash.

Controls: `skin_recolour.py --selftest` (28 checks; a replacement of another
size and a number past the last image are refused; the PNG reader is checked
on rows with filter 0 and Up). Falsifier: a broken or missing image on any
screen, or a load line other than `Skins = 36905`.

Observations.

- Image numbers (file order, EU 2011 skin). Background: 381 (800 x 480
  RGB565). Asset 3118 has an 800 x 480 record too, but its stream is 259,200
  B, not 768,000: it is not a full-screen picture. Title line: 791 (800 x
  14, drawn at y = 58). Header strips: 725, 726, 790. BACK: 792..798 (117 x
  51, seven states; the body is 112 x 46).
- A button is three images in file order, left, middle, right; the middle is
  stretched. MENU large: 2629..2643 (12, 12, 20 wide, 185 high, five states);
  MENU wide: 2644..2658 (99 high). List rows: 112..129 and 133..141 (94, 30,
  79 x 58). Other families replaced: 21, 27, 30, 33 (x 116), 45, 51..56 (x
  174), 57..68, 72..77 (x 58), 400..429 (x 53), 444..473 (x 47), 661..675 (x
  160), 731..745 (x 53), 746..760 (x 47), 841..852, 2740..2751 (x 69),
  2560..2562, 2566..2595 (x 53), 2602..2625 (x 47), 3066..3080 (x 165). The
  opaque part of the assembled factory button is its body; the rest of the
  image is the shadow.
- States, read from the factory colours: an orange body is the selected row,
  a light body is the pressed state, a dark body with a dim edge is the
  disabled one.
- MENU icons: 2660 Destination, 2661 Information, 2662 Route, 2663 Settings
  (144 x 104), 2659 CARWINGS, 2664 Phone (96 x 60). Round scroll buttons:
  79..105 and 160..184 (55 x 56 single, 55 x 57 double). Charging icons in
  lists: 1655..1662.
- Result. 2,650 PNG and 108 RGB565 recoloured, 355 replaced, 7 kept; section
  3 uses 4,283,628 of 4,579,316 B (the new background packs far smaller than
  the factory one). `AUI SKN: Load Time = 301 ms, Skins = 36905`. MENU,
  Destination, the charging station list and the motorway list draw the new
  images with no broken image; the middle slices stretch as the factory ones
  did; text colours are unchanged.
- Not from the skin: the charging-station symbols on the map itself.

Interpretation. Any image may be redrawn at its own size (L4, emulator). The
skin has no single "button" picture: a new look means redrawing each
three-slice family. Not tested in a car.

### Addendum 2, later the same day: keep orange, more families

- `--perm green` (new): green = max(green, blue), blue = min(green, blue) on
  every pixel, so blue turns green and orange (the selected row, the country
  name) stays orange; every PNG row keeps its filter type, so section 3
  stays within its room. An RGB565 asset whose stream is not width x height
  pixels (image 3118: 259,200 B for an 800 x 480 record) is left alone in this
  mode.
- 382 images replaced (`skins/green-grid/`): the families above plus
  1172..1198 (126 x 79, grid buttons of Settings, Information, Route, Phone,
  CARWINGS), the BACK states, the scroll buttons 79..105 and 160..184, the
  charging icons 1655..1662; the background carries `READY.` and a small
  caption in the bottom right corner.
- `python3 tools/skin_recolour.py CARD --from-skn factory.skn --perm green --replace skins/green-grid --write`:
  2,623 PNG and 107 RGB565 recoloured, 8 kept, 382 replaced; section 3 uses
  4,372,840 of 4,579,316 B. The pixels equal those of the skin booted in the
  emulator (every image compared after decoding).
- Emulator: 15 screens looked at (MENU, Destination, country list with map,
  New Address, POI list, charging stations, motorway list, Information and
  Traffic Information, Route, Phone with its message box, CARWINGS, Settings,
  Navigation settings, Volume and Beeps, map menu). No broken image; the
  orange country name and selected row stay orange; text colours unchanged.
- Left factory-shaped (recoloured only): the volume `-`/`+` frames, the
  phone message box frame, the TMC and zoom buttons on the map.

### Addendum 3 (2026-12-18): pop-up boxes, boot animation in the folder

- The pop-up message box ("Please pair a mobile phone…") is one whole PNG
  per size, images 602–610 except 606 (624 x 314, 624 x 272, 624 x 180,
  624 x 108, 649 x 81), not a nine-slice. Redrawn with the cut corners and
  green edge of the buttons; seen in the emulator on the Phone screen.
- The volume -/+ buttons already took the cut-corner three-slice
  (3066–3080) and needed no change.
- Correction: ZOOM IN / ZOOM OUT and the compass/scale panel ARE skin
  images: 3098–3103 (64 x 48: dark normal/pressed, grey disabled pair,
  light normal/pressed) and 3104–3105 (64 x 89 panel). They are neutral
  grey, so `--perm green` leaves them as they are and the masked template
  match missed them (the unit stretches them). Found by colour (222,222,222).
  Redrawn with cut corners; the light pair keeps a light fill because the
  ZOOM text is black. Seen on the map in the emulator.
- Map Menu and the TMC bar are in none of the 3,120 skin images and in none
  of the 614 PNG in ROM A (lane arrows, car arrow, 3D landmarks): they stay.
- skins/green-grid now holds 398 images and the boot animation
  (boot/OIXXEVNI.001 + 35 frames, EXP H153).

### Addendum 4 (2026-12-18): Zero Emission menu and Energy Information

- Marek sent car photos of the Status (Bluetooth audio), Energy Information
  and volume bar screens and asked how they look in the green skin.
- Emulator (ZE key, then Energy Information): the ZE MENU icons are images
  0677–0686 (148 x 65; 0681 disabled grey, 0682 with a status dot, 0686
  eco gauge) and stayed factory 3D red/orange. The three power gauges
  0718 (Climate Control, 140 x 82), 0720 (Motor with regeneration,
  168 x 184) and 0722 (Other, 113 x 66) are opaque and carry the factory
  tile mosaic, which showed as dark rectangles on the grid.
- Redrawn: ZE icons from Bootstrap Icons with a small badge (clock, pin,
  arrows, gear); gauges as transparent PNG drawn from measured geometry
  (ellipses, vertical scale about 1.15; tick dots at 0/45/90/135/180 deg,
  regeneration ticks at 22.5/45/67.5 deg below the axis), green to yellow
  band, regeneration in cyan. The program draws the numbers and kW rings
  (0719/0721/0723) over them; in the emulator the labels sit on the ticks.
- Status panel (Climate Control OFF, range bar) already uses the green
  pop-up frame. The Bluetooth audio status and the VOL bar need the audio
  microcontroller, which the emulator lacks; no image of the VOL bar (note
  icon, orange level squares) was found among the 3,120 skin images.
- Known: on screens with a bottom button row the buttons cover the
  READY prompt of the background; selected tabs keep the orange text
  colour (text colours are not changed by decision).
- skins/green-grid now holds 411 images.

### Addendum 5 (2026-12-18): readable selected rows

- The selected text colour is fixed (dark orange with a shadow) and was
  hard to read on the dark green selected fill (country list).
- The selected state (third file of each three-state family 57, 60, 112,
  118, 400, 403, 415, 418, 444, 447, 459, 462, 2566, 2569, 1172, 1178;
  48 images) now has a pale yellow fill `#fff3a0` with the `#e6c200` frame.
- Emulator run ct4: `WIELKA BRYTANIA` selected in the country list reads
  clearly. File count unchanged (411).

### Addendum 6 (2026-12-21): noise in the title bar and the bottom bar (car)

- Car test of `leaf-green-poland.img` (owner, US 2011 unit): the green skin
  and the boot animation work, but the title bar shows random coloured dots
  with faint copies of earlier text (clock, BACK) through them, and on some
  screens (CARWINGS > Security Settings) the bottom bar shows a strip of
  garbage.
- Cause: the three header and footer strips 0725 (800 x 75), 0726
  (800 x 52) and 0790 (800 x 58) were the only replacement PNGs saved as
  RGB (colour type 2). Every factory PNG is RGBA (3,001) or paletted (3);
  the three factory strips are RGBA with alpha 255 everywhere. The firmware
  draws an RGB PNG as if it had an alpha channel that it never fills, so
  the strip blends with whatever the buffer held: zero in the emulator
  (rows 0–54 of the emulator MENU screenshots grid4/grid7 are pure black
  `(0,0,0)`, while the strip is `(0,4..8,0)`; with the recoloured factory
  strip the same rows show its gradient), random memory and earlier screens
  on the unit.
- Fix: the three files are RGBA now (alpha 255), and `skin_recolour.py
  --replace` turns any RGB replacement PNG into an opaque RGBA one
  (`png_rgba`, self-test "an RGB replacement PNG goes in as opaque RGBA").
  A skin built from skins/green-grid now has 0 PNG without alpha.
