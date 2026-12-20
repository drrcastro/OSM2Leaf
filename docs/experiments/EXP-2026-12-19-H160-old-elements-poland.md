# EXP-2026-12-19-H160: replacing the last 2011 elements of the Poland card

Date: 2026-12-19. Requested by the repository owner ("handle points 1-4": 2011 labels on
levels 3-5, the level-6 background, the municipality list in address search, the country
border and unknown background classes).

## Method

1. Sample: osm2clarion fork branch `map-icons` (commits f03dd3b, 2622f60) on the whole-Poland
   area card (EU 2011 base); `bg_osm.py apply` on `LEV3456R.roads.DAT` with all themes
   (17 min, 2 jobs), `icode_rename.py` on the card, `imgpatch.py --allow-resize`, then
   `drstr_refresh.py MAPAL001:LEV3456R.DAT`.
2. Emulator: leaf-hu-emulator, anon flash, start in Wrocław, drive al. Armii Krajowej,
   north-up, zoom out 1/16 mi to 320 mi; Destination > New Address > POLAND > City keyboard
   (STARG, CZYZ, List).
3. Falsifier per point: an old label / old shape / old name still drawn inside Poland.

## Observations

- Unknown background classes 0x1c, 0x28, 0x29 occur only outside Poland (checked
  2026-12-09); nothing to replace.
- Levels 3-5: 3,193 card labels inside the boundary became unreferenced road labels of the
  same length (road labels are addressed by word offset, so nothing may move); 974 OSM
  names and 796 town points added; 98 records got the OSM country outline in place of the
  card's 0x07 line near it.
- Level 6 is one record for the whole card (box lon -20..68, lat 21.3..80, x stored
  relative to x_base 1024). Inside Poland it holds only land/sea (layer 1), country border
  (layer 11, 0x07), 3 lakes (layer 7) and about 130 river pieces (layer 8); no names.
  Redrawn as lakes >= ~90 km2, rivers >= 200 km and the OSM border; card shapes clear of
  the boundary are kept byte for byte (a first try re-encoded them and lost 47 lakes and
  266 river pieces abroad).
- First emulator runs showed nothing at 80 mi and no zoom-out past it: the larger
  LEV3456R.DAT was read with the old size from DRSTR001.DAT. After `drstr_refresh` the
  run draws every level (1/16 mi .. 320 mi), level 5/6 with OSM rivers and borders in
  Poland.
- OSM regions (admin_level 4) end at the shore while the area relation reaches out to sea,
  so the region outline drew a line along the coast at level 5. Fixed in the extract
  (only edges two units share); takes effect on the next full build.
- Address search: ICODE001.DAT (area tree, 8 language frames) and ICADM021.DAT (the city
  keyboard's copy, rows of the same form, each list sorted) renamed in place. ICADM:
  Stargard, Stargard (gmina), Czyżew, Słupia Konecka and half of Kąkolewnica fit and keep
  the order; Bratian, Ryńsk, Nowiny and Powiat Karkonoski would break the sort and are
  left. The card's files hold the new names (checked by reading the raw clusters), but the
  emulator's city list still shows STARGARD SZCZECINSKI (GMINA) and CZYZEW-OSADA. No file
  on the card holds those strings any more. Source of the old names: open.

## Result

Points 1, 2 and 4: PASSED in the emulator. Point 3: names changed in both files, NOT
visible in the unit's city list; where the keyboard reads them from is unknown (next step:
trace the file reads of the city keyboard).

## Not done in place

Redzikowo (name too long for its field and frame slack), the new municipalities Grabówka
and Szczawa, the city county Wałbrzych, abolished Ostrowice: these need new rows, which
the in-place renamer cannot add.

## Addendum (2026-12-19, 11:20): where the city keyboard reads names

- Emulator run with `-trace sdcard_read_block`, reads mapped to files through the FAT
  chains: opening the City keyboard and typing STARG reads only `POINT021.DAT.cmp`
  (1,163 blocks); ICODE001 is read when the country is picked, ICADM021 not at all.
