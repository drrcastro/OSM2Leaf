# EXP-2026-12-18-H158: Polish letters on map labels, chain badges in BICON001

## Question

1. Can the QY7 unit draw Ł, Ą, Ć, Ę, Ń, Ś, Ź, Ż in map labels, which a QY7 tile spells
   in Latin-1?
2. Can our own chain badges replace icons of `BICON001.DAT`, and where does the unit
   show them?

## Hypothesis

The map font in ROM image A (`dig_pfont_ucs_iso88591_hei_wx`, FDL) carries Latin
Extended-A. If the glyph program of a Polish capital is copied into the room of a
Latin-1 symbol that names never use (for example `£`), a label byte 0xA3 draws `Ł`.

## Inputs

- Test card: the Poland area card of EXP H157 (green grid skin, Polish UI, cameras,
  Leaf mark), copy of the first 64 MiB before the font tests kept as a restore point.
- Tile `B48R058R.DAT` with three names respelled through `bg_osm.tile_parcels`
  (`PARK WŁADYSŁAWA ANDERSA`, `DZIAŁKOWA`, `ŚLĘŻNA`) in the slot bytes.
- neutrinus/leaf-hu-emulator (`clarion-qy7`, built-in loader, anon flash).

## Method

1. Read the FDL index at font +0xC8 (12,258 LE u32) and list the values of the code
   points around 0x20, 0xA0-0xBF and U+0104-U+017B.
2. Positive control of the index model: write a recognisable glyph program into the
   room the model gives one letter, boot, and see which letter changes on the map.
3. `tools/map_font.py CARD write --write`: copy each Polish capital (the 4 extra
   header bytes of a kind-3 glyph left out) into a Latin-1 slot, entry kind 1, rest of
   the room zeroed, both ROM copies and both SUM4 words.
4. Respell the three labels with the new slot bytes, `imgpatch.py` the tile, boot at
   51.083185,17.044811 and drive west along al. Armii Krajowej (screens at 300..1350 m).
5. Badges: `skins/green-grid/chain-badges/src/make.py`, then
   `tools/bicon_badges.py write` into 14 fuel/shop slots (1-14) as a test map, imgpatch,
   boot; Settings > Navigation > Landmark Icons; map; Destination > Quick Stop.

Controls: labels the test did not touch (`ŁÓDZKA` folded to `LÓDZKA` by the build,
native `Ó` at 0xD3) on the same screens; a restored font (byte-identical to the
restore point in the font ranges) before step 3.

## Observations

- Earlier model (entry i = START offset of code point i + 0x20) gave blank letters or
  no change in four boots. Positive control (step 2): a program written into the
  room that model gives `R` changed every `S`. So entry i holds the END offset of code
  point i + 0x20; glyph(c) = data[v[c-0x21] >> 8 : v[c-0x20] >> 8], kind = v[c-0x20] & 0xff
  (1 Latin-1, 3 Latin Extended-A with 4 extra header bytes, 0 absent; the space ends at 6).
- Room sizes (bytes) of the Polish capitals: Ł 96 (after the 4-byte cut), Ą 162,
  Ć 154, Ś 178, Ę 138, Ń 130, Ź 90, Ż 106. Slots chosen to fit: Ł 0xA3 (156),
  Ą 0xA4 (240), Ć 0xA2 (200), Ś 0xBC (192), Ę 0xA9 (220), Ń 0xA5 (132),
  Ź 0xB1 (96), Ż 0xB0 (112). `Ó` is Latin-1 0xD3 and draws as it is.
- Step 4: the map draws `PARK WŁADYSŁAWA ANDERSA`, `DZIAŁKOWA` and `ŚLĘŻNA` with the
  right letters, the same size and baseline as their neighbours. Controls unchanged.
- The same font draws skin UI text (an earlier wrong write changed `ZOOM OUT`).
- BICON icons on the map: with Landmark Icons Restaurant and Hotel on, London shows the
  generic knife-and-fork and bed icons and a hotel chain logo; the Quick Stop list
  preview shows the same icons. The Landmark Icons list has five kinds only: charging
  station, restaurant, service area, hotel, hospital. Quick Stop has no fuel kind.
- The firmware holds a table of (u16, u16 group, u16 code) triples at card 0x48ac28
  (289 rows, group 9 = the 55 fuel brand codes 398-452); its first word is not the
  BICON index (BP 0x0193 has 254, its icon is 1). Not decoded further.

## Interpretation

- FACT: the FDL index stores end offsets; Polish capitals copied into Latin-1 slots are
  drawn on map labels (L4, emulator).
- FACT: BICON icons appear on the map only for the five Landmark Icons kinds and in POI
  list previews.
- HYPOTHESIS: a POI's icon is picked by its brand code through a firmware table; a
  restaurant or shop POI written with a hotel-chain code might take that slot's badge.
  Untested.

## Conclusion

Polish map letters work: osm2clarion fork branch `map-letters` writes labels with the
slots (`[build] map_letters = "pl"`) and `tools/map_font.py` patches the font of a card.
Badges and the writer are ready; showing them for fuel stations and shops needs a kind
the unit draws on the map, which is open.

## Follow-ups

- [ ] Full Poland build with `map_letters = "pl"`, check the labels of a whole city.
- [ ] One-variable test: a restaurant POI with a hotel-chain brand code, does it take the badge?
- [ ] Find the code-to-BICON table (start from the triple table at 0x48ac28 and its readers).

## Addendum 2026-12-19: which BICON slots take a replacement

Map icons are layer-25 points of type `0x00ff` with a side entry `0x2000 | code`
(`clarion_bg.emblem_entry`); scratch tests added them to the level-1/2 records of
`B48R058R.DAT` near 51.0836, 17.0284 with Landmark Icons Restaurant and Hotel on.

| Run | BICON change | Codes placed | Drawn |
| --- | --- | --- | --- |
| bc2 | slots 1-14: our badges | 0x0193 0x0195 0x01bc 0x0190 (fuel), 0x0391, 0x0dac, 0x0dad, 0x0dbe | fuel codes: nothing; 0x0391 knife and fork; 0x0dac bed; 0x0dad Best Western; 0x0dbe balladins (factory slots) |
| bc3 | same | 0x0385-0x039c, 0x0dac-0x0e3f grid | all restaurant codes: generic knife and fork; hotel codes: generic bed or a chain logo |
| bc4 | all slots: 1-bit numbered PNGs | hotel grid | nothing at all |
| bc5 | all slots: 8-bit palette numbered PNGs, 768-byte palette | hotel grid | nothing at all |
| bc6 | 21, 27: 2-colour 8-bit palette numbered; 22: our RGB badge | 8 codes as bc2 | 0x0dac, 0x0dbe: "21" |
| bc7 | 21: numbered; 22: our palette badge; 27: our badge as 16-colour palette | 0x0dac 0x0dad 0x0dbe | all three: "21" |
| bc8 | 21: numbered; 22: factory slot-27 PNG; 27: factory slot-61 PNG | same | all three: "21" |

- FACT: the generic hotel slot 21 takes our PNG (2-colour, 8-bit palette, no tRNS).
- FACT: a chain slot (22, 27) whose bytes change falls back to the generic hotel icon,
  even when it holds another factory PNG byte for byte (bc8). The unit therefore checks
  a chain slot against something we have not found: not a size or CRC table in ROM image A
  (searched as LE/BE u32 and u16 runs), not the BICON001 common header.
- Fuel and shop codes are never drawn on the map, whatever the slot.

Next: find the reader of BICON001 in Navi.exe and the check on a chain icon (gdb on the
emulator, break on the read of the BICON table), before any badge can show on the map.
