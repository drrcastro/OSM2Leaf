# Light blue Leaf as the map car mark

The car mark of `../car-leaf` in the owner's colour, a light blue Leaf (Ocean Blue):
body 80,165,220, roof 58,135,190, dark blue edge and glass, the same 176 ROM pictures
(2D 317..444, 3D 269..316) fitted to the factory arrows' rooms.

```bash
python3 tools/rom_png.py CARD.img replace skins/green-grid/car-leaf-blue --write
```

Made with `LEAF_COLOUR=blue python3 skins/green-grid/car-leaf/src/gen2.py CARD OUTDIR`
on a card whose arrows are still the factory ones. Same drawing and licence as `../car-leaf`.