- POINT021 keeps the card's settlements (category 31) and the ADM frame (area names; keys
  = each name whole and by every later word, rows flagged 0x4000 for a later word, keys cut
  to the shortest that stay apart). Rebuilding keys and rows from the names gives the
  factory frame back byte for byte, so `build_point.py` now renames settlements and ADM
  names by `[addr] renames` and rebuilds the index (fork 59f991a).
- Emulator after the new POINT021 (plus `drstr_refresh` of its plain size): STARG lists
  STARGARD (powiat stargardzki), STARGARD (GMINA), STARGARD GUBINSKI. PASSED.
- The ADM frame has no fixed name fields, so a longer name (Redzikowo) would fit there; the
  area tree (ICODE) still cannot take it.

## Addendum (2026-12-19, 11:50): Redzikowo

- ICODE001.DAT: gmina Słupsk's chain (10 rows, 236 bytes) does not fit in the 174 bytes of
  slack after its frame. The renamer now moves the frames after it down by whole 0x800
  sectors and rewrites their start in the frame table (rows address their frame
  relatively; no other slot points past the table). Poland 2011: 7 of 8 frames moved by
  0x800, file 111,378,432 → 111,392,768 bytes; every frame's tree walks back with the same
  508,617 rows, only names under the renamed rows differ (fork 3793794).
- POINT021: the gmina's ADM name renamed when its county (from ICODE's local-language
  frame through the ladder) is POWIAT SLUPSKI; the city Słupsk keeps its name.
- Card: ICODE001 and POINT021 written, DRSTR plain sizes refreshed. Emulator: the country
  pick reads the moved ICODE without trouble; City keyboard REDZIK lists REDZIKOWO
  (one entry) and selects it. PASSED.

## Addendum (2026-12-19, 16:00): new rows and moved units in the area tree

Owner asked not to drop names to make room ("build the structure so all of them fit"),
and to be able to build such structures for countries with more units.

- Area frame layout (ICODE001 and ICADMnnn, kind 1): lists in depth-first preorder, each
  4-byte aligned; a list's last terminator holds the back-link to the list holding its
  parent row (top list: ffffffff). Some lists carry a nameless 6-halfword entry between
  their rows and the last terminator (rlen 6, nlen 0, roff, cnt, idx = row count) that
  points at a list of its own: UNITED KINGDOM's county list ends with one (the list right
  after WORCESTERSHIRE's subtree). Parsed with those entries, all 8 ICODE and 8 ICADM021
  frames write back byte for byte and no frame has unreferenced bytes left.
- How Navi loads a country's tree at startup (Navi.exe fn 0x3f2168 completion → 0x3f1214
  walker, 0x3f1018/0x3f0e94 request builder): it reads one county subtree per request,
  from the row's list up to the smallest roff of the other rows (and nameless entries)
  that is greater, else to the country's end (next country row, else the frame's `tot`
  from the frame table). The walker copies lists in file order and checks only u16
  sizes; it never follows a list outside what was read. So lists must be in preorder,
  and every pointer (rows and nameless entries) must be rewritten when the tree moves.
- Crash seen before the fix (emulator, gdb on Navi): adding the city county WALBRZYCH
  under WOJ. DOLNOSLASKIE grew every frame; the stale nameless entry still pointed at the
  old offset, so WORCESTERSHIRE's read was 0x150 bytes short and the walker ran into
  stale buffer bytes (access violation at 0x3f11da, size 0xfffd). Gmina-only moves had
  grown the frames less and happened to stay inside the read.
- Tools (fork osm2clarion `map-icons` 7b51b69): `tools/addr/icode_tree.py` (tree model,
  serializer, edit_frames), `icode_moves.py` (append rows, copy subtrees, moves.json
  remap), builds `--icode` for addr/inter/point/ev/frway, profile `[[addr.moves]]`.
  New rows are appended at the end of their parent list (no existing ladder changes).
