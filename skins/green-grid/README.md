# Green grid skin (ZE0 player skin, slot 001)

411 replacement images for `\SystemSD2\SkinChange\001\substance.skn` of the
EU 2011 card (factory file SHA-256 `69e101c6…8621`): the 800 x 480 background
(a green perspective grid with a `READY.` prompt and a small
`PASSENGER SEAT EJECTOR: ARMED` caption), cut-corner buttons for the
MENU screen and the list screens, single-colour MENU icons, scroll buttons,
the BACK button, the title line, the pop-up message boxes, the map ZOOM buttons, the charging-station list icons, the Zero Emission MENU icons and the Energy Information gauges. A file
`NNNN.png` replaces image number `NNNN` (`skin_recolour.py --list`).

```bash
python3 tools/skin_recolour.py CARD.img --save-skn factory.skn      # keep the factory skin
python3 tools/skin_recolour.py CARD.img --from-skn factory.skn --perm green --replace skins/green-grid --write
```

`--perm green` turns the remaining blue factory images green and keeps
orange (selected rows, the country name) orange. Text colours are
not images and stay as they are. The selected state of list rows and
buttons is a pale yellow fill (`#fff3a0`) inside the yellow frame, because
the fixed selected text colour (dark orange with a shadow) was hard to read
on the dark green fill. Tested in the emulator only (EXP H152).

## Boot animation

`boot/OIXXEVNI.001` is a 35-frame systemd-style boot log (cyberpunk service
names, the car's plate D0 GAJU at the top, a 30 kWh battery line, the armed
seat ejector); `boot/frames/f00.png` .. `f34.png` are its frames
(400 ms, 33 x 70 ms, 2290 ms). It played in the emulator (EXP H153).

```bash
python3 tools/opng.py card CARD.img --save factory-anim.001                    # keep the factory animation
python3 tools/opng.py card CARD.img --write skins/green-grid/boot/OIXXEVNI.001
```

To change a frame, edit the PNG and rebuild:
`python3 tools/opng.py build --like factory-anim.001 --frames skins/green-grid/boot/frames -o mine.001`
(the result is byte-identical to `boot/OIXXEVNI.001` when no frame changed).

The drawings are this project's own (GPL-3.0-or-later). The icon shapes are
from Bootstrap Icons 1.13.2 (MIT, https://icons.getbootstrap.com). No factory
image is in this folder: sizes and image numbers are the only things taken
from the factory file.

## Map icons and arrows

The map POI icons and the car / lane arrows are not in the skin file. Turn
them green with `tools/navi_icons.py CARD.img green --write` and
`tools/rom_png.py CARD.img green --write` (EXP H154, how-to:
`docs/hardware/custom-skin-and-boot-animation.md` section 3).
