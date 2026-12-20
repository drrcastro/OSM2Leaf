# Leaf top view as the map car mark

176 pictures that replace the car position arrow in CE ROM image A (EXP H157):
the 2D map mark (95 x 95, 64 headings x 2 shades, ROM pictures 317..444) and the
3D view mark (95 x 56, 24 headings x 2 shades, ROM pictures 269..316). `NNN.png`
replaces picture `NNN` of `tools/rom_png.py CARD list`.

```bash
python3 tools/rom_png.py CARD.img replace skins/green-grid/car-leaf --write
```

The drawing is this project's own (a green Nissan Leaf seen from above: rounded nose,
long headlamps, mirrors, dark glass, red tail lamps; GPL-3.0-or-later). Each file keeps
the factory arrow's anchor (the car's front at the position, the body 21 px behind it,
heading = index x 5.625 degrees from south for 2D, x 15 degrees from north for 3D,
the 3D view squashed to 0.58 with a dark side) and is packed with colour steps of
32/48/64 so it fits the room of the arrow it replaces (both ROM copies and SUM4 are
rewritten, no address moves).

`src/gen2.py CARD OUTDIR` makes them again (needs Pillow; `LEAF_COLOUR=blue` gives the
light blue set of `../car-leaf-blue`); run it on a card whose car
arrows are still the factory ones (or the green ones of `rom_png.py green`): the room of
a picture is measured from what is there.

Only checked as pictures and by a boot of the patched card in leaf-hu-emulator: the
emulator does not draw the car mark on the map screens.
