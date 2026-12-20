# Chain badges for BICON001

Fourteen 32 x 32 badges for Polish chains (EXP H158): Orlen, BP, Shell, Max Burgers,
McDonald's, Burger King, Lidl, Biedronka, Żabka, Dino, Kaufland, IKEA, GreenWay, InPost.
Each one is this project's own drawing (GPL-3.0-or-later): a tile in the chain's colours
with its name in plain letters, or a small picture (a frog, a ladybird). No chain logo is
copied. `src/make.py OUTDIR` draws them again (needs Pillow); pictures are saved as
32-colour palette PNGs so they fit a factory icon's room.

For the Poland card (EXP H158, H159):

```bash
python3 tools/bicon_badges.py write BICON001.DAT OUT.DAT --list skins/green-grid/chain-badges/bicon-pl.txt
python3 tools/imgpatch.py --image CARD.img --file BICON001/BICON001.DAT --from OUT.DAT
python3 tools/landmark_kinds.py patch CARD.img --in-place     # the map draws the fuel range (400-499)
```

The icon points come from the osm2clarion fork (`[build] map_icons`, `[icons]` in
`profiles/poland.toml`, branch `map-icons`); their codes must match `bicon-pl.txt`.

Where the unit draws BICON icons (emulator, EXP H158/H159): on the map for the codes that
Navi.exe fn 0x4c19e0 switches on: 900-1099 (Landmark Icons > Restaurant), 3500-3699
(Hotel), 2000-2099 (Hospital), 3272 (Service Area), and 400-499 (petrol stations, no row
on the Leaf, so only with `landmark_kinds.py`, then always). Fuel and shop chains therefore
sit on fuel codes. InPost is drawn but not placed on the map (Marek: no need to see parcel
lockers all the time). GreenWay chargers come from the charging layer, not from these icons.

Every PNG in BICON001 has an 8-byte header (w, h, kind, code) before it, and the codes
must ascend with the slot; `bicon_badges.py` keeps the headers and checks the order.
Corners are transparent through the tRNS key (255,0,255), as on the factory icons; the
emulator draws that key as magenta (factory icons too).