- Emulator (card with all moves + renames, POINT021 rebuilt on the remap): boots normally
  (Navi starts once, voice ready). City keyboard: GRABOWKA (POWIAT BIALOSTOCKI, WOJ.
  PODLASKIE), ZASCIANKI (GRABOWKA, POWIAT BIALOSTOCKI), SZCZAWA (POWIAT LIMANOWSKI),
  WALBRZYCH (WOJ. DOLNOSLASKIE), OSTROWICE (DRAWSKO POMORSKIE, POWIAT DRAWSKI),
  REDZIKOWO (POWIAT SLUPSKI) and SLUPSK (WOJ. POMORSKIE). PASSED.
- ADDRE021 rebuilt on the new tree (`--icode`; the addr step peaked near 14 GB and needed a
  4 GB swap file in the 16 GB sandbox): 36,566,528 bytes. Streets of moved villages carry
  the new ladders (ZASCIANKI 20/9/3/15/1 under gmina Grabowka, SZCZAWA 20/5/8/12/0, BORNE
  20/15/3/1/13 under Drawsko Pomorskie). Emulator: city ZASCIANKI (GRABOWKA, POWIAT
  BIALOSTOCKI), street AKAC lists AKACJOWA and AKWAMARYNOWA (ZASCIANKI, GRABOWKA); the
  destination preview shows Akacjowa by road 65. PASSED.
- Leftover: one street record (1 address) named SZCZAWA still sits on the old village row
  under Kamienica (20/5/8/2/1); not chased.

## Addendum 2026-12-19 19:30: whole area tree of Poland written anew from OSM

Question (owner, 17:06): rather than patch the card's tree unit by unit, build all of it
again? Then (17:44): hamlets too, since the old card had them; and make the generator fast.

- Comparison first. Gminas: the 2011 card and OSM `teryt:terc` boundaries share 2,457 of
  2,479; the 22 others are the known renames and moves plus gmina ZIELONA GORA, merged into
  the city in 2015. Settlements: the card has 25,981 rows (19,401 names); 24,758 match an
  OSM city/town/village of that gmina, 535 only a hamlet, 687 nothing.
- List order on the card: every one of the 2,875 lists under Poland is sorted by name with a
  hyphen read as a space (`key = (s.replace('-', ' '), s)`), 0 exceptions.
- Deepest-level row-count terminator: 2,406 of the 2,479 settlement lists carry it; the 73
  without are all one settlement named like its gmina, with no rule found. New lists get it;
  a list that stands for a card list keeps the card's choice.
- ADM frame of POINT021 (what the city keyboard lists): one record per gmina and per
  settlement except a settlement named like its gmina (2,287 cases); 49 extra records in
  other languages (VARSOVIE, CRACOVIA). Records are in `search_key` order (0 exceptions).
- Settlement records (category 31) carry a full ladder: (20, woj, county, gmina, settlement).
- Other language frames: the German frame names some city gminas in German (BRESLAU,
  STETTIN); the local frame (language 20) has today's Polish names. The fork's settle.py
  reads frame 0, which is the German one (pre-existing; it copes through its merged-unit path).
- Tools (fork osm2clarion `map-icons` 5af17c4): `tools/addr/tree_osm.py` (units by code,
  places assigned by gmina boundary, 2.5 min on the Poland extract), `icode_rebuild.py`
  (writes the tree into every area frame, about 25 s; byte for byte on the card's own tree;
  every old ladder mapped to a new row in moves.json: by name, then within the grandparent,
  shared children, first word, else the nearest new place by coordinates from the card's
  own settlement records), build step `icode` with `[addr.tree]` in the profile.
- Result for Poland: 16 voivodeships, 380 counties, 2,479 gminas, 103,803 places (city,
  town, village, hamlet; same-name places within 3 km merged). Of the card's 25,981
  settlement rows 25,483 found again by name, 498 sent to the nearest place.
  ICODE001 115 MB, POINT021 63.5 MB plain (103,801 settlements; 2 have no road nearby), ADDRE021 37.3 MB, INTER021 19.3 MB.
