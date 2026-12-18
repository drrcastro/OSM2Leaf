# Map POI icons (green grid)

63 own drawings for the map POI icon records of `Navi.exe`
(EU 2011 card, build A): white Bootstrap Icons 1.13.2 glyph (MIT,
https://icons.getbootstrap.com) on a tile coloured by kind, like road signs,
with a white edge and a cut corner: parking blue (bold P), EV chargers
green, food and fuel orange, shops pink, hotel violet, transport teal,
culture and leisure brown, offices grey, bank green, info blue.
`NNN.png` replaces record `NNN` of `tools/navi_icons.py CARD.img list`
(the 22x24 set 171–232, drawn 24 x 22; 188 is the NISSAN logo and stays;
and the EV charger icons 321–328, 42 x 42 and 32 x 32: ev-station-fill and plug-fill).

```bash
python3 tools/navi_icons.py CARD.img replace skins/green-grid/map-icons --write
```

The tool refuses a picture whose size does not match its record. Another
card build may number its records differently: check `list` first.

| Records | Glyph | Records | Glyph |
| --- | --- | --- | --- |
| 171 | circle-fill (dot) | 202–203 | bank |
| 172–173 | flag-fill (golf) | 204–205 | P (parking) |
| 174–175 | airplane-fill | 206–207 | P (garage) |
| 176–177 | water (ferry) | 208–209 | shield-fill |
| 178–179 | life-preserver (marina) | 210–211 | P |
| 180–181 | building-fill | 212–213 | train-front-fill |
| 182–183 | book-fill | 214–215 | shop |
| 184–185 | tree-fill | 216–217 | P (P+R) |
| 186–187 | key-fill (car rental) | 218–219 | bank2 (court) |
| 189–190 | ticket-perforated-fill | 220–221 | cup-hot-fill |
| 191 | fork-knife | 222–223 | piggy-bank-fill |
| 192–193 | fuel-pump-fill | 224 | cart-fill |
| 200–201 | briefcase-fill | 225–226 | bag-fill |
| 227–228 | moon-stars-fill (hotel) | 229–230 | info-lg |
| 231–232 | mortarboard-fill | | |

The meaning of some factory glyphs is a guess from the picture (the
factory set has no names).
