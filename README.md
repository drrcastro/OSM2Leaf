# OSM2Leaf

Tools and guides for the navigation unit of the **Nissan Leaf ZE0
(2011–2012)**, a Clarion QY7 running Windows CE. Everything works on a copy
of the unit's SD card image; the unit itself is touched only where a guide
says so.

Three things you can do with this repository today:

| | What you get | Tested |
| --- | --- | --- |
| [1. EU maps on a US Leaf](#1-eu-maps-on-a-us-leaf) | A US 2011–2012 unit boots an EU map card: European map, routes, GPS position | **in a car** (US unit in Wrocław, 2026-11-24) |
| [2. Your own theme](#2-your-own-theme) | New menu skin, boot animation, map icons, car mark (a ready green "terminal" theme is included) | emulator |
| [3. Polish instead of Italian](#3-polish-instead-of-italian) | Polish menus, country names and guidance voice in the Italian language slot | emulator |

![The green grid theme: main MENU of the unit in leaf-hu-emulator](docs/img/readme/green-grid-menu.png)

*The ready-made green grid theme (`skins/green-grid/`), the unit's main MENU
as drawn by the emulator.*

"Emulator" means a full boot of the patched card in
[leaf-hu-emulator](https://github.com/neutrinus/leaf-hu-emulator) with a real
unit's flash: the screens and the voice were checked there, not yet in a car.

## Before you start

**What you need for all three:**

- A copy of your map card as an image file (`dd if=/dev/sdX of=card.img
  bs=4M`). Keep the original card and the original image untouched; every
  command below works on a copy.
- Python 3 and a clone of this repository. Most tools are standard library
  only; the theme tools need Pillow, the Polish voice needs `piper-tts`.
- A way to copy single files out of the card image: mtools, with the map
  partition at byte offset `104858624` (`0x06400400`):
  `mcopy -i card.img@@104858624 ::/SPEECH/BE/GID/SBE00000.GID .`
  (or `mount -o loop,ro,offset=104858624 card.img /mnt/card`).
  Files go back with `tools/imgpatch.py`, which never rebuilds the FAT.
- **The unit's SD PIN** and a way to lock the card with it before it goes
  into the car: LeafSDTools or the
  [Raspberry Pi Pico locker](docs/hardware/sd-blocker-pico.md). The unit does
  not read an unlocked card. Your PIN is personal: never post it or commit it.

**Safety:**

- Back up the unit before any step that writes its flash: in
  [LeafSDTools](https://github.com/developerfromjokela/leafsdtools) run
  `Read NAND` and `SRAM` → `DUMP TO SD`, copy `nand_….bin`, `sram_….bin`,
  `vflash_….bin` to your PC and keep them. They hold the PIN, the serial
  number and personal data: do not share them.
- Only feature 1 writes the unit (one `SRAM` reset, plus an optional
  firmware patch). Features 2 and 3 change only the card.
- To undo a card change, write your original image back. Keep it.
- A malformed card can stop the navigation from starting until a good card
  goes back in. Nothing here is warranted to work in your car.

**Order when you combine them:** do feature 1 first (its steps were tested in
that order), then 2 and 3 on the same image, and the radio step of feature 1
(`rbds_eu_skin.py`) last, after every skin write. When 2 and 3 both change the
skin, write it once (see [Theme and Polish together](#theme-and-polish-together)).

## 1. EU maps on a US Leaf

**What it does.** A US unit refuses an EU 2011 card twice: the card's
application build name and its map code differ from the unit's. The tools
give the EU card your unit's values, skip the consent screen, transplant
the US audio program so the equalizer works, and put the US radio control
under the EU radio screen so FM plays. After a one-time `SRAM` reset
the EU map runs; after a few kilometres of driving the car shows its real
position in Europe.

**Status.** Works in a car (Marek's US QY7200ND, EU 2011 card, Wrocław,
2026-11-24): map, routes, position after a short drive, clock, equalizer,
key beeps, Bluetooth. FM radio works since 2026-12-21 (car test 3,
[M1.67](docs/experiments/EXP-2026-12-21-M1.67-rbds-under-eu-skin.md)):
radio screen "FM", frequency, presets, station name (RDS PS). **Limits:**
only odd tenths tune (the US tuner raster, fixed in the unit), the TUNE·SEEK
buttons and the RDS menu entries (PTY, AF, REG, TA) do nothing, PTY stays
empty, AM is untested. The service menu does not open. One unit has been tested; the guide reads
the values from your own unit, so another NK1 build should work the same way.

**You need:** the EU 2011 card image (or a card built from it, such as the
Poland OSM card from the
[osm2clarion fork](https://github.com/neutrinus/osm2clarion)), the first
100 MiB of the US 2011 card for the audio and radio steps
(`python3 tools/fetch_image.py --list`), LeafSDTools, your NAND dump.

**Steps** (full guide with every check:
[docs/hardware/eu-card-on-us-unit.md](docs/hardware/eu-card-on-us-unit.md)):

```bash
cp eu_card.img card.img                                   # work on a copy

# read your unit's values (from your own NAND dump) and the card's
python3 tools/card_mapcode.py unit --nk1 nand_XXXXXXXX_XXXXXXXX.bin
python3 tools/card_mapcode.py show --image card.img

# a) skip the "Touch OK to accept" screen (optional)
python3 tools/ze0_consent.py patch card.img --in-place
python3 tools/ze0_consent.py verify card.img              # PASS

# b) US Audio.exe into the EU card (equalizer, beeps); after a)
python3 tools/audio_transplant.py plan  card.img us_card_head.img
python3 tools/audio_transplant.py apply card.img us_card_head.img --in-place

# c) FM radio: US radio control under the EU skin; after b) and after any
#    skin tool (features 2 and 3), never with audio_rds_launch/rdscc_as_rbds
python3 tools/rbds_eu_skin.py plan  card.img us_card_head.img
python3 tools/rbds_eu_skin.py apply card.img us_card_head.img
python3 tools/rbds_eu_skin.py show  card.img              # patched

# d) your unit's map code and build name on the card
python3 tools/card_mapcode.py set --image card.img --from-nk1 nand_XXXXXXXX_XXXXXXXX.bin --dry-run
python3 tools/card_mapcode.py set --image card.img --from-nk1 nand_XXXXXXXX_XXXXXXXX.bin --in-place
```

Then on the unit:

1. *(optional, fixes the clock)* GPS week-rollover fix with
   [LeafSDTools Companion](https://github.com/developerfromjokela/leafsdtools_companion),
   written with LeafSDTools `Write NAND` → `ALL OS`. Never use
   `ALL+EEPROM`.
2. **Erase area 0 of `SRAM`, after step 1** (`ALL OS` rewrites `SRAM` too):
   set the first `0x60000` bytes of `sram_….bin` on the LeafSDTools card to
   `FF` and run `SRAM` → `RESTORE SRAM`
   ([exact commands](docs/hardware/eu-card-on-us-unit.md#reset-area-0-of-the-units-sram)).
   Without it the EU card crashed the navigation or drew no map.
3. Write `card.img` to an SD card, lock it with your PIN, start the car, and
   drive a few km above 10 km/h with open sky. The map starts in London and
   jumps to your position once.

**Undo:** put the original US card back; `RESTORE SRAM` with your backup
restores area 0. More on what differs between US and EU units:
[docs/research/us-eu-region.md](docs/research/us-eu-region.md).

## 2. Your own theme

**What it does.** Changes how the unit looks, all on the card:

| Part | Tool | Ready-made in `skins/green-grid/` |
| --- | --- | --- |
| Menu skin: background, buttons, icons (`substance.skn`) | `tools/skin_recolour.py` | 411 pictures: green grid, cut-corner buttons |
| Boot animation (35 frames, 5 s) | `tools/opng.py` | `boot/OIXXEVNI.001`, a boot-log animation |
| Map POI icons | `tools/navi_icons.py` | `map-icons/` (Bootstrap Icons shapes) |
| Car position mark and lane arrows | `tools/rom_png.py` | `car-leaf/` (a Leaf seen from above), `car-leaf-blue/`; any paint with `car-leaf/src/gen2.py --paint` |
| Fuel/shop chain badges on the map | `tools/bicon_badges.py` | `chain-badges/` (Polish chains, own drawings, no logos) |

Not changeable yet: text colours and fonts of the menus (they are in the
skin's object tree, not in pictures), and the key beeps (made by the audio
microcontroller).

**Status.** Every part was booted and checked in the emulator (EXP
[H152](docs/experiments/EXP-2026-12-18-H152-skin-recolour.md),
[H153](docs/experiments/EXP-2026-12-18-H153-opening-animation.md),
[H154](docs/experiments/EXP-2026-12-18-H154-map-icons-arrows.md),
[H157](docs/experiments/EXP-2026-12-18-H157-safety-cameras-leaf-mark.md)).
Not yet confirmed in a car. The emulator does not draw the car mark on the
map, so the car mark was checked only as pictures and by a clean boot.

**You need:** a card image (EU or US 2011), Python 3 with Pillow.

**Steps** — the green theme in one go:

```bash
# keep the factory parts first: they are your way back
python3 tools/skin_recolour.py card.img --save-skn factory.skn
python3 tools/opng.py card card.img --save factory-anim.001
cp card.img card-before-theme.img        # map icons and car mark have no other undo

# menu skin: green grid pictures, remaining blue pictures turned green
python3 tools/skin_recolour.py card.img --from-skn factory.skn --perm green \
    --replace skins/green-grid --write

# boot animation
python3 tools/opng.py card card.img --write skins/green-grid/boot/OIXXEVNI.001

# map icons and arrows green, own POI icons, a Leaf as the car mark
python3 tools/rom_png.py card.img green --write
python3 tools/navi_icons.py card.img green --write
python3 tools/navi_icons.py card.img replace skins/green-grid/map-icons --write
python3 tools/rom_png.py card.img replace skins/green-grid/car-leaf --write
```

**Your own pictures:** `skin_recolour.py card.img --list` prints every
picture's number, size and format; draw `NNNN.png` files of exactly that size
into a folder and pass it to `--replace`. A wrong size stops the tool before
anything is written. New pictures must fit the room of the factory file (the
tool prints how much is used). Boot frames: `opng.py frames` to get the 35
factory frames, `opng.py build --like … --frames DIR` to pack yours (at most
4,197,888 bytes; flat colours pack best). Full guide:
[docs/hardware/custom-skin-and-boot-animation.md](docs/hardware/custom-skin-and-boot-animation.md),
format: [docs/format/skins.md](docs/format/skins.md).

**Undo:** `skin_recolour.py card.img --from-skn factory.skn --perm rgb
--write` and `opng.py card card.img --write factory-anim.001`; for the map
icons and car mark, go back to `card-before-theme.img`.

## 3. Polish instead of Italian

**What it does.** The EU 2011 card has seven menu languages (PT ES IT NL DE
FR EN). This replaces the Italian one with Polish, so choosing the sixth row
of the language list (it now reads "Polski") gives:

- Polish menus, service screens and the Back button (1,647 texts, all Polish
  letters drawn), `skins/polish-ui/pl-in-it-slot.tsv`;
- Polish country names in the destination search,
  `skins/polish-ui/countries-pl.tsv` (Latin-1 only, so `WLOCHY`, not
  `WŁOCHY`);
- guidance voice under that setting: **English** (the unit's own English
  recordings moved into the Italian slot) or **Polish** (generated with the
  Piper `pl_PL` voice from `skins/polish-ui/voice-pl.tsv`).

![Polish Settings screen in the green grid theme](docs/img/readme/polish-settings.png)

![Polish route screen and guidance on the Poland OSM card](docs/img/readme/polish-route-gdansk.png)

*Polish menus with the green theme in the emulator; the route screen uses
the Poland OSM card from the osm2clarion fork.*

Left as they were: diagnostics, texts the Italian block shares with Spanish
or Dutch, TMC traffic messages. Voice recognition still expects English
commands.

**Status.** Menus, country names and both voices checked in the emulator
with a US unit's flash (EXP
[H155](docs/experiments/EXP-2026-12-18-H155-polish-ui-english-voice.md),
[H156](docs/experiments/EXP-2026-12-18-H156-polish-guidance-voice.md),
[H160](docs/experiments/EXP-2026-12-19-H160-old-elements-poland.md)).
Not yet in a car. The language switch takes about 50 s.

**You need:** an EU 2011 card image (the texts are mapped to the EU skin's seven language blocks; the US card was not tried), Python 3;
for the Polish voice also Python 3.10+, `piper-tts` and a Piper `pl_PL` voice.

**Steps.**

Menus (writes the skin; if you also want the theme, see the next section):

```bash
python3 tools/skin_recolour.py card.img --save-skn factory.skn
python3 tools/aui_translate.py apply factory.skn skins/polish-ui/pl-in-it-slot.tsv -o pl.skn
python3 tools/skin_recolour.py card.img --from-skn pl.skn --perm rgb --write
```

Country names:

```bash
P=card.img@@104858624
mcopy -i $P ::/REFER001/ICODE001.DAT.cmp ::/REFER001/ICODE001.DAT.ind .
python3 tools/icode_names.py set ICODE001.DAT.cmp ICODE001.DAT.ind --lang 7 \
    --names skins/polish-ui/countries-pl.tsv -o ICODE_PL
python3 tools/imgpatch.py --image card.img --file REFER001/ICODE001.DAT.cmp --from ICODE_PL.cmp --allow-resize
python3 tools/imgpatch.py --image card.img --file REFER001/ICODE001.DAT.ind --from ICODE_PL.ind --allow-resize
```

English voice in the Italian slot (needed for both voice variants: the TTS
and voice-recognition archives stay English):

```bash
mcopy -i $P ::/SPEECH/BE/GID/SBE00000.GID ::/SPEECH/BE/TTS/TBE00000.TTS ::/SPEECH/BE/VR/VBE00000.AGM .
python3 tools/speech_swap.py rename SBE00000.GID --src BE --dst IT -o SIT00000.GID
python3 tools/speech_swap.py rename TBE00000.TTS --src BE --dst IT -o TIT00000.TTS
python3 tools/speech_swap.py rename VBE00000.AGM --src BE --dst IT -o VIT00000.AGM
for f in GID/SIT00000.GID TTS/TIT00000.TTS VR/VIT00000.AGM; do
  python3 tools/imgpatch.py --image card.img --file SPEECH/IT/$f --from $(basename $f) --allow-resize
done
```

Polish voice instead (replaces `SIT00000.GID` from the step above; about 30 s
of synthesis):

```bash
python3 -m venv ~/voice-venv && ~/voice-venv/bin/pip install piper-tts
curl -LO https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-pl_PL-gosia-medium.tar.bz2
tar xjf vits-piper-pl_PL-gosia-medium.tar.bz2
V=vits-piper-pl_PL-gosia-medium/pl_PL-gosia-medium.onnx
~/voice-venv/bin/python tools/gid_voice.py synth --tsv skins/polish-ui/voice-pl.tsv --model "$V" -o wavs --length-scale 0.95
python3 tools/gid_voice.py build SBE00000.GID --tsv skins/polish-ui/voice-pl.tsv --wav-dir wavs -o SIT00000.GID --rename IT
python3 tools/gid_voice.py render SIT00000.GID 50 632 1490 343 1461 4061 -o sample.wav   # listen first
python3 tools/imgpatch.py --image card.img --file SPEECH/IT/GID/SIT00000.GID --from SIT00000.GID --allow-resize
```

`voice-pl.tsv` has a few joke lines (e.g. "Nie testuj na produkcji." after
"Przejazd kolejowy", "Uśmiech do kamery." after "Fotoradar"). Edit the Polish
column to your taste before `synth`; each row must read well alone and inside
the unit's sentences (`gid_voice.py phrases` lists them). Details:
[skins/polish-ui/README.md](skins/polish-ui/README.md).

Polish letters in map labels (only for an OSM card whose labels use them,
such as the Poland card from the osm2clarion fork, which can also do this
itself with `[build] map_letters = "pl"`):

```bash
python3 tools/map_font.py card.img write            # dry run
python3 tools/map_font.py card.img write --write
```

On the unit: Settings → Other → Language → Select language → sixth row.

**Undo:** write the factory skin back
(`skin_recolour.py card.img --from-skn factory.skn --perm rgb --write`) and
put the original `ICODE001` and `SPEECH/IT` files back with `imgpatch.py`, or
use your original image.

## Theme and Polish together

The theme and the Polish menus live in the same skin file. Translate first,
then recolour and replace pictures in one write:

```bash
python3 tools/skin_recolour.py card.img --save-skn factory.skn
python3 tools/aui_translate.py apply factory.skn skins/polish-ui/pl-in-it-slot.tsv -o pl.skn
python3 tools/skin_recolour.py card.img --from-skn pl.skn --perm green \
    --replace skins/green-grid --write
```

Then the rest of sections 2 and 3 as above (boot animation, icons, country
names, voice). Try the finished image in the emulator before the car if you
can (next section).

## Other things in this repository

- **OSM maps of Poland** (or other countries): built with
  [neutrinus/osm2clarion](https://github.com/neutrinus/osm2clarion), a fork
  of [albertbm/osm2clarion](https://github.com/albertbm/osm2clarion). The
  generator that lived here was removed on 2026-11-25.
- **Emulator**: [neutrinus/leaf-hu-emulator](https://github.com/neutrinus/leaf-hu-emulator)
  (machine `clarion-qy7`) boots a card image with a unit flash, takes
  screenshots, taps the screen and records the voice. How to run a card:
  [docs/emulator/README.md](docs/emulator/README.md). An anonymous unit flash
  image built from firmware defaults: `tools/unitflash_anon.py`,
  `firmware/unit-flash/`.
- **Reverse engineering of the unit**: card format, firmware, hardware,
  SD lock (PIN), region checks. Start at the
  [research overview](docs/README.md) (verified findings, analysis tools,
  full documentation index), [docs/format/](docs/format/),
  [docs/firmware/](docs/firmware/), [docs/hardware/](docs/hardware/), and the
  [claims ledger](docs/research/claims.md) for what is fact and what is a
  hypothesis. Every experiment is in
  [docs/experiments/](docs/experiments/README.md).
- **Contributing**: [AGENTS.md](AGENTS.md) (working rules) and
  [TODO.md](TODO.md) (task board).

## Community sources

- LeafSDTools: <https://github.com/developerfromjokela/leafsdtools>
  ([wiki: updating map data](https://github.com/developerfromjokela/leafsdtools/wiki/Updating-Map-Data)),
  LeafSDTools Companion: <https://github.com/developerfromjokela/leafsdtools_companion>
- Map image mirror: <https://files.viaaq.eu/sd-images/>
- More: [docs/research/sources.md](docs/research/sources.md)

## Data handling and licensing

- **Code:** GPL-3.0-or-later, see [`LICENSE`](LICENSE). The drawings in
  `skins/` are this project's own (GPL-3.0-or-later; icon shapes from
  Bootstrap Icons, MIT).
- **OSM-derived data:** ODbL-1.0, © OpenStreetMap contributors.
- **Vendor data:** no Nissan/Clarion/Hitachi image, file, picture, text or
  recording is in this repository. Every tool reads them from your own card
  at run time. Do not redistribute proprietary map data, and never publish
  your unit's dumps or PIN.
- Reverse engineering here is done for interoperability. See
  [`docs/legal.md`](docs/legal.md).