- Speed: the POINT build spent 90% of its time re-parsing the same parcel for every nearest
  road query (1 million queries). Caching each parcel's segments and measuring with numpy
  gives the same answer on 20,000 random queries and an identical POINT021; 2.4 min instead
  of about 12. The tree reader reads row heads directly (2x faster).
- Emulator (leaf-hu-emulator, Marek's flash, test card with all files): Navi starts once,
  voice ready. City keyboard MILON lists MILONOW (OLAWA (GMINA), POWIAT OLAWSKI), a place
  the 2011 card did not have; its City Centre opens the destination preview on Milonow.
  WROCLAW (WOJ. DOLNOSLASKIE) leads the WROCLAW list; street DZIALOSZYNSKA (WROCLAW) shows
  on the map. PASSED.
- Not checked: every one of the 498 remapped rows; a place in OSM with no addresses has a
  City Centre only.

## Addendum 2026-12-19 22:00: no 2011 data left in Poland's address files

Owner: yes to (1) settlements without the 2011 street file and (2) other-language names
from OSM; the Map Version line is already solved (`[build] map_year = 26`, MMAIN001 stamp).

- Frame languages on the 2011 card (country names in each frame): 5 German, 4 French,
  2 English, 7 Italian, 10 Dutch, 6 Spanish, 8 Portuguese, 20 local. The card gives own
  names to 2–14 Polish cities per language (German: 14, e.g. BRESLAU, LODSCH; English 2:
  CRACOW, WARSAW) on the city county, gmina and city rows, plus German voivodeships.
- Now from OSM `name:xx` of place=city nodes (fork 19e0ad9, `[addr.tree] languages`,
  `translate = ["city"]`): 53 cities, e.g. German HIRSCHBERG, LIEGNITZ, STETTIN; French
  CRACOVIE, VARSOVIE, RÉSOVIE. A name that only differs by accents (Łódź → LÓDZ) is skipped.
  German voivodeships now carry the Polish row name, like the other languages.
- Addresses: rule d of settle.py (no addr:city match) now picks the nearest OSM place of the
  gmina from the new tree instead of the nearest 2011 street record. 8,539,398 addresses,
  433,793 streets; ADDRE021 37.6 MB.
- The addr step writes `street_ladders.json` (street, settlement ladder, mean position per
  0.01° cell). INTER: 802,622 crossings take the ladder of the same street's addresses within
  5 km, 52,039 the nearest addresses. POINT facilities, chargers and motorway ramps: nearest
  addresses. Before, all four took ladders from the 2011 card's own records.
- Emulator: boots (Navi once, voice ready); WROCLAW → LEGNICKA (WROCLAW), PLAC LEGIONÓW
  (WROCLAW). PASSED. Not checked in the emulator: a German UI, a crossing search.

## Addendum 2026-12-20: the full set (owner: "zrealizuj komplet")

Five items: level 5 at the factory share, Polish letters in the lists, Polish UI without
cut words, the level 3–5 names sections rebuilt instead of tombstones, less memory in the
addr step. Fork osm2clarion `map-icons` fc13d93, 723b956, 52fcf1c, 3e67191.

- Skin strings: a frame is `[u32 len][UTF-16][u16 NUL][pad4]` (see the 2026-12-19 note).
  First emulator run of a skin rewritten with longer texts and the chunk sizes written
  again (records after the chunks moved, section 3 kept): the skin does not load at all
  (no "Skins = 36905" in the debug log, SYS_NOTIFY_SYSTEM_SHUTDOWN, restart loop). Second
  run with every chunk at its old size and offset, zero fill at the end: boots once, Polish
  menus with full words ("Ustawienia mapy", "Preferencje trasy"). PASSED. Rule: a chunk keeps
  its size; free bytes per chunk after the Polish set 92 to 1,496. 264 abbreviations
  expanded, 6 left (no room or the button is narrow).
- Level 5: with level-5 shapes from the coarse graph the factory 44% share fits; 69 routes,
  3,988 shapes in 4 records, fullest parcel (5,4) needs offset word 27,694 of 65,535. Route
  Wrocław → Gdańsk 488 km, 4:58, guidance starts, the route draws at 64 km on the S5.
  Level 5 itself draws no roads in the emulator, same as before this change.
- Lists with Polish letters: `[build] list_letters = true` writes ADDRE/INTER/POINT/ICODE
  names with the map-font slots; keys stay ASCII. Emulator: typing WROCLAW lists WROCŁAW,
  WROCŁAWICE, NOWA WIEŚ WROCŁAWSKA; streets WŁADYSŁAWA ŚLEBODZIŃSKIEGO, LEGNICKA (WROCŁAW);
  GDAŃSK (WOJ. POMORSKIE). PASSED.
- Trap: the Polish UI uses the Italian slot, so the Italian frame of the area tree showed
  BRESLAVIA and the country list POLONIA. The Polish profile now leaves Italian out of
  `[addr.tree] languages`; after an icode rebuild, `icode_names.py set --lang 7` with
  `countries-pl.tsv` must run again (the build does not do it yet).
- Names sections: the coarse step drops 3,225 card labels inside Poland before numbering
  route labels; the background step stones only 2. Map: ŁAGIEWNICKA, ŁACIŃSKA; at 64 km
  WROCŁAW, WŁOCŁAWEK.
- Addr memory: house points no longer kept in the country step, 13.9 → 12.5 GB (peak RSS
  about 12.0 GiB). Still needs the swap file; per-voivodeship split not done.
- Left: "Centro città" (street field) and "Elenco" (List button) untranslated; level 1–2
  factory POI labels without Polish letters (KOSCIOL SW. KRZYSZTOFA); country names without
  slots (SLOWACJA).

## Addendum 2026-12-20 (2): what the full set left

Owner: "To dokończ niezrobione". Fork osm2clarion `map-icons` 1fe6dee, c8c767a, e3a7327.

- Polish UI: the last 149 strings that still showed Italian in the slot are translated
  (1,764 rows), among them "Centro città" → "Centrum" (street field) and "Elenco" → "Lista";
  "City"/"Country" rows that said "Miast"/"Stan" now say "Miasto"/"Kraj". Every chunk keeps
  its size (free bytes 80 to 1,476). Emulator: PASSED (Nowy adres shows Kraj POLSKA,
  Ulica Centrum; keyboard button Lista).
- Country names: `[addr.tree] countries = { 7 = { ISO = name } }` renames the Italian frame's
  country rows in ICODE001 and ICADM021 when the tree is rebuilt, with the map-font slots
  (SŁOWACJA, WĘGRY, WŁOCHY, ŁOTWA). The separate icode_names.py pass is no longer needed;
  it had also missed ICADM021, which still said POLONIA.
  Trap: first try let the country list grow by 6 halfwords; Change Country then showed
  "Brak danych dla tego miejsca" and hung (another country's files point into the frame by
  offset). With the list kept at its length (last row takes the slack) the list shows the
  Polish names. PASSED. The list sorts Ł after W (slot byte 0xA3).
- Level 1–2 labels: `rd_build.py --drop-names` (build passes it with background names)
  leaves the 2011 card's place, water and POI labels inside Poland out of the level-1/2
  records it writes roads into: 128,683 labels over the four cells. Map at 1/16 and 1/8 mi
  in Wrocław: only OSM labels (ŁAGIEWNICKA, ZŁOTOSTOCKA, the Żabka frogs, BP/Shell badges).
  Parcels with no road keep the card's labels (none seen).
- Addr memory by voivodeship: tried (the house rows of one voivodeship at a time, owners of
  every link from a first pass). Peak about 12.0 GB instead of 12.9 GB and 246 of 433,892
  streets get other ranges (border links, order of joins). Not kept: the bulk is the road
  link index and its whole-link cache, which every voivodeship shares; the reading of the
  addresses alone peaks near 10 GB. A real cut needs those structures slimmed.
