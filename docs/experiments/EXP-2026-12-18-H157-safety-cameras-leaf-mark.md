# EXP-2026-12-18-H157: safety cameras from OSM on the Poland card, a Leaf as the car mark

## Question

1. Does the EU 2011 card (QY7) know safety cameras, and can osm2clarion's camera
   writer (made for QY8 cards) put OSM cameras on our Poland area card so the unit
   draws them?
2. Can the map car arrow be replaced by a top view of a Leaf without moving anything
   in ROM image A?

## Hypothesis

The unit has Settings > Navigation > Safety Guide Settings > Safety Camera Warning
Settings (Icon on Map, Warning, Only on Calculated Route), so the camera layer exists.
If the factory tiles carry layer-25 `0x0050` points with the 10-word record of
`clarion_bg.camera_service_record`, our points in the same form are drawn.

## Inputs

- EU 2011 card tiles as copied by the `factory` step (47 tiles), the Poland work dir
  of osm2clarion `area` build (fork main 2c8341e lineage), `poland.osm.pbf`
  (2.4 GB, 2026-11-24).
- Test card: the Poland card with the green grid skin and Polish UI (EXP H152, H155).
- neutrinus/leaf-hu-emulator with SSI audio (PR #2).

## Method

1. Count layer-25 point types in every level-1/2 background record of the factory
   tiles through `bg_osm.tile_parcels` (format x08-02, x base 1024).
2. `extract_cameras.py poland.osm.pbf cameras.json --bbox 14.0,48.9,24.2,54.9`
   (two passes: relations, then only the nodes they need).
3. `camera_write.py cameras.json MAPAL001 OUT --format x08-02`, tiles written with
   `fatwrite.py` + `drstr_refresh.py`.
4. Emulator: boot at 51.083185,17.044811, drive west along al. Armii Krajowej
   (GPX from `roads.json`) at 30 km/h with screenshots at 300..1350 m.
5. Leaf mark: own drawing rendered per heading, packed to fit the room of each
   arrow, `rom_png.py CARD replace skins/green-grid/car-leaf --write`; boot.

Controls: the same lat/lon preview before and after the tile change (both blank, so
that preview is no test); the drive on the card with the cameras of one voivodeship
and then of all Poland.

## Observations

- Factory EU 2011: 38,112 layer-25 points of type `0x0050`, each with a 10-word
  record `0000 dir ffff 0001 c000 0004 w6 0000 id_hi id_lo` (e.g. Canary Islands:
  dir 0x40, w6 0x00a9 = 50 km/h), none in the four Poland tiles. Layer-25 points are
  ordered by the type's low byte (0x0c, ..., 0x50, 0x76, ..., 0xff).
- The first `camera_write.py` run placed 0 of 175 Lower Silesian cameras: its parcel
  search ignored the QY7 directory x base (London directory x = 65432).
- The old extract kept every node: killed for lack of memory on Poland. Two passes:
  1,920 cameras (1,670 with a direction, 1,389 with a speed), all placed at levels 1
  and 2 in four tiles; 531 took their road's speed (450 posted, 81 class default).
- Emulator, al. Armii Krajowej / Ślężna (red-light camera, relation 15817567): the
  red camera icon is drawn at the junction, a 50 km/h sign shows at the right edge,
  the map of the tile draws as before; a 1.9 s sound was played as the car passed
  (not identified). Same with all 1,920 cameras.
- Leaf mark: 176 pictures, 128 with colour step 32, 38 with 48, 10 with 64; all fit;
  the card boots with both ROM copies and SUM4 rewritten. The emulator does not draw
  the car mark on map screens (as in EXP H154), so the mark is checked only as
  pictures.

## Interpretation

The QY7 unit reads safety cameras from the same tile records as QY8; osm2clarion now
writes them on area builds (`[build] cameras`, fork main 10ae4d9; upstream branches
`pr-camera-memory`, `pr-area-cameras`). Open: the warning sound and "Only on
Calculated Route" in a car, camera types other than speed (red-light, average speed
sections use type 0), and the Leaf mark on a real screen.
