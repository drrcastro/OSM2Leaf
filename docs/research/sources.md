# Research Sources

External community repositories and references used by this QY8 research fork.

## OCW Community Projects (QY8 / Nissan Leaf)

| Project | Role |
| --- | --- |
| [alexpalyan/leaf-hu-emulator](https://github.com/alexpalyan/leaf-hu-emulator) | QEMU fork emulating Clarion QY8 (ARM Renesas R-Car, `clarion-qy8`) and QY7 (`clarion-qy7`) head units; authoritative reference for `units.md` and `clarion-qy8.md`. |
| [albertbm/osm2clarion](https://github.com/albertbm/osm2clarion) | OpenStreetMap-to-Clarion map builder for QY8 (`X08-03-00`) and QY7 (`X08-02-00`); authoritative reference for `docs/FORMAT.md`, `GEOMETRY.md`, and card build steps. |
| [developerfromjokela/leafsdtools](https://github.com/developerfromjokela/leafsdtools) | SD-card toolbox for QY8xxx / QY7xxx: `Read NAND` (64 MiB NOR on QY8), `SRAM`, `VFlash`, `CONF BACKUP`, `UNDO RESET`, `DISABLE IMMO`. |
| [developerfromjokela/leafsdtools_companion](https://github.com/developerfromjokela/leafsdtools_companion) | Companion desktop utility for flashing LeafSDTools images and managing card backups. |
| [LeafSDTools SD Card Compatibility Table](https://github.com/developerfromjokela/leafsdtools/wiki/SD-Card-Compatibility-table) | User-reported SD cards known to boot LeafSDTools in Clarion head units. |
| [KIWI-W v1.22 Format Specification (Archive.org)](https://web.archive.org/web/20060613191010/https://kiwi-w.mapmaster.co.jp/documents_eng.html) | Historical ISO physical storage specification (May 2000) underlying Clarion navigation card structures (2048 B sectors with 256 B logical sub-sectors, 2-byte word displacements, distribution headers, routing and drawing parameter frames). |

## Upstream Lineage

- `OSM2Leaf` (upstream ZE0/QY7 SH-4A research repository) — retained in this
  fork's Git history prior to the QY8 reset commit.
