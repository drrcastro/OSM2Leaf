# EXP-2026-11-25-H150-osm2clarion-pilot

- **Status:** done
- **Date:** 2026-11-25
- **Sample:** `none (tool-only task)` — the EU 2011 card image and the US 2011 card image from `files.viaaq.eu` (owner's images, not committed); the card built from them is not committed either
- **Tools:** osm2clarion `458f5f0d` (profile `poland`, area `dolnoslaskie`), `tools/card_mapcode.py`, `tools/ze0_consent.py`, `tools/audio_transplant.py`, `tools/ze0_launch.py --ui-start`, QEMU `-M ze0`
- **Claims:** C-10400–C-10401
- **Supersedes:** none
- **Superseded by:** none

## Question

Does a card built with osm2clarion's area mode (Dolnośląskie, EU 2011 base) boot in our `-M ze0` emulator, and what has to be changed on the unit-flash side?

## Hypothesis

It boots after the usual EU-on-US patches (map code, consent, audio). Falsifier: it does not reach `MAP_MAPOPERATION_NORMAL_MAP`.

## Inputs

| Item | Value |
| --- | --- |
| Image / file | EU 2011 card `LEAF_2011-2012_QSD-309-101_navi158_eu.img`; US 2011 card `LEAF_2011-2012_US.img` (control) |
| SHA-256 | EU `105e2032e480e8ba162a2a9d4b6624cb1dafee380379a9908f3f101b15076307`; US `53342430…c5383` (as in TODO "Shared inputs") |
| Offset(s) / VA(s) | flash `0x400000–0x45FFFF` (SRAM area 0) |
| Tool / version | osm2clarion `458f5f0d`; QEMU 11.1.3 `-M ze0` |
| Repo tool | `tools/card_mapcode.py`, `tools/ze0_consent.py`, `tools/audio_transplant.py`, `tools/ze0_launch.py` |

## Method

1. **Sample and hash.** The two images above; the pilot card is built from the EU image with osm2clarion area mode on `dolnoslaskie.osm.pbf` (openstreetmap.fr extract); their `card_check` rules all PASS.
2. **Commands.**
   ```bash
   python3 tools/card_mapcode.py set --image CARD --from-nk1 firmware/unit-flash/nk1-QY7200ND.bin --in-place
   python3 tools/ze0_consent.py patch CARD --in-place
   python3 tools/audio_transplant.py apply --in-place CARD US_CARD
   python3 tools/ze0_launch.py --card CARD --flash flash-eu.bin --peer panel --peer gps --gdb 1240 --ui-start
   ```
   `flash-eu.bin` is the anonymous flash with bytes `0x400000–0x45FFFF` set to `0xFF`.
3. **Controls.** Negative: the plain EU base with the same patches (no osm2clarion) on the unmodified anonymous flash. Positive: the unmodified US card on the same flash.
4. **Scope.** Boot to the map only. No driving, routing or zoom result is claimed.
5. **Falsifier.** The pilot card does not reach `MAP_MAPOPERATION_NORMAL_MAP` even with area 0 erased.

## Observations

- Anonymous flash as built: the pilot card and the plain patched EU base both stop after `Store Mgr Ready!`, with `ACM::WaitModule Timeout` lines and no `AUI Initialize Complete`; the panel never gets a touch guard to clear (uistart: "waiting for the first touch").
- Unmodified US card on the same flash: reaches `SRT_COLD_I_AGREE_NAM::CompleteShowScreen` (control passes).
- Pilot card on the flash with area 0 erased, US Audio.exe transplanted: reaches `MAP_MAPOPERATION_NORMAL_MAP`; the screen shows the factory London tile (consent text still drawn from a stale plane).
- Not reached: the car did not move to Wrocław in this session (the map stayed in scroll state), so Dolnośląskie roads were **not** seen on screen.

## Interpretation

- **FACT:** the pilot card is not what blocks the boot: the plain patched EU base fails the same way until area 0 is erased.
- **FACT:** with area 0 erased the card reaches the map.
- **UNKNOWN:** whether the osm2clarion roads draw near Wrocław (needs the car moved by GPS and wheel pulses, `docs/emulator/running.md` §5); routing on that card.

## Conclusion

Positive for boot, open for roads. The generator in this repository was removed in the same change (tools, `profiles/`, 36 dependent tasks closed as cancelled); see README.

## Overtaken by a later commit

none

## Reproduction

```bash
python3 tools/card_mapcode.py set --image CARD --from-nk1 firmware/unit-flash/nk1-QY7200ND.bin --in-place
python3 tools/ze0_consent.py patch CARD --in-place
python3 tools/audio_transplant.py apply --in-place CARD US_CARD
python3 - <<'PY'   # erase SRAM area 0 in a copy of the anonymous flash
b=bytearray(open('flash-anon.bin','rb').read()); b[0x400000:0x460000]=b'\xff'*0x60000; open('flash-eu.bin','wb').write(b)
PY
python3 tools/ze0_launch.py --card CARD --flash flash-eu.bin --peer panel --peer gps --gdb 1240 --ui-start
```

## Follow-ups

- [x] Roads near Wrocław drawn: see "Addendum 2026-12-01" below.
- [x] Whole-Poland build: see "Addendum 2026-12-01" below.
- [x] Route calculation on the whole-Poland card in ze0: see "Addendum 2026-12-05".
- [ ] Guidance while driving: not decided in ze0 (below); needs the car, or a factory-card control run in ze0.
- [ ] Upstream fix for the level-5 parcel overflow (below) instead of the local workaround.

## Addendum 2026-12-01: whole Poland

- **Input:** OSM `poland.osm.pbf` from download.openstreetmap.fr (2.4 GB, SHA-256 prefix f42c6401bf8a056c), osm2clarion profile `poland` area `poland` (relation 49715, cells B48R050R, B48R058R, B50R050R, B50R058R) on the EU 2011 base. The build takes about 2 h 40 min in the sandbox (OSM 20 min, roads 1 h 35 min).
- **FACT:** the tiles build (level 1: 9,291 parcels, 263,777 nodes; 3,191 turn restrictions written; level 2: 753 parcels).
- **FACT:** the coarse step fails in osm2clarion `tools/lev_roads.py` `road_block` with `struct.error: 'H' format requires 0 <= number <= 65535`. Level-5 parcel (5, 4) gets 12,963 road shapes (160,384 words): a layer offset is 75,302 dwords, past the 16-bit field. Level 5 takes 222 routes, 24,477 of 58,985 level-4 km.
- **Workaround (local, not upstream):** drop the highest-class level-5 shapes of an over-full parcel until the road block and the background offsets fit in 16 bits. 4,302 shapes dropped in parcel (5, 4); their graph links stay, only the drawn level-5 line is missing.
- **FACT:** card_check then reports 3 FAIL: `coarse_shapes` (the 4,302 links without a shape, from the workaround), `coarse_link_words` (10,216 words out of order) and `road_continuity` (L1 7 gaps / 7 breaks against OSM; L5 gaps 151). All other checks pass.
- **FACT (L4, ze0):** the card patched as above boots to the map. A standing car takes a far GPS fix (`fix 51.1079 17.0385`, pulses 0, speed 0), and the BACK button returns the view to the car. Wrocław is drawn with OSM streets, names and route shields from zoom 1 out to the country view; no map read errors are on the serial log.
- **FACT:** area mode strips the roads from every tile on the card; only Poland is rebuilt. London (the start screen) shows names but no roads, so the card is for Poland only.


## Addendum 2026-12-05: routes on the whole-Poland card (L4, ze0)

Same card, flash and launch command as the 2026-12-01 addendum. Destination by Map Menu (panel tap 763 267) then New Dest (130 377) on the map cursor; Start = tap 70 283.

- **CORRECTION:** the 2026-12-01 line "a standing car takes a far GPS fix" is not enough on this card. With the fix alone the car stayed in London for 90 s (London has no roads on an area-mode card). It moved after 90 s of `drive on` at 40 km/h with `pulses-milli 8333`, then standing (`drive off`, speed 0, pulses 0) on the Wrocław fix for 60 s.
- **FACT (short route):** cursor 600 yd from the car, Wybrzeże Wyspiańskiego. Serial: `CALC_RESULT_SUCCESS` 8, `NAVI_ROUTE_CC_NTF_DISPLAY_ROUTE` 12, no `CALC_ERR`. Screen: yellow route line, 1.0 mi. After Start: `RGD_V_VoiceOut` voice ID 11 with `005-01` and `005-03`, no `RGD_CVMake Err`, no "under-construction".
- **FACT (long route):** 10 zoom-outs, one drag; destination 177 mi away in a straight line. Serial: `LEV1OSIDE`, `LEV2OSIDE`, `LEV4Top` (Dijkstra 27–38 ms), `LEV2DSIDE`, `LEV1DSIDE`, `CALC_RESULT_SUCCESS` 8, `DISPLAY_ROUTE` 12. Screen: route line drawn, 267 mi, 4:37 h. No `LEV5Top` on this route.
- **FACT:** after Start on the long route the second voice request logs `005-01` but never `005-03`; `ERR_PRC_NAVI [0x0F],[0x00],ERR_LVL_B 0x40` is then logged 316 times and the composed screen stops changing (150 s of `drive on` at 50 km/h, taps included).
- **HYPOTHESIS:** that stall is the emulator's missing audio micom / speech path (the same run logs `CInaiProtocol … failed wait response` throughout), not the card. Not checked: no factory-card control run was made.
- **FACT:** the AUI street-name bar shows `STANIS?AWA` for `STANISŁAWA`; the map label layer draws `Ł` (2026-12-01 screens). Whether the unit's AUI font lacks the glyph or the emulator does is not checked.

## Addendum 2026-12-05 (2): level-5 overflow fixed, street search built (L2 checks, L4 route)

Rebuild of the whole-Poland card with two changes in the osm2clarion fork
(working tree on `poland-eu2011`, patch kept outside the repo).

- **Level 5.** `fa_encode.pick_level5` share made a profile key
  (`[roads] level5_share`). Measured share → routes, level-5 km of 58,985
  level-4 km: 0.40 → 222, 24,477; 0.30 → 95, 18,608; 0.25 → 77, 15,654;
  0.20 → 61, 12,482; 0.15 → 43, 9,554. With 0.20 the build drops no shape
  and `card_check` passes `coarse_shapes` and `coarse_link_words` (both FAIL
  on 2026-12-01). One FAIL remains, `road_continuity`: 7 one-to-four-unit
  gaps at level 1 against OSM and 3 class breaks at level 5 (A4, S3, S7;
  0 breaks by name).
- **Street search.** `[addr] source = "osm"`: 11.1 million tagged rows in the
  box, 5,558,398 inside the Poland relation; ADDRE021 holds 303,620 streets
  (266,474 with house-number ranges, 797,164 ranges), 9,716 streets (51,599
  addresses) left out for having no road of their name. Needed: tolerate
  repeated gmina names in the factory ladder, place by `addr:city` first, and
  cut memory (first two runs were OOM-killed at 14 GB; final peak 12.0 GB).
  `addr_resolve`: 834,310 of 834,310 street records resolve; the "joined"
  quality share is 88.6 % (tool threshold 90 %, reported FAIL).
  Settlement names stay the factory's (German exonyms such as BRESLAU).
- **Crossings and POI.** INTER021: 839,762 crossings, all resolve.
  POINT021: 80,455 records (55,947 OSM POIs in 4 categories plus 26,207
  settlements), all resolve.
- **ze0 (L4).** Card boots, Wrocław roads draw, routes of 53 mi (LEV2Top) and
  161 mi (LEV4Top) return `CALC_RESULT_SUCCESS` and draw.
- **Not tested: the search screens.** Hard keys (DEST) do not reach the UI in
  ze0 (EXP M8.H42), and `ze0_tap.py key` crashes Navi.exe on NK1 (its
  PostMessageW address is for build B). Street, crossing and POI search are
  therefore verified only by the osm2clarion resolvers (L2), not by firmware.
  Next evidence is the car, or a key path in the emulator.
- Moving the car: of two boots today, the 90 s drive phase without `on` left
  the car in London; `on` after `drive on` and a 120 s drive phase moved it.

## Addendum 2026-12-08: street and POI search on the Poland card in leaf-hu-emulator (L4)

The search screens could not be opened in `-M ze0`, so the same card image
(2026-12-05 build, map code, consent and audio patches applied) was run in
the fork `neutrinus/leaf-hu-emulator` at c21de58 (machine `clarion-qy7`,
built with `--target-list=sh4-softmmu`).

- That machine starts from the boot loader at flash offset 0, so the
  anonymous flash image (PROD and NK1 only) stays at the reset address. It
  needs a whole unit dump; the owner's dump was used locally (not committed),
  with SRAM area 0 erased.
- The dump carries the update flag (`BMF=5A`): the first boot shows the
  updater's cancel prompt. `tap 268 390` (Yes) clears it in the session
  overlay and the launcher restarts into the normal boot; map after ~220 s.
- MENU is host key `n` (MCAN `PUSH_SW`): MENU → Destination → Change Country
  POLAND → New Address. Typing `BOROW` shows 604 matches and greys out the
  letters that cannot follow; `BOROWSKA` lists 17 rows with settlement names
  (WROCLAW, STRZELIN, ...); BOROWSKA (WROCLAW) offers the house-number range
  1-283; 213 → destination map with the star on Borowska next to
  Puszczykowska.
- Points of Interest → By Name → `ORLEN`: 7 matches listed with settlement
  and distance.
- Not tested: crossing search, a route to the found address (the car stayed
  in London, where the card has no roads), driving.
- Settlement names shown are the Polish ones without diacritics, not the
  German exonyms the build log counts by (correction to the 2026-12-05 note).

## Addendum 2026-12-08 (2): village addresses, more POI genres, motorways on level 5, Ł; driving in leaf-hu-emulator (L2 checks, L4)

Fork `neutrinus/osm2clarion`, branch `poland-eu2011`, commits 66d08e1 and
9dacfc2. Emulator: fork `neutrinus/leaf-hu-emulator` with the built-in loader
(anonymous flash, SRAM area 0 erased), card patched as before (map code,
consent, audio transplant).

Changes and what was measured:

- **Level 5 had no motorway.** `fa_encode.pick_level5` takes whole routes by
  `route_rank`; a number with a letter (A4, S7) ranked last, behind every
  plain number, so at 20 % of the level-4 km level 5 held DK 1–72 and none of
  the A or S roads. That is what card_check reported as A4, S3 and S7 "broken"
  at level 5. Now a lettered route that is mostly motorway ranks right after
  the E-roads; `level5_share = 0.25` gives 40 routes (all A and S roads, DK
  1–14), 15,987 of 58,985 level-4 km, 9,696 level-5 shapes in 4 records, no
  overflow. card_check: no level-5 note left; `road_continuity` still FAIL on
  7 level-1 gaps of 1–4 units, everything else PASS.
- **Addresses with addr:place and no addr:street** (`[addr] place_streets`):
  the place name is the street, listed on the unlabelled roads within a
  0.005° cell of its houses. 33,981 place names in 439,874 cells. ADDRE021:
  386,977 streets from 8,539,399 addresses (before: 303,620 from 5,558,398);
  16,742 entries where the street is the settlement's own name (1,846,458
  addresses); 9,216 streets left out for no road (52,623 addresses). The step
  needed 13.9 GB RSS plus 3.4 GB swap after slotted points and dropping
  unused shapes (OOM at 16 GB before).
