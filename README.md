# OSM2Leaf (Clarion QY8 Edition)

Research repository dedicated to the **Clarion QY8xxx** navigation head unit
fitted to the **2018 Nissan Leaf (ZE1)** (and related late AZE0 / e-NV200 QY8
units).

Unlike the original upstream ZE0/QY7 (SH-4A, `X08-02-00`) project, this fork
targets the **QY8** platform: **ARM (Renesas R-Car)** running Windows CE from a
**64 MiB NOR flash**, with `X08-03-00` / `CLA-NAVI06-01` map cards.

## Goals

| Area | Objective | Task stream |
| --- | --- | --- |
| Dumps & emulation | Obtain full read-only backups from a 2018 Leaf ZE1 and boot them in `leaf-hu-emulator` | `Q0` |
| Firmware RE | Map the 64 MiB NOR layout, adapt WinCE ROM tools for ARM, inventory modules and hives | `Q1` |
| Updated maps | Validate and build `X08-03-00` OpenStreetMap cards with `osm2clarion` | `Q2` |
| Live traffic (BT DUN) | Reverse-engineer telematics/BT DUN/traffic protocols and prototype a live traffic bridge | `Q3` |
| Enhancements | Explore safe UI, warning, and configuration improvements | `Q4` |

## OCW Community Ecosystem

This repository builds on and interoperates with the open community tools:

- **[alexpalyan/leaf-hu-emulator](https://github.com/alexpalyan/leaf-hu-emulator)** — QEMU fork providing full-system emulation (`qemu-system-arm -M clarion-qy8`) for Clarion QY8 units.
- **[albertbm/osm2clarion](https://github.com/albertbm/osm2clarion)** — OpenStreetMap map builder targeting Clarion QY8 (`X08-03-00`) and QY7 (`X08-02-00`) head units.
- **[developerfromjokela/leafsdtools](https://github.com/developerfromjokela/leafsdtools)** — SD-card toolbox for backing up QY8 NOR flash (`Read NAND`), `SRAM`, `VFlash`, and `CONF` items without hardware modification.

## Getting Started

1. **Back up your unit first:** follow
   [docs/hardware/qy8-dumping-guide.md](docs/hardware/qy8-dumping-guide.md)
   to image the stock map SD card and collect read-only dumps with LeafSDTools.
2. **Understand the platform baseline:** read
   [docs/hardware/qy8-architecture.md](docs/hardware/qy8-architecture.md)
   for hardware and card-format notes from OCW community documentation.
3. **Check open tasks:** see [TODO.md](TODO.md) and
   [docs/research/claims.md](docs/research/claims.md).
4. **Run the repository checks:**

```bash
python3 tools/gate.py
```

## Safety and Data Policy

- **Never commit vendor data or personal dumps:** NOR/NAND/SRAM/VFlash images,
  `conf_*.txt`, stock SD card images, serial numbers, and SD Card PINs belong in
  git-ignored `archive/` only.
- **Keep original media read-only:** work on copies of card images and keep a
  verified backup before any write operation.
- **Research only:** nothing modifying a vehicle unit is warranted. Always test
  in `leaf-hu-emulator` first.

See [docs/legal.md](docs/legal.md) and [LICENSE](LICENSE) (`GPL-3.0-or-later`).
