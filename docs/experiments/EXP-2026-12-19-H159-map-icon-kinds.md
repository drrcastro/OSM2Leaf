# EXP-2026-12-19-H159: which icon codes the QY7 map draws, and a patch for fuel

Date: 2026-12-19. Requested by the repository owner ("can Navi show other categories too?").

## Question

EXP H158 found that only restaurant, hotel, hospital and rest-area codes draw on the map.
Where is that decided, and can petrol stations, shops and parcel lockers be drawn too?

## Method

1. Sample: EU 2011 card (QSD-309-101), image A `Navi.exe` section `0x00011000`.
2. Search the code section for 16-bit literals of the generic kind codes found in H158
   (0x0384 restaurant, 0x0dac hotel, 0x07d0 hospital, 0x0cc8 rest area) within 512 bytes of
   each other: one hit, the literal pool at VA `0x4c1b6e` (07d0 089c 0dac 0914 0384 0cc8).
3. Disassemble the function that uses it (`tools/sh4dis.py --hex … --va 0x4c1980`).
4. Patch with `tools/landmark_kinds.py patch CARD --in-place`, emulator run bc12
   (leaf-hu-emulator, Wrocław, Landmark Icons Restaurant and Hotel on, drive al. Armii
   Krajowej; scratch tile with icon points of codes 0x190, 0x193, 0x195, 0x1e2, 0x1e3, 0x1f0
   and the H158 bc10 points; BICON with LIDL in slot 2 (0x195), ladybird in slot 12
   (0x1e2), InPost in slot 13 (0x1e3)).
5. Falsifier: if the fuel codes still do not draw after the patch, the table is not the gate.

## Observations

- `fn 0x4c19e0` zeroes a byte table of 0xe75 entries at its argument, then for setting ids
  0, 7, 6, 1, 8 calls a reader (`jsr @r13`, value at `@(20,r15)`) and, when the value is 2,
  sets a code range to 1, else to 0:

  | Setting | Codes set | Kind |
  | --- | --- | --- |
  | 0 | 400-499 | petrol stations |
  | 7 | 2000-2099 | hospital |
  | 6 | 2204, 3500-3699 | hotel |
  | 1 | 2324, 900-1099 | restaurant |
  | 8 | 3272 | rest area |

- The Leaf's Landmark Icons screen has rows Charging Station, Restaurant, Service Area,
  Hotel, Hospital; setting 0 has no row, so 400-499 is never on (H158: fuel never drawn).
- bc12 with the patch (two branches of the setting-0 block → `nop`, both copies, SUM4):
  the factory BP logo (0x193), the generic pump, and our LIDL, ladybird and InPost badges
  draw at 1/32 mi, next to the restaurant and hotel badges of H158.

## Interpretation

- FACT: the table built by `fn 0x4c19e0` is the gate for map icons; codes outside its
  ranges or above 0xe74 never draw.
- FACT: with `landmark_kinds.py` the fuel range 400-499 draws always. Free codes in it
  (e.g. 0x1e0-0x1e7, 0x1f0-0x1f3 hold no Polish fuel brand) can carry shop and parcel-locker
  badges without filing them under hotel or restaurant.
- Not checked: whether the patch has side effects outside the map (the table is local to
  icon drawing as far as read); the car.

Screens: project files `osm2leaf/odznaki-2026-12-19/bc12-*.png`.

## Addendum 2026-12-19: the Poland badge set, and an RGBA badge

Run bc13: BICON from `skins/green-grid/chain-badges/bicon-pl.txt` (fuel and shop chains on
the factory fuel codes 0x193-0x1d9, Max/McD/BK on 0x3c0-0x3c2, generic restaurant moved to
slot 14) with slot 15 (MAX) replaced by an RGBA PNG (real alpha, anti-aliased corners, 972 B);
`landmark_kinds.py` patch; osm2clarion fork `map-icons` with `[icons] fuel` and the Poland
chains on `dolnoslaskie.osm.pbf`: 7,803 icons (325 generic fuel, BP 37, Shell 45, Orlen 166,
Lidl 80, Biedronka 328, Żabka 884, Dino 340, Kaufland 25, IKEA 1, McD 53, BK 8, Max 2, plus
the H158 kinds), 11,979 points on `B48R058R.DAT`.

- FACT: Wrocław at 1/8 mi shows OSM restaurants, frogs, ladybirds, DINO, LIDL, McD, fuel
  pumps; Landmark Icons Restaurant and Hotel on, no switch for the fuel range.
- FACT: the RGBA badge draws, but the emulator ignores its alpha: pixels with alpha 0 are
  drawn black, near-transparent ones white (as it ignores the tRNS key, H158). Whether the
  unit blends alpha is not known; the factory icons use tRNS, so the set keeps tRNS.

Screens: project files `osm2leaf/odznaki-2026-12-19/bc13-*.png`.

## Addendum 2026-12-19 (2): fewer icons

The owner found the bc13 map unreadable ("too many restaurants") and asked to keep
restaurants out of the default view; search must still find them.

- FACT: the knife-and-fork icons left in bc14 (after dropping OSM's ordinary restaurants)
  were the 2011 card's own icons: the factory `B48R058R.DAT` carries restaurant (0x38b-0x39c),
  petrol station (0x1cb, 0x19e ...) and hotel icons in Poland, and the fuel-range patch made
  its 2011 petrol stations visible too.
- Fork `map-icons`: `[icons] plain` chooses the generic kinds (Poland: hotel and motel,
  hospital, rest area, fuel; no ordinary restaurants, cafes or guest houses), and the write
  step drops the card's own icons inside the background step's boundary (`bg.pickle`),
  keeping camera entries: 15,686 card icons dropped on the Lower Silesia tile; 3,234 OSM
  icons, 6,252 points written.
- bc15: Wrocław at 1/8 mi is readable: chains, fuel, hotels, no plain restaurants.
- The owner's unit has Landmark Icons > Restaurant and Hotel OFF (the emulator runs on his
  flash read-only and every run starts with both off), so restaurants are out of the
  default view anyway. POI search reads the POINT files (osm2clarion `point` step), not
  these icons: every OSM restaurant stays searchable.

Screen: `osm2leaf/odznaki-2026-12-19/bc15-wroclaw-bez-knajp-1-8mi.png`.