- **POI genres** (`[build] poi_genres = "eu2011"`): codes read from the
  factory POINT021. 120,478 facilities in 19 categories (before 80,455 in 5):
  petrol 7,398, supermarkets 15,428, pharmacies 11,430, ATMs 8,925, banks
  6,785, post offices 4,097, and so on. A key filter makes `extract_pois.py`
  12 times faster on the country with a byte-identical result (Dolnośląskie:
  20 s against 238 s).
- **Ł** was written `?` on a Latin-1 card (NFKD leaves it whole); now `L`.

In the emulator (L4), new card:

| Test | Result |
|---|---|
| Car | `drive_route.py`, 800–1500 m east at 40 km/h: the car leaves London for the GPS position and sits on a street (Wrocław, Poznań, Słubice, Przemyśl); the 50 km/h sign shows |
| Name bar | GENERALA ROMUALDA TRAUGUTTA (old card: GENERA?A) |
| Wrocław → Kraków (Latitude/Longitude destination) | 162 mi, 3:08, along A4; the overview draws A4 red with its shield. Old card: 162 mi, 3:09, same line, no motorway drawn at that zoom |
| Słubice → Rzeszów | 430 mi, 6:33; guidance starts and shows the first turn |
| Village address | New Address, street `BIELEW` → BIELEWO (BIELEWO, KRZYWIN); house-number range 1-133; 20 → destination star in the village |
| POI by genre | Petrol Station → all → Select a City OPOLE → 24 rows (AMIC ENERGY, ORLEN, BP, CIRCLE K) |

Open:

- **Szczecin restarts the system** (closed by addendum (3) below). With the car stopped in Szczecin
  (53.4329, 14.55) the log ends at `@RPF_srch: PRESRCH OSIDE` and the unit
  reboots, 2 of 2 runs on the new card and also on the 2026-12-05 card. A
  destination in Szczecin from Przemyśl does the same. Wrocław, Poznań,
  Słubice (German border) and Przemyśl (Ukrainian border) do not. So it is
  local to the data around Szczecin and older than today's changes; cause not
  found. No factory-card control run in Szczecin. Stargard (35 km) and
  Goleniów (25 km) are fine: the car stops there with no restart, and
  Stargard → Rzeszów calculates and guidance starts (375 mi straight line
  shown).
- After a calculated route, BACK twice left the UI frozen once, right after
  `STRAIGHT REGROUTE START` and a `ERR_MDL_WAVEDEV` error (guidance voice);
  not repeated, cause not looked for.
- Not tested: crossing search, postcode, guidance over a whole route.

## Addendum 2026-12-08 (3): the Szczecin restart is a coarse-graph node on a parcel line (L4, fixed in the generator)

The open item above is closed. Card and emulator as in addendum (2).

**Catching the fault.** `qemu-clarion … -M clarion-qy7,…,wdt=off -gdb
tcp:127.0.0.1:1240`, and a small RSP client (the sandbox gdb has no SH-4)
with one breakpoint at `0x8805259c`, the trap hook of `aerhd.dll` in NK
(module base `0x88051000`; `r4` = EXCEPTION_RECORD, `r5` = CONTEXT). With
the car stopped in Szczecin it fires once:

| Field | Value |
|---|---|
| Exception code | `0xC0000005` (access violation), read |
| Fault address | `0x00000008` |
| PC | Navi.exe `0x00361ee4` (PR `0x00361ede`) |
| Thread | route search (`@RPF_srch: PRESRCH OSIDE` is its last log line) |

`0x00361eda` calls `0x00361a08(node, other_index, selector, out)`, which
walks the entries of a section-2 node for the one whose word 0 (`& 0x3fff`)
is the wanted neighbour, and returns NULL when none matches. The caller
does not test the result and reads at +8. After the exception the unit
restarts.

**The node.** The node record in memory is level 4, parcel code
(43023, 54532), row 24, column 17, node 930 at (x=1070, y=0). It has two
real links, to node 929 (x=1067, y=0) and node 931 (x=1071, y=0). Both of
those are edge nodes with entries to the parcel below; node 930 is not: it
lies exactly on the parcel line with no edge entry.

| LEV3456R | level 4 nodes without an edge entry | of them on a parcel line (x or y = 0 or 2047) | level 5 | on a line |
|---|---|---|---|---|
| Factory EU 2011 | 364,807 | 0 | 33,560 | 0 |
| Our Poland card | — | 49 | — | 26 |

The factory's 8,022 level-4 and 802 level-5 nodes on a line are all edge
nodes. Levels 1 and 2 of our card have none either (`rd_build` already
moves junctions off the line). So the firmware treats "on the line" as
"has a twin in the next parcel" and asks for the entry.

**Fix** (osm2clarion fork, branch `poland-eu2011`): `lev_graph.build_level`
places a node that no side neighbour parcel holds at 1..2046 (`inner`);
the node order uses the placed coordinates, as the record encoder sorts
by them. `card_check` counts `inner nodes on a parcel line` per level and
fails on any.

**After the fix** (levels 4 and 5 rebuilt with `build.py --only coarse`, 51
min; the level-1/2 tiles come out byte-identical, so `--from master`
finishes the card; fork commit d9fa2aa):

| Test in leaf-hu-emulator | Before | After |
|---|---|---|
| Car driven 700 m and stopped in Szczecin (53.4329, 14.54) | restart, 2 of 2 | no restart; `PRESRCH OSIDE` logged 6 times, map shows Plac Rodła, name bar MARSZAŁKA JÓZEFA PIŁSUDSKIEGO |
| Szczecin → Rzeszów (50°02'29" N, 21°59'56" E) | restart | 492 mi, 7:42, fastest route plus two alternatives drawn |

Not done: a run of the other 74 nodes' places (they are gone from the
file, so there is nothing left to drive to), and the real car.

Debug recipe worth keeping: break at `0x8805259c` with `wdt=off`, read the
EXCEPTION_RECORD at `r4` (+0 code, +0xc address, +0x18 fault address) and
the CONTEXT at `r5` (+4 PR, then MACH, MACL, GBR, R0–R15, PC, SR).

## Addendum 2026-12-09: charging stations from OSM in REFER002 (L2 round trip, L4 in leaf-hu-emulator)

Question: can the Poland card list charging stations? The 2011 European
card has 880 in 15 countries and none in Poland (M4.85). This closes the
open ends of M4.85 and M5.79 (record body, index key, a station at its own
position). Code: osm2clarion fork, branch `poland-eu2011`, commit d381942
(`tools/ev_point.py`, `tools/extract_ev.py`, `tools/addr/build_ev.py`,
build step `ev`).

**Format** (measured on the 15 factory files; no vendor bytes here):

| Part | Layout |
|---|---|
| File | a cut-down REFER001 POINT file, stored plain: main frame header at 0x1000 with no trie, 24-byte rows at 0x1100, slot 15 nearby tree, slot 7 definition region (0x300 B), FACILITY frame (1000 a block), INFORMATION frame (200), two tail tables |
| Row | ladder (≤5 halfwords, ffff-padded), ffff, detailed code, category 0x77, ffff, language<<8, record index |
| Nearby tree | REFER001's, table flag word 0x8c00, leaf entry 9 halfwords: the 16 bytes of REFER001 plus the detailed code; a leaf is in x, y, name order |
| FACILITY record | REFER001's with 11 field lengths in its header (the dictionary's: area code, category, sub-category, detailed code, index, facility name, address, dndc-id, xy-coordinates, point of arrival, tie-up parking), the detailed code after the sub-category, and two halfwords after the address; tel pair = (0, INFORMATION index) |
| INFORMATION record | length, 8 field lengths (postcode, telephone, extended string, installed facility, user limitation id, parking capacity, plug info, image info), fields |
| Plug info | count, then (code, outlets) pairs |
| COORD001.DAT | at 0x1000: 0, size in halfwords, areas, 7, 0; per area a 48-bit mask with one bit (area n = bit n from the top) and a box of four parcel codes; trailer 0, size, 0 |

`ev_point.assemble(ev_point.Stations(file))` returns each of the 15 factory
files byte for byte (880 records).

**Codes, read off the unit's own screens** (leaf-hu-emulator, eight test
stations near Wrocław with varied fields):

| Field | Value | Charging Station Info shows |
|---|---|---|
| plug code | 0x0601 | Quick charge |
| plug code | 0x8697, 0x8698, 0x8699 | Domestic connector |
| plug code | 0x86ff | 3-pin blue industrial connector |
| detailed code | 0x205, 0x215 | quick-charger icon in the list and on the map (0x211: plug icon) |
| extended string `A B;` | A = 1 quick, 3 normal; B = 1 / 2 / 3 | Charging Fee: Charge-free / Charged / nothing |
| extended string `&n` | 1 | Open 24 hours: Yes (3: nothing) |

Not decoded: the difference between 0x8697, 0x8698 and 0x8699; the five
other marks of the extended string (`@ * ! % ?`, empty in all 880 factory
strings); the `items` bytes 574 factory records carry (ours carry none);
0x8600, 0x8601 and 0x0600 were built but their screens not looked at.

**Poland.** `extract_ev.py` on the OSM extract: 2,608 stations a 2011 Leaf
can use (228 with CHAdeMO), 517 left out (CCS or Tesla only, private), 163
twins within 25 m. `build_ev.py`: 2,594 on a road (14 have none in or around
their parcel), 1,973 named, 225 quick; `REFER002/POINT021.DAT` 670,464 B,
COORD001 lists 16 areas. The file is new on the card: `fatedit` creates it
and `drstr_refresh` now adds its row to DRSTR001.DAT.

**In leaf-hu-emulator** (card built by `build.py --from ev`, car in Wrocław):

| Step | Result |
|---|---|
| MENU → Destination → Charging Station → Near Current Location | list of 100, nearest QWELLO 650 yd; plug icons on the map |
| station icon | Charging Station Info: GREENWAY, Domestic connector, 1 Stations |
| station row | "GREENWAY Set as new destination.", route 1.2 mi, 0:08 |

Not tested: Near Destination, Show Along Route, the low-battery prompt, the
range display, the real car. A station without a name lists as "Charging
Station". Normal sockets are all written as Domestic connector, whatever
OSM says (Type 2, Type 1, household).

## Addendum 2026-12-09 (2): map version on screen, woods and parks from OSM (L4 in leaf-hu-emulator)

Two questions from the owner. Code: osm2clarion fork `main`, commits 06fe7c1
(`make_mmain.py --map-year`, `[build] map_year`) and 7ba1461
(`tools/green_areas.py`, build step `green`). Emulator: leaf-hu-emulator
`clarion-qy7`, anon flash, card = Poland build with map code, consent and
audio patches.

**Where "Map Version: 11-12YEAR" comes from.** MENU > Information >
Navigation Version shows that line for the 2011 European card.

| change on the card | line on screen |
|---|---|
| none | `11-12YEAR` |
| `HDD_INFO.TXT` line 3 `02-110100-00` -> `02-260100-00`, line 5 `11-05` -> `27-05` (file copy) | `11-12YEAR` |
| line 3 also in the raw copy at card offset 0x06000000 | `11-12YEAR` |
| year of all 102 plain UTF-16BE `DATA VERSION 11/06/27/01` stamps -> 26 | `26-27YEAR` |
| year 26 in `MMAIN001.DAT` only (stamp at file offset 0xe0), the other 101 back at 11 | `26-27YEAR` |

So the unit prints the stamp year of `MMAIN001.DAT` and that year plus one;
`YEAR` is a UI string (UTF-16LE table in a card file, next to "Map
Version:"). With the MMAIN year at 26 and every other file at 11 the map,
names and roads draw (Wroclaw) and a 232 mi route computes. The text is
not held in RAM as a string while the screen shows (a 256 MiB RAM dump has
no `11-12`), so the formatter was not located by search; the one Navi
reader of `HDD_INFO.TXT` found, fn 0x004e7b8c (called from 0x004dd15a with
`\SystemSD\` then `\UserSD\`, six lines into a struct), compares the two
cards' files for the update check and does not feed this line. This
corrects the note in osm2clarion `docs/QY7-UNIT.md` that MMAIN001.DAT is
read for its length only. Not tested: the real car (whether a changed year
triggers any one-time "new map" handling against SRAM).

**What the 2011 background holds, and replacing its green areas.** Decoding
section 1 of a factory tile with osm2clarion `bg_decode.py` (it reads
X08-02 records; tile and records rebuild byte for byte, 20 of 29,438
records of one cell excepted): layer 3 = wood 01a, heath 01b, park 01d;
layer 7/8/9 water; layer 0 area fill 02b; layers 5, 10, 11 lines; layer 25
labels and icons. Level-1 shapes of layer 3 carry type 0xc1xx, level-2
0x50xx. A parcel of bare land has a record with no layer table (875 of
27,624 level-1 records in B48R050R).

`green_areas.py` replaces layer 3 in every level-1 and level-2 parcel
wholly inside relation 49715 with OSM woods (landuse=forest,
natural=wood), heath and parks (leisure=park, garden, golf_course;
landuse=village_green, cemetery); meadows and grass are left out. Result
for Poland:

| cell | records | redrawn | outside | shapes before | shapes after | tile bytes before -> after |
|---|---|---|---|---|---|---|
| B48R050R | 29,438 | 23,053 | 6,385 | 4,751 | 230,321 | 53,915,392 -> 73,653,760 |
| B48R058R | 69,629 | 27,155 | 42,474 | about 48,400 | 229,194 | 116,309,504 -> 133,071,104 |
| B50R050R | 53,779 | 5,776 | 48,003 | 2,321 | 56,068 | 38,950,656 -> 43,486,976 |
| B50R058R | 65,773 | 12,192 | 53,581 | 8,890 | 67,206 | 39,139,328 -> 44,545,280 |

("shapes before" counts layer-3 shapes of the redrawn parcels; the
B48R058R figure includes a pilot pass over Dolnoslaskie.) OSM extract:
533,155 polygons, 13 min; apply about 10 min; `shape_index.py verify` 0
problems on all four tiles afterwards. In the emulator the new woods and
parks draw at 1/4 mi and 1/2 mi (Wroclaw: Park Szczytnicki and the green
west of it; Kampinos: wood edges and clearings where the card had one
blob), and a route Kampinos -> Rzeszow computes (232 mi, 3:56). From 1 mi
or 2 mi out the map draws levels 3 and up from `LEV3456R.DAT`, which keep
the card's shapes. Not done: water and built-up land from OSM, the coarse
levels, parcels that cross the border (they keep the 2011 layer), names of
new parks, the full `card_check` run on this card, the real car.

## Addendum 2026-12-09 (3): the whole background from OSM, coarse levels, names (L4 in leaf-hu-emulator)

Owner's follow-up: water, built-up land, the farther scales, railways, the
remaining area classes and names. Code: osm2clarion fork `main` ca1d36d
(`tools/bg_osm.py`, build step `background`, replaces `green_areas.py`);
upstream branch `pr-background`. Same emulator setup as addendum (2).

**What the records hold.** Tiles carry background levels 1 and 2;
`LEV3456R.DAT` carries levels 3 to 6 (3 and 4: one background record per
parcel at the odd pair index, as in a tile; 5: background and roads in one
record; 6: raw). Parcel sizes (lon x lat): L1 1/32 x 1/48 deg, L2 1/8 x 1/12,
L3 1/2 x 1/3, L4 2 x 4/3. Layers and classes read from the 2011 card and
checked on screen:

| Layer | Class | What | Shape |
| --- | --- | --- | --- |
| 0 | 0x2b | built-up land | polygon |
| 3 | 0x1a, 0x1b, 0x1d | wood, heath, park (0x1c not identified) | polygon |
| 4 | 0x26, 0x2a | airport grounds, runway | polygon |
| 5 | 0x1e, 0x20, 0x21, 0x22, 0x25, 0x73, 0x74 | golf, retail, sports, industrial, cemetery, university, hospital | polygon |
| 6 | 0x28, 0x29 | not identified | polygon |
| 7 | 0x15 (0x14 bays) | lake | polygon |
| 8 | 0x10 | river | line and polygon |
| 9 | 0x11 | canal | line and polygon |
| 10 | 0x01 | railway (levels 1, 2 only) | line |
| 11 | 0x07-0x0a | borders | line |
| 25 | - | label and icon points | point |

Type prefix per level: L1 0xc100, L2 0x5000, L3 0xa000, L4 0x8000. Record
forms that had to be handled to rebuild every record byte for byte: a
parcel reaching into further countries lists them in extra units before the
layer table (w9 = 12); a names section longer than 0xffff units stores only
the low 16 bits of its length; a bare-land record has no layer table
(nlayers 0).

**Names section** (inside the background record): header `>HH` (6, count),
five (offset, count) pairs, then entries (type, flags, x, y, [offset word
when flags & 0x4000], length, text). The card's place, water and site labels
come first, then the road labels (type 0x00ff, found from the road records
by their offset), then a sub-table. A label can be added after the last
entry when the sub-table offset is moved; the firmware draws it. Codes:
0x68 place, 0x82/0x83 river, 0x84/0x85 canal, 0x88 lake, 0x8c forest, 0xce
park, 0x95 cemetery, 0xc9 university; band bits as the type prefix; water
labels carry 0x100 and flags 0x2800, point labels flags 0x4800 and an offset
word (0x0c00 used). The 2011 card writes Polish names upper case and
ASCII-folded.

**Whole Poland, in place of the card's classes** (inside relation 49715;
border parcels keep the card's shapes outside the line):

| File | Shapes written | Names added | Size, MB |
| --- | --- | --- | --- |
| B48R050R | 874,432 | 49,188 | 73.7 -> 99.6 |
| B48R058R | 868,246 + sites | 40,492 | 116.3 -> 158.2 |
| B50R050R | 158,222 | 5,332 | 43.5 -> 47.3 |
| B50R058R | 251,245 + sites | 9,046 | -> 51.6 |
| LEV3456R (levels 3, 4) | 93,649 | 259 | 46.5 -> 52.3 |

OSM extract: 2,448,464 objects. Apply: 35 min for `LEV3456R.DAT`, about
25 min per large tile for the areas, 2 to 3 min for names. 0 records left
unbuilt, 0 overlay failures, `shape_index.py verify` 0 problems on the four
tiles. Small shapes are dropped per level (floor in parcel units), built-up
land and wood are closed over gaps first so that a town of many blocks
stays a town at 8 mi.

**On screen** (Wroclaw and Mikolajki, 1/16 mi to 80 mi): woods, parks,
water, built-up land, railways and the site classes draw at every scale
they were written for; park, lake, river and place names draw (PARK WRONI,
PARK SZCZYTNICKI, JEZIORO MIKOLAJSKIE, JEZIORO LUKNAJNO, WIDAWA, DLUGOLEKA).
Route Mikolajki -> Wroclaw computes: 368 mi, 6:16.

Two corrections made after the first look:

- Names of short waterways on far scales: a waterway is now named on level
  2 only from 15 km and on level 3 from 100 km of its whole length (ways of
  one name joined end to end). KANAL MLYNSKI, KANAL OPATOWICKI, KANAL
  MIEJSKI and BOCZNY still show at 2 to 8 mi: they are the 2011 card's own
  level-3/4 labels, present in the untouched base file.
- Double lake names (card SNIARDWY, OSM JEZIORO SNIARDWY): a lake is not
  named again when the record has a lake label equal but for the word
  JEZIORO.

Not done or not known: level 5 and 6 (32 mi and out) keep the card's
shapes; classes 0x1c, 0x28, 0x29 unidentified and left alone; the card's
own labels are never removed, so an old name can stand next to new shapes;
labels are not checked against each other for overlap; no icon points
(layer 25) are added; full `card_check` on this card not run; not tried in
the car.

## Addendum 2026-12-09 (4): motorway exit list, labels with icons, admin borders, runways, signposts (L4 in leaf-hu-emulator)

Owner request: of what the area-mode Poland card still took from the 2011
image, renew (1) the motorway entrance/exit list, (2) the old labels and
icons, (3) admin borders and runways, (5) signposts. TMC (4) and everything
abroad (6) stay as they are. Code: fork `neutrinus/osm2clarion` `main`
(c31cf6f FRWAY, b087065 the rest).

**1. Destination > M-way Entrance/Exit = `REFER001/FRWAY<area>.DAT`**
(Poland: area ordinal 20, file `FRWAY021.DAT`). Layout, read and written by
`tools/frway_io.py`; the card's `FRWAY009` and `FRWAY021` rebuild byte for
byte:

| Part | Content |
|---|---|
| prefix `0..0x1100` | type block at `0x1000`: trie words u32 `+6`, root size u16 `+0xe`, row address u32 `+0x12`, row words u32 `+0x16`, area ordinal u16 `+0x3a` |
| trie at `0x1100` | as ADDRE (character rows 12, key word 1, record words 9); key = shortest unique prefix of the route number |
| rows, 18 bytes | area ladder (5 words), `ffff`, 0, u32 route index |
| slot 7 (`0x800 + 6*7`) | 0x200-byte definition region: route records at `(0x24, 0x28)`, entrance/exit records at `(0x82, 0x86)`, largest record words at `0x30` and `0x8e` |
| FREEWAY-NAME record | `a0 nn`, u32 first entrance/exit, u16 count, `05 nmw`, ladder, route number; 2500 per block |
| ENTRANCE/EXIT record | POINT-like head (lat code, lon code, `0x800 \| x`, y, reference words, display lat/lon, references to every point of one road link), `nl 01 01 nmw 00 ff`, ladder, attribute `0x1000` exit / `0x1800` entrance, index, name; flag `0x0c` on the first record of a route, `0x0d` on the rest; 1200 per block; a route's records sorted by (lat code, y) |

The screen shows the name followed by the place of the ladder in brackets.

`extract_frway.py` takes the ramps from OSM: a `motorway_link` leaving a way
of a route `^[AS][0-9]+[a-z]?$` at its first node is an exit, one joining at
its last node an entrance; the point is 40 m along the link; the name is
the junction node's, else that of the nearest named junction of the route
within 2.5 km, else the link's destination. `addr/build_frway.py` places
each on the nearest road link of the built tiles (within 50 m, which drops
ramps of foreign routes) and drops twins within 300 m.

| | 2011 card | from OSM |
|---|---|---|
| Routes | 23 (14, 5, 6, 7, 8, A1, A12, A15, A18, A2, A4, A6, A8, E28 ... E77, S3) | 27 (A1 ... S86) |
| Entrances and exits | 959 | 3,029 (1,446 + 1,583) |

419 ramps without any name are left out. On screen: the route list reads
1/27, the exits of the A4 sort by distance from the car (Bielany
Wroclawskie 6.8 mi), and a destination set on that exit lands on the ramp
with a route to it.

**2. Labels and icons.** `[build] keep_names = true` made `rd_build` keep
the 2011 place, water and site labels of levels 1 and 2. It is now false
for Poland, and `bg_osm.py` theme `names` writes OSM's. A label code and an
icon class of layer 25 go in pairs on the 2011 card:

| Label code | Icon class | What |
|---|---|---|
| 0x68 | 0x0c | place |
| 0xce | 0x76 | park |
| 0x91 / 0xa0 | 0x26 / 0x31 | airport / airfield |
| 0x90 | 0x1e | golf course |
| 0x92 | 0x20 | shopping centre |
| 0x93 | 0x21 | stadium |
| 0x9e | 0x23 | castle, monument |
| 0x9d | 0x24 | amusement park |
| 0xc9 | 0x73 | university |
| 0xcb | 0x6e | town hall |
| 0xd1 | 0x64 | museum |
| 0x69, 0x95, 0x8d | none | suburb, cemetery, national park |

The text offset word of a point label is `0x0c00` for places and parks and
`0x2c00` for the site codes. Layer 25 is one kind-0 point group: plain
points `{type = level band | class, ref 0xffff}` sorted by class, then the
indexed points (classes 0x50, 0xff), which are left alone. In a record with
none of the card's own labels the card's icons of the classes above are
dropped inside the area and each new name brings its icon. A names section
of the form (0xffff, 0) with a sub-table alone (5 % of level-1 records) now
takes entries too. Levels 3 and 4 keep the card's labels; names are only
added there.

**3. Borders and runways.** Layer 11 lines: 0x07 country (kept), 0x08
voivodeship and 0x09 powiat (levels 1 to 4), 0x0a gmina (levels 1, 2). OSM
`admin_level` 4, 6 and, in Poland, 7 (8 is every town and village):
`[build] background_admin = "4,6,7"`. Each stretch is written once, under
the highest unit it bounds. Runways: layer 4 class 0x2a polygons, levels 1
and 2, from `aeroway=runway` buffered by its width (45 m where none is
given). Classes 0x1c and 0x28 occur only in Germany on this card, 0x29
hardly at all: nothing to do for them in Poland.

**5. Signposts and lanes.** osm2clarion already wrote them
(`[build] signposts = true`: `rd_build.py --signposts`, section 4); the
Poland profile lacked the flag, so the card had none. Now on.

**Whole-Poland build** (from `roads`):

| File | Signposts | Names added | Icons added | Size, MB |
|---|---|---|---|---|
| B48R050R | 1,631 | 57,726 | 40,930 | 54.4 -> 101.0 |
| B48R058R | 2,043 | 50,826 | 31,890 | 116.9 -> 159.7 |
| B50R050R | 188 | 6,349 | 3,544 | 39.0 -> 47.6 |
| B50R058R | 565 | 11,785 | 6,133 | 39.3 -> 52.0 |
| LEV3456R (levels 3, 4) | - | 259 | 34 | 46.5 -> 52.4 |

OSM extract: 2,558,102 objects, of them 36 + 820 + 3,762 border lines, 420
runways, about 21,000 named sites. 15 names sections in a form the tool
does not read, 0 icon layers, 0 overlay failures.

**On screen** (leaf-hu-emulator, anon flash, card patched as before):

- Wroclaw, 1/16 mi: STADION OLIMPIJSKI with its stadium icon, the
  university sites with theirs, SKWER LUDWIGA GUTTMANNA, the suburb ZALESIE;
  1/4 and 1/2 mi: PARK WRONI, PARK SZCZYTNICKI, PARK BISKUPINSKI, BASEN
  ZAKRZOW with icon, ODRA, WIDAWA; near the airport the plane icon with PORT
  LOTNICZY.
- Borders: thin lines of gminas and powiats at 1 mi to 5 mi around Wroclaw.
- Route A4 (west of Bielany) -> airport: 10 mi, 0:12, along A4 and A8;
  guidance starts and lists "MOTORWAY EXIT 7.7 mi".

Not shown on screen: a signpost or lane picture. With guidance on and the
car driven along the A4 the emulator screen stops updating (the freeze
known from earlier runs with guidance voice), before the Bielany junction
is reached. Control: the card of addendum (3),
built before signposts were on, freezes the same way on the same drive, so
the freeze is not the new section-4 data. What is known of the signposts is
that `sec4_check.py --sidecar` passes on all four tiles (4,427 signs, for
example `WROCLAW:WARSZAWA:POZNAN:PORT LOTNICZY` with `A8:S8:E67` ahead of
Bielany) and that the route across the junction computes.

Not done or not known: runways not looked at on screen; labels still not
checked against each other for overlap (WROCLAW over KANAL OPATOWICKI at
5 mi, the latter a 2011 level-3 label); 419 unnamed ramps left out of the
exit list; `card_check` on this card not run (the build was stopped at the
check step to free the machine); nothing tried in the car. Build notes for
the 16 GB sandbox: the addr step was killed at 13.9 GB once (a 3 GB swap
file gets it through) and needs about 1 GB of free disk for its JSON.

## Addendum 2026-12-10: label overlap rule, card_check and drive_check on the card of addendum (4)

**Label overlap.** The unit draws every label a record holds (two site
names over each other at 1/8 mi on the first card). `bg_osm.py` (fork
caccb7f) now leaves a new label out when its text box meets one the record
has, one given earlier, or one given to a parcel around it. Seen on screen:
a site label with offset word `0x2c00` starts beside its icon and runs to
the right, a label with `0x0c00` (place, park) is centred on its point. A
character is taken as 80 x 130 parcel units (my estimate from the 1/8 mi
and 1/4 mi screens, the same on every level); kinds are tried places
first. A site name is not written again in the next parcel.

| | Names | Icons |
|---|---|---|
| without the rule | 126,945 | 82,531 |
| with the rule | 72,801 | 49,872 |

On screen in Wroclaw: 1/4 mi and 1/2 mi are clean, 1/8 mi has one pair
left (STADION OLIMPIJSKI under a 30-character university name, longer than
a parcel is wide, so the parcels around do not cover it). The 2011 card's
own level-3/4 labels are not touched, so WROCLAW still stands over KANAL
OPATOWICKI at 5 mi.

**card_check** on the four tiles and the coarse file: 23 PASS, 2 FAIL.

- `road_continuity`: as on every Poland card so far (7 gaps and 7 breaks
  against OSM).
- `junction_marks`: 84 of 621,868 level-2 links carry a junction field
  other than the level-1 link under them. This check did not appear in the
  run of 2026-12-09 morning, made without `signposts`; with the flag the
  roads step also builds level 2 differently (621,962 level-2 links against
  1,030,310). Cause of the 84 not looked into.

**drive_check** (first run on a Poland card; 300 routes, 128,826 km):
FAIL.

- One link "does not expand: not named" on levels 2, 4 and 5 at
  53.9213, 14.2836 (class 10, the Swinoujscie ferry).
- Level 5: 11 routes use no level-5 link (limit 10 %: passes), 5 places
  where a route leaves level 5 with no run of its own links joining the
  ends: 52.19, 20.80 to 21.29 (Warsaw, S2), 53.42, 14.76 and 53.90, 14.27
  (Szczecin, Swinoujscie), and one fall-off of 3 links at 50.0857, 19.8020
  (Krakow).

Neither tool had its check step run on this card inside `build.py`: the
card image is patched in place for the emulator. Sandbox notes: card_check
takes 8.5 GB and about 45 min and was killed once next to the OSM extract.

Not done: the cause of the `junction_marks` and drive_check findings; a
signpost on screen; the car.

## Addendum 2026-12-10 (2): the card_check and drive_check findings, causes and fixes

Owner's ask: fix the FAILs of the addendum above and the old
`road_continuity` one. Fork `neutrinus/osm2clarion`, branch `main`
(commit "Fix the findings of card_check and drive_check on the Poland
card"). Evidence level: L2 (both checkers on the rebuilt card) and L4 in
leaf-hu-emulator for map and route; nothing on the car.

**Causes.**

| Finding | Cause | Fix |
|---|---|---|
| `junction_marks`, 84 of 621,868 level-2 links | A link marked as lying between the two carriageways of a divided road, cut by a level-1 parcel line (36 of 36 cases looked at on B48R050R: one level-2 link over 2 or 3 level-1 links in 2 parcels). The mark was looked up by the pair of end points, which the cut pieces do not have. | `rd_build.py`: a piece of the marked link's way inside the box of the link's points carries the mark (`inside_piece`). |
| drive_check: level-2/4/5 link "does not expand: not named" at 53.9213, 14.2836 | OSM has three ferry ways Swinoujscie - Ystad drawn 2 to 5 m apart (30349022, 1094106766, 1368747462). At level 2 they share nodes and one of two twin links is kept; level 1 keeps the link of another way, so no level-1 shape names level-2 link 16 of parcel (647, 7506). Levels 4 and 5 take their words from the level-2 word. | `rd_build.py` `bridge_dropped`: a level-2 link with no level-1 link of its own way is named through the free level-1 links that join its two ends. |
| drive_check: a route falls off level 5 at 50.0857, 19.8020 for 3 level-1 links | A4 junction Balice west of Krakow: the eastbound through carriageway is three ways with `ref=S52` alone. S52 is not among the level-5 routes (57 routes at `level5_share = 0.25`); A4 before it and `S52;7` after it are. | `fa_encode.py` `pick_level5`: class-1 numbered ways of routes off level 5, in runs under 3 km with both ends on level 5, go up (`ON5`, 59 ways in Poland: the 3 above and numbered `motorway_link` ramps of routes 14, 24, 79, 88, 94). |
| `road_continuity`, 7 level-1 breaks of 1 to 4 units against OSM | Not a fault of the card. In all 7 places OSM has the street as two ways whose end nodes are two different nodes about a metre apart, joined by a link of another name (Radom route 12 through a roundabout way of route 735; Wincentego Witosa; Jagiellonska) or by nothing (Osiedle Jana III Sobieskiego in Poznan: nodes 16.9129896 and 16.9129954 E, 0.4 m). The checker joined OSM pieces wherever two points rounded to the same level-1 unit, so it took the two ways for one. | `card_check.py`: the OSM reference joins its ways only where they share a node, and a piece of the card is held against the OSM piece most of its points lie on. |

The five lines "a route leaves level 5 ... and no run of its own links
joins the two ends" (Warsaw 52.19, 20.80 to 21.29; Szczecin; Swinoujscie)
are listed by drive_check and do not fail it by design: they are
motorway-class roads that are not level-5 routes at this share.

Left as is: two more level-2 ferry links of the same Ystad bundle (ids 15
and 17 in parcel (647, 7506), way 1368747462) end with "not named" and "no
shape at the first node" in `upper_link_shapes` (which passes: 3 + 1 of
310,955). No route of the 300 used them.

**How the causes were found** (reusable): filter `roads.json` to the ways
within a kilometre or two of the place and run `rd_build.py` with the
build's own flags on the cell's stripped tile. That takes 3 s and
reproduced the ferry and the junction-mark cases, so each fix was tried
before the full rebuild.

**Result on the rebuilt card** (rebuild from the `roads` step: roads
28 min, background apply 50 min, addresses 29 min, 2 h 15 min in all):

- drive_check, 300 routes, 128,826 km: **PASS**. Level 2, 4 and 5 "not
  expanding" 1 / 1 / 2 before, 0 / 0 / 0 after; level-5 links driven 2,226
  before, 2,245 after.
- card_check `road_continuity`: **PASS**, level-1 gaps and breaks against
  OSM 7 / 7 before, 0 / 0 after, over 43,653 roads. Unit tests keep the
  case that must still fail (two card pieces a unit apart where the OSM
  ways share the node).
- card_check `junction_marks`: 84 before, 4 after the first fix, then two
  more causes, each one place in Poland: a marked link that dips over a
  parcel line and back (its pieces lie outside the box of its two end
  points; the box now takes every point of the link), and a turning loop
  of another way that leaves one end of a marked link and comes back to
  the other (one level-2 link with the marked link's two ends over nine
  unmarked level-1 links; a piece with those ends now carries the mark only
  when its points lie in the marked link's box). With all three the
  per-tile count of the same comparison is 0 on each of the four road
  tiles (second fork commit, "Junction mark: a loop of another way ...").
- leaf-hu-emulator on the card of the first rebuild: the Balice junction
  draws at 1/16 mi with the A4 and S52 shields, and the route Balice to
  Rzeszow (50 02 29 N, 21 59 56 E) is 113 mi, 1:51, along the A4 eastbound
  through that junction.

**Final card** (second rebuild from `roads` with both fork commits,
2 h 22 min):

- card_check: **25 PASS, 0 FAIL** (was 23 / 2). `junction_marks`: 621,869
  level-2 links walked, none over another field; 11,464 marked level-1
  links, 11,247 of them between opposite one-way roads (the rest are pieces
  of a marked link cut by a parcel line). `road_continuity`: 0 gaps and 0
  breaks against OSM at level 1.
- drive_check: **PASS**, same counts as above (0 links not expanding).
- leaf-hu-emulator: the card boots at Balice, the map draws at all ten
  scales, and the route Balice to Szczecin (53 25 43 N, 14 33 10 E) is
  401 mi, 6:03.

Not done: signposts on screen (the emulator screen freezes on a guided
drive, see addendum (4)), the car.

## Addendum 2026-12-14: upstream review of the four osm2clarion PRs, what the fixes measured

The author of osm2clarion reviewed our PRs #4 (charging stations), #5
(Poland profile), #6 (background) and #7 (FRWAY): five points each, plus
"pyright must be clean in the added lines". All 20 points are fixed on the
`pr-*` branches of the fork and ported to its `main` (5607e5c). Level: L2
(unit tests, files read back, checks on the existing Poland card of
addendum 2026-12-10 (2)). The card was **not** rebuilt and nothing here
ran in the emulator or the car.

What the work measured about the card format and our data:

- **FRWAY rows are always 18 bytes.** A ladder shorter than five levels is
  padded with `ffff`: 12 of the 28 FRWAY files of the 2011 European card
  have four-level ladders (FRWAY004's first row is
  `0003 0001 0003 0035 ffff ffff 0000 00000000`), FRWAY023 has three-level
  ones too. Our writer sized the row from the first ladder, which was
  wrong for every such country.
- **FRWAY trie keys** take a space for each byte that is no letter or
  digit (`A1(M)` is keyed `A1 M`, `A-231` `A 231`).
- With both, `frway_io.assemble()` gives **27 of the 28** factory FRWAY
  files back byte for byte (before: only the five-level files without
  punctuation, Poland among them). FRWAY029 (Spain) differs at 0x82c, in
  the slot table, and is 5 KiB shorter from our writer; cause not
  investigated. `build_frway.py` refuses a card file that does not come
  back.
- A route's records are sorted by (parcel lat word, y, parcel lon word, x
  word, attribute, name) in most routes of most files, but not all: 74
  routes across 12 files are in another order. Our writer keeps that sort.
- **Ramps by OSM way id**: `build_frway.py` now references the link the
  roads step drew from the ramp's own way (shape sidecar `links[].way`).
  Poland: 27 routes, 3,014 records, 32 ramps left out because their way is
  not on the card (nearest-road snapping gave 3,029).
- **addr_resolve on the whole-Poland ADDRE021** (never run before, the
  chain scripts skipped the `check` step): 845,836 of 1,274,268 records
  resolved; the 428,432 others were place streets on unlabelled roads,
  which the check rejects by design. With the new `--place-streets` list
  (33,981 place names) all 1,274,268 resolve. The `joined` check of the
  same tool reads 750,893 of 1,091,471 same-parity neighbours, 68.8%
  against its 90%: OSM does not know every house and a village's numbers
  do not run along one road. `[addr] joined = 0.65` in the Poland profile.
  A run takes 43 minutes.
- **Background**: with the labels of the neighbouring parcels read first,
  tile B50R050R gets 3,257 new names and 2,026 icons (before 3,810 and
  2,333): 553 names would have run into a label of the next parcel or
  repeated its text.

Changes that alter a build (all on fork `main`): the card's own charging
stations and FRWAY records outside the rebuilt cells are kept; Ł becomes L
only with `[build] plain_letters` (the Poland profile sets it; tools get
it through `O2C_PLAIN_LETTERS=1`, so a tool run by hand on the Poland card
needs that variable); level 5 is never trimmed; the background step starts
from the `coarse` and `sec4` steps' own files.

Not done: a rebuild of the Poland card with these changes, a standard
(non-Poland) build through `check`, FRWAY029.

## Addendum 2026-12-14 (2): the PR branches merged with upstream main cd083fe, gmina by boundary

Upstream `main` moved 49 commits past c648b27 (to cd083fe) and GitHub
showed "This branch has conflicts" (build.py) on the open PRs. Upstream
`main` was merged into each branch (no rebase, no force push):
`pr-ev-stations` 82edda3, `pr-frway` af9c7ab, `pr-background` d833dc6,
`pr-poland` ea2e3c4. `git merge-tree` of each against cd083fe is clean.
Unit suites pass but for `test_doctor.test_ze1_card_for_ze1`, which fails
the same way on plain upstream `main` in this sandbox. pyright: 0 errors
in the lines each branch adds.

What upstream changed that touched us:

- Background records now have types (`clarion_bg.Record`, `Sub`, `Shape`)
  and the default format writes a subgroup per shape type. `bg_osm.py`
  uses those types; behaviour is unchanged.
- OSM addresses take their municipality from the administrative boundary
  that holds them (`admin_level` 8, key = `ref` or name), and a boundary
  with no kunta row stops the build.
- A new check, `addr_scope_check.py`. On the existing Poland card
  (`poland2.img.partial` against the EU 2011 base, ISO 616) it passes:
  394 newly empty city scopes holding 2,132 of 1,476,259 base street rows
  (0.14 %, allowed 1 %), 0 lost kunta prefixes; the base card has 5,404 of
  26,173 scopes empty, ours 740.

Poland on the boundary rule (`pr-poland`). Facts measured on
`poland.osm.pbf` and the card's ICODE tree (2,479 kunta rows, 2,379
distinct names, 94 names on several rows, 145 rows spelled `X (GMINA)`):

- Level 8 does not fit Poland: 27,096 boundaries (towns and villages),
  3,939 of them named like a kunta row. Level 7 is the gmina: 2,562
  boundaries; with `gmina X` read as `X (GMINA)` or `X`, 2,456 name a row
  (the rest lie abroad, or are the 24 below). None carries a `ref`.
- 25 rows have another name on the 2011 card: the large cities in German
  (BRESLAU, POSEN, WARSCHAU, KRAKAU, DANZIG, STETTIN, LODSCH, THORN,
  BROMBERG, KATTOWITZ, OPPELN, ALLENSTEIN, GRÜNBERG, LANDSBERG AN DER
  WARTHE) and gminas renamed since (STARGARD SZCZECINSKI, SITKOWKA-NOWINY,
  CZYZEW-OSADA, WABRZEZNO (GMINA) now gmina Ryńsk, and others). Upstream's
  merged-kunta rule finds every one by the positions of its factory
  records.

New profile key `[addr] admin_level` (Poland 7). Address step on whole
Poland, new against the run of 2026-12-10:

| | 2026-12-10 | boundary, level 7 |
|---|---|---|
| addresses with a boundary | 0 | 8,539,398 of 8,539,399 |
| kunta by its key | 0 | 7,869,923 |
| kunta by position among several rows | 0 | 657,983 |
| kunta by town name (addr:city) | 7,250,845 | 10,350 |
| kunta by position only | 1,288,554 | 1,143 |
| streets | 386,979 | 390,721 |
| streets with ranges / plain | 347,756 / 39,223 | 356,643 / 34,078 |
| ADDRE021.DAT bytes | 36,619,008 | 36,558,848 |

The step took 34 min and its memory peak rose above the sandbox's 16 GB:
the first run was killed after the kunta stage, the second finished with
a 3 GB swap file (1.5 GB of it used).

Not done: the new ADDRE file was not put on a card, so `addr_resolve.py`,
`addr_scope_check.py` and the emulator have not seen it; fork `main` does
not have the merge of upstream cd083fe yet.

## Addendum 2026-12-15: fork main on upstream cd083fe, whole-Poland rebuild, emulator

Marek asked to move the fork onto the current upstream, put our changes on
top and run the full Poland test in the emulator.

**Fork.** `neutrinus/osm2clarion` main = merge of albertbm main cd083fe
(49 commits) with our work (15e53e6), plus three commits made during the
run: 9064e19 (address step hands freed memory back between its stages),
2372e97 (`card_check.check_roundabouts` built the set of ring nodes once
per ring string and did not finish in 75 min; now the whole check takes
8 min), 19c8474 (see "Address scopes" below; also on `pr-poland` as
4bc9175). Conflict choices: upstream's inner-node clamp and its
`inside_piece(a, b, wy)` replace ours in `lev_graph.py` / `rd_build.py`;
address files come from `pr-poland`, `bg_osm.py` from `pr-background`;
`build.py` keeps the steps `background`, `ev`, `frway` next to upstream's
`cws`. Tests: 1219, one failure (`test_doctor.test_ze1_card_for_ze1`,
fails on plain upstream too). pyright: 0 errors in lines added against
upstream.

**Build** (EU 2011 base, `poland.osm.pbf` of openstreetmap.fr, all steps
from `factory`):

| step | result |
|---|---|
| strip | only the 4 Polish cells; roads abroad stay (upstream change) |
| roads | level 5: 57 routes, 7,958 of 30,548 level-4 km; junction mark on 11,358 links; signposts 2,082 + 2,649 + 237 + 751 signs |
| background | names added per cell 30,220 / 25,176 / 3,247 / 5,880 |
| addr | 8,539,398 of 8,539,399 addresses inside a level-7 boundary; 391,090 streets (356,984 with ranges, 34,106 plain); ADDRE021.DAT 36,563,712 B |
| inter | 839,754 crossings |
| point | 120,478 facilities, 19 categories |
| ev | 2,601 stations (200 quick) |
| frway | 27 routes, 3,014 records (61 ways not on the card) |

Address step memory after its stages (boundaries, addresses, settled,
placed, bare roads): 3.9 / 5.7 / 7.6 / 13.9 / 13.4 GB; 39 min. In the
16 GB sandbox it was killed twice with 1.7 GB of swap and passed with
the memory hand-back and a 4 GB swap file (1.4 GB used). The disk
(252 GB allowance) filled during `sec4`; old cards were removed with
Marek's consent.

**Checks.**

| check | result |
|---|---|
| card_check --tiles | all PASS except `junction_marks`: 4 level-2 links at parcel (603,7544), nodes 771/772/774, differ from the level-1 link under them |
| road_continuity | PASS, 0 breaks |
| card_check --card against the base | PASS (46 tiles untouched, 4 rebuilt, level seams 0 failing) |
| drive_check | FAIL: level-2 link not expanding at 4 places (52.3223,17.1390; 52.3785,17.2367; 53.5992,18.6181; 53.6838,18.6325), level 4 at the first two |
| inter_resolve | 839,754 of 839,754 PASS |
| point_resolve | 146,685 of 146,685 PASS |
| addr_scope_check | first run FAIL (below), after the fix PASS: 473 newly empty scopes holding 0.18 % of the base rows, 0 lost kunta prefixes |
| addr_resolve | PASS: 1,273,648 of 1,273,648 street records resolve; 754,166 of 1,082,183 same-parity neighbours join (69.7 %, bar 65 %); 42 min |

The card of 2026-12-10 had 0 in `junction_marks` and a passing
drive_check. Both new failures appear with upstream's rules in place of
ours; their cause was not investigated.

**Address scopes (our bug, found by upstream's new check).** The first
run lost 8 kunta prefixes: SLAWNO (20.2.9.6) and the second rows of
BOLESLAWIEC, SWIDNICA, OLESNICA, KOLNO, BRZEZINY, LIPNO, BRODNICA. A
gmina name that occurs twice in the country (`gmina X` → `X (GMINA)` or
`X`) took the rows of its first spelling only, so the addresses of one
gmina went to its namesake in another voivodeship. Fix in `settle.py`:
the key takes the rows of every spelling and picks by position, then
prefers the row under the same parent.

**Emulator** (leaf-hu-emulator, anonymous flash, card patched with
`card_mapcode --from-nk1`, consent patch, audio transplant). Screens:
project files `osm2leaf/poland-2026-12-15/`.

| test | result |
|---|---|
| boot, London | boots; London drawn with the factory roads |
| Wrocław map | drawn, OSM background |
| Wrocław → Rzeszów | 271 mi, 4:24, on A4 |
| Szczecin → Rzeszów | 395 mi, no restart |
| Wrocław → Berlin | destination set (184 mi straight line), **no route computed** |
| Poznań → Gniezno (through a drive_check fail point on S5) | 31 mi, 0:51 |
| address WROCLAW, LEGNICKA 58 | range 1–164, route 3.7 mi |
| village BIELEWO (KRZYWIN) | street BIELEWO, range 1–133 |
| POI petrol stations near Wrocław | list of 100 (ORLEN, BP, CIRCLE K) |
| charging stations near Wrocław | list of 100 (QWELLO, GREENWAY) |
| motorway list | 27 routes; A1 has 92 exits |
| address after the scope fix | city SLAWNO (GMINA) (POWIAT SLA…), one of the 8 lost scopes: street KOLONIA (WARSZKOWO, SLAWNO (GMINA)) listed, route from Wrocław 367 mi, 5:39 |

Cross-border routing does not work although the roads abroad now stay on
the card: upstream seals the coarse seams (edge entries into the rebuilt
parcels get 0x3fff). For a Poland-only card this is accepted.

Open: cause of the `junction_marks` and drive_check failures; the address
step needs more than 16 GB; `trim()` and the card_check speed fix are on
fork main only, not on an upstream PR branch.

## Addendum 2026-12-15 (2): the two failures found and fixed, seven upstream branches, the build made faster

Marek: "Tak, poszukaj przyczyny", then "może warto popatrzeć czy umiemy to
przyśpieszyć?" and whether memory falls too.

**junction_marks (4 level-2 links, parcel (603,7544)).** Grodziecka in
Siemianowice: two `tertiary_link` ways (40231499, 142972735) form a turning
lens between the same two points, both marked. Level 2 keeps one whole and
cuts the other at a point its simplify had dropped (`dropped_point`);
`inside_piece` looked for that point on the thinned way and missed it, so
the two level-2 pieces lost the mark their level-1 links carry. Fix:
`inside_piece` reads `wy['full']` where the way has it.

**drive_check (level 2 falls off at 4 places).** All four are where a
divided road narrows to one two-way road (S5 at 52.3223,17.1390 and
52.3785,17.2367; A1 at 53.5992,18.6181 and 53.6838,18.6325). OSM ends one
carriageway at a short `motorway_link` onto the other; it touches that
motorway only, so upstream's `ramp_kinds` reads it as a loop, a level-1
road, and level 2 and above end with the carriageway. Fix:
`carriageway_links()` gives a `motorway_link` that touches motorways only
and has at one end nothing but the end of one motorway way its road's
class and number. 5 links in Poland (the fifth on S6 at Gdynia).

Fork main 8f9f513. After a rebuild from `roads`: card_check 33 PASS, 0
FAIL (junction_marks: 619,371 links walked, none differing), drive_check
PASS (L2 not expanding 0), card against base, address scopes, addr_resolve
(1,273,648 of 1,273,648), inter (839,754), point (146,685) PASS.

**Branches for upstream** (each one commit on cd083fe, texts in project
files `osm2leaf/osm2clarion-upstream-prs-2026-12-15.md`): `pr-carriageway-end`,
`pr-junction-mark-l2`, `pr-level5-link`, `pr-ferry-overlap` (test written
for it), `pr-card-check`, `pr-addr-memory`, and `pr-map-year` merged with
upstream main.

**Build time, whole Poland, 4 cores and 16 GB.** Measured per step, old
code (fork main 8f9f513) against new (374e137), same inputs:

| step | before | after | peak memory after | what changed |
|---|---|---|---|---|
| roads | 32 min | 9 min | 5.9 GB | `rd_build.py --split` works out once what needs every way; each cell reads the ways within 0.5° of it; cells side by side |
| coarse | 2 min | 2 min | 4.9 GB | |
| background | 74 min | 27 min | 5.5 GB | extract filtered by key in the library (22 to 9 min); record shapes drawn in forked processes (52 to 17 min) |
| addr | 29 min | 26 min | 13.9 GB | names folded once |
| inter | 1 min | 1 min | 2.8 GB | |
| point | 9 min | 10 min | 4.3 GB | |
| ev | 5 min | 5 min | 4.4 GB | |
| frway | 7 min | 6 min | 3.4 GB | |
| master, card | 2 min | 1 min | | |
| **roads to card** | **2 h 43 min** | **1 h 27 min** | | |
| check | about 65 min | 15 min | 12.7 GB | addr_resolve parses a parcel once (42 min to 3.5); checks run side by side as memory allows |

How the time was found: cProfile on one cell of `rd_build` (60 % of a
cell's time went into rules run over the whole country's ways for every
cell), py-spy on the live processes of the other steps (`bg_osm apply`: 31 %
polygon unions, 9 % intersections; `addr_resolve`: 77 % in
`shapes_of`, the same parcel parsed for every reference; address step: no
single place, four passes over the extract about 30 %).

Proof of no change: sha256 of every file of the work folder after the old
build and after the new one. 152 of 153 are identical (tiles, coarse file,
ADDRE, INTER, POINT, FRWAY, EV, shape indexes, sign lists); the one that
differs is `bg.pickle`, where the filtered extract interleaves the kinds
differently while each kind keeps its order (the reader groups by kind,
and the tiles made from it are identical).

A repeated build on the same extract also skips the background extract
(stamp beside `bg.pickle`): 9 min less.

**Memory.** Not lower for the step that sets the limit: the address step
still peaks at 13.9 GB (the `placed` stage adds 6.3 GB) and needs swap on
16 GB. card_check on the country's tiles takes 12.7 GB, drive_check 9.1.
The roads step now takes 0.9 to 5.9 GB by cell, where every cell took 4 to
6 before. Not done: the address step by voivodeship or with compact
arrays; each of bg extract, addr (four times), pois, ev and frway still
reads the 2.4 GB extract on its own (4 to 9 min each).

Whole check step on the new build, run again after an environment restart
(fork main ab204d1): 36 PASS, 0 FAIL, 1488 s wall with the final
`card_verify` (about 10 min of it), peak 12.9 GB; the card got its final
name. Emulator on that card (map code, consent and audio patched the usual
way): boots at Wrocław, map drawn, a route to Rzeszów (50°02'28" N,
21°59'57" E) is computed and drawn; the map screen shows 229 mi to the
destination.

### Addendum 2026-12-16: fork on upstream 3c449fe, second review of the charging-station PR

Upstream main moved from cd083fe to 3c449fe (38 commits, all 2026-12-15): our
PR #5 (whole-Poland profile) and #6 (background from OSM) are merged there;
tests and pyright now run on every pull request; road fixes (a road whole
through a parcel corner, parcel-line crossings ranked with the neighbour's,
coarse seams sealed over the area's own cells); stricter card_check (a
cut-short road record and a level-2 node with no part-B block fail, a ring
string is matched to its own parcel's ring nodes, only the base card's own
failures are excused); QY7 labels spelled the factory's way instead of `?`;
a `cws` step in area builds.

Fork main = merge bc721fe (12 files in conflict). Choices: our `bg_osm.py`
(parallel draw) with upstream's 61a8977 ported by hand; upstream's
`ring_nodes` fix in card_check in place of our `ring_xy`; step list with
`ev`, `frway` before `master` and `cws` between `card` and `check`. 1,339
tests run, the one failure is `test_doctor.test_ze1_card_for_ze1`, which
fails on plain upstream here too; pyright 0 errors in added lines. All nine
`pr-*` branches are merged with 3c449fe and pushed.

Second review of upstream PR #4 (charging stations), four points, fixed in
`pr-ev-stations` a323fb6 and fork main c4ea6a7: the INFORMATION tail table
of 42 blocks has no zero word (read stops where a block does not start at
the last one's end); a card whose REFER002 is not the 2011 form stops
`build_ev` with a message, and a kept station goes over as its stored
bytes; `merge_twins` searches as many longitude cells as 25 m spans at the
station's latitude; the default plugs drop `type2_cable` (Poland: 2,608
stations to 2,569). The 15 REFER002 POINT files of the 2011 EU card (880
stations) pass the new form check.

Whole-Poland rebuild from `strip` on fork main c4ea6a7:

| step | wall | peak |
|---|---|---|
| strip | 113 s | 0.4 GB |
| roads | 718 s | 5.9 GB |
| coarse | 154 s | 4.9 GB |
| sec4 | 21 s | 0.6 GB |
| background | 1899 s | 5.5 GB |
| addr | 1659 s | 13.9 GB |
| inter | 68 s | 2.8 GB |
| point | 596 s | 4.3 GB |
| ev | 328 s | 4.4 GB |
| frway | 430 s | 3.4 GB |
| card | 217 s | |
| check | 1139 s | 12.9 GB |

Strip to frway 1 h 40 min. Check step: 36 PASS, 0 FAIL; addr_resolve
1,273,623 of 1,273,623, inter_resolve 839,562 of 839,562, point_resolve
146,685 of 146,685; drive_check PASS (300 routes, 128,825 km, level-2 and
level-4 routes with no link 0). Charging stations 2,562 on the card, FRWAY
27 routes and 3,014 records. Emulator on this card: boots at
Wrocław, map with names and charger icons, a route to Rzeszów is drawn
(229 mi to the destination on the map screen).

## Addendum 2026-12-17: fork on upstream b1b9533, review fixes, card for the car test

Upstream main moved to b1b9533; it now holds our #7 (motorway list), #20
(Poland profile options) and #22 (junction mark on level 2). Fork main =
merge 2c8341e; 1,356 tests pass, pyright 0 errors in added lines. What the
fork still has over upstream: the three speed-ups (upstream PRs #18 roads,
#19 background, #21 checks), the ferry fix (#23), `frway = true` in the
Poland profile and the card_check "inner node on a parcel line" FAIL.

The author's comments on #18, #19, #21 and #23 were read on the public PR
pages and fixed on the four branches (pr-fast-roads a180dc9,
pr-fast-background e413a04, pr-fast-checks 7312b66, pr-ferry-overlap
ef78c02), each merged with b1b9533. Among them: `run_many` gives rc 127 for
a program that cannot start and never hangs; `jobs_for` returns 1 when free
memory is unknown; `drawn_ahead` runs on a `ProcessPoolExecutor`.

Whole-Poland rebuild from `strip` on fork main 2c8341e:

| step | wall | peak |
|---|---|---|
| strip | 116 s | 0.4 GB |
| roads | 641 s | 5.9 GB |
| coarse | 151 s | 4.9 GB |
| sec4 | 21 s | 0.6 GB |
| background | 1915 s | 5.5 GB |
| addr | 1736 s | 13.9 GB |
| inter | 73 s | 2.8 GB |
| point | 620 s | 4.3 GB |
| ev | 334 s | 4.4 GB |
| frway | 476 s | 3.4 GB |
| card | 202 s | |
| check | 1229 s | 12.9 GB |

Strip to card 1 h 45 min. Check step: 36 PASS, 0 FAIL; addr_resolve
1,273,623 of 1,273,623, inter_resolve 839,562 of 839,562, point_resolve
146,685 of 146,685; drive_check PASS (300 routes, 128,825 km).

Emulator (leaf-hu-emulator, card patched with map code, consent and audio):
Szczecin to Rzeszów route drawn, 395 mi; charging station list near Wrocław
(100 entries, nearest 500 yd); motorway list 27 routes, Entrance/Exit
choice; address OPOLE (WOJ. OPOLSKIE), OZIMSKA: route 61 mi, 1:27. Not
checked in the emulator, as before: voice guidance and signposts on a
guided drive (the screen freezes there on every card), postcode search.

## Addendum 2026-12-17 (2): letters in the factory names of the 2011 EU card

Upstream merged #18, #19, #21 and #23 (dc53af7); fork main aba5a4a differs
from it by `frway = true` in the Poland profile, the card_check inner-node
FAIL and the letters branch below.

Inventory of every letter above ASCII in the names of the 2011 EU card
(QSD-309-101; 33 countries, ADDRE street names and 2,727,806 POINT facility
names). All names are upper case. The letters that occur are À Á Â Ã Ä Å Æ
Ç È É Ê Ë Ì Í Î Ï Ñ Ò Ó Ô Õ Ö Ø Ù Ú Û Ü and nothing else: no ß, Ð, Þ, Ý.

- ß: none; Germany has 671,793 street names with SS, facility names 147,412
  with SS.
- Đ: DJ in Croatia (TUDJMAN 112, DJURE 76, RUDJER 71, DJAKOV 29, against
  TUDMAN 1, RUDER 1). The author confirmed both on his 2014 QY7 card and that
  QY7 search keys spell DJ.
- Ħ, ı, Ŧ, Ŋ, ĸ: no evidence; the card has no Malta, Turkey or Iceland.
- Countries whose alphabet does not fit Latin-1 are written in plain ASCII,
  the Latin-1 accents included: Poland has 12 names with a letter above ASCII
  in 294,608 (ferry lines and German surnames; no Ó), Czechia 176 in 104,811
  (Ü Ö Ä only), Slovakia 69 in 30,055, Croatia, Slovenia, Lithuania, Bulgaria
  and Greece none. Romania keeps Â and Î, Estonia Õ Ä Ö Ü, Hungary Á É Í Ó Ö
  Ú Ü with Ô Û for Ő Ű. osm2clarion keeps Ó in a Polish name (ZÓLKIEWSKIEGO);
  the 2011 factory would write ZOLKIEWSKIEGO.

Branch `pr-factory-letters` in the fork (Đ as DJ, ẞ as SS always on; a test
that a QY7 key is cut from the card's spelling). The later images (2014,
2016, 2019) could not be read: the image server answered 521 on 2026-12-17.
