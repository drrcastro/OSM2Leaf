# OSM2Leaf

OpenStreetMap map compiler research for the **Nissan Leaf ZE0 (2011–2012)**
navigation unit.

> **Status: development stopped (2026-11-25).** The OSM map generator that
> lived here was removed. [osm2clarion](https://github.com/albertbm/osm2clarion)
> builds OSM maps for Clarion QY7/QY8 units (including the 2011 QY7 format)
> and is where map generation continues. What stays here is the knowledge
> around the 2011 Leaf unit: format and firmware notes, the decompiled unit
> side, and the scripts that build and patch SD card images.
>
> **Emulator removed (2026-12-08).** The QEMU `-M ze0` patches and their tools
> were removed too. Emulation continues in
> [leaf-hu-emulator](https://github.com/neutrinus/leaf-hu-emulator) (fork of
> [alexpalyan/leaf-hu-emulator](https://github.com/alexpalyan/leaf-hu-emulator),
> machine `clarion-qy7`); see [`docs/emulator/README.md`](docs/emulator/README.md).
> Map work continues in the fork
> [neutrinus/osm2clarion](https://github.com/neutrinus/osm2clarion).

What is still here:

- `docs/format/`, `docs/firmware/`, `docs/hardware/`: card format, firmware
  and unit findings (region and map-code checks, SD lock, EU card on a US unit).
- `firmware/unit-flash/`, `tools/unitflash_anon.py`: a unit flash image with
  no data of a real unit, for the emulator.
- Image scripts: `mkcard.py`, `imgpatch.py`, `card_mapcode.py`,
  `ze0_consent.py`, `audio_transplant.py`, `cmpind_writer.py`.
- `docs/experiments/` and `docs/research/claims.md`: the record of what was measured.
- Own skin and boot animation for the unit:
  [`docs/hardware/custom-skin-and-boot-animation.md`](docs/hardware/custom-skin-and-boot-animation.md)
  (`tools/skin_recolour.py`, `tools/opng.py`, `skins/green-grid/`).

The sections below describe the original goal and the findings as of the
research phase.

## Target hardware

| Item | Value |
| --- | --- |
| Car | Nissan Leaf ZE0, model years 2011–2012 (US and EU) |
| Head unit | Clarion/Hitachi `CLA-NAVI05-01` |
| OS | Windows CE 5.0 |
| CPU | Hitachi SH-4 (SH775x class, `CETUS_SH4` board support) |
| Map medium | SD card, FAT32, volume label like `QSD-309-101` |
| Factory format | `FORMAT VERSION X08-02-00` |

The primary research sample is the EU 2011 image
`LEAF_2011-2012_QSD-309-101_navi158_eu.img` because it matches the ZE0
generation. The project owner's car is a **US 2011 Leaf**; the US SD dump will
be the ground truth for market-specific layout and version checks.

## Scope

Target data coverage, in priority order:

1. **Dolnośląskie voivodeship** — fully detailed (all roads, addresses,
   names, POIs as far as the format permits).
2. **All of Poland** — complete road network.
3. **Europe** — rough motorway/trunk network for cross-border routing.

Roads and routing come first. Addresses, POIs and names are investigated as
the format allows.

## Verified findings

These are facts checked against the EU 2011 image, not guesses. Details and
offsets live in [`docs/format/`](docs/format/).

- **Image layout.** The `.img` is a raw 8,057,257,984-byte SD card image with
  an MBR. Exactly one partition: type `0x0b` (FAT32), start sector `204802`
  (byte offset `0x06400400`, 104,858,624), 14,745,600 sectors
  (7,549,747,200 bytes), label `QSD-309-101`.
- **Filesystem contents.** 480 files / 39 directories, 5,173,965,667 bytes.
  Top level: `MMAIN001.DAT`, `DRSTR001.DAT`, `CMP.LST`, `MAPAL001/`,
  `REFER001/`, `REFER002/`, `RDSTM001/`, `BICON001/`, `OPNG/`, `SPEECH/`,
  `TMC/`, `VER_INFO/`.
- **Version file.** `VER_INFO/HDD_INFO.TXT` contains `QSD-302-100`,
  `QSD-309-101`, `02-110100-00`, `SDC08-EVEUR`, `11-05`, `470323501005`.
  The same 72-byte block appears byte-identically at image offset `0x06000000`.
- **Firmware version string.** `\x82FX210ECNI.158` starts at `0x00200014`; the
  digits `158` start at `0x0020001f`.
- **Common file header.** Most map files start with a 512-byte header of
  UTF-16**BE** strings: `CLARION`, `HITACHI`, `CLA-NAVI05-01`,
  `FORMAT VERSION X08-02-00`, `DATA VERSION 11/06/27/01`, `V05.00.00`,
  followed by a binary block at `0x180`.
- **`REFER001/*.cmp` + `.ind`.** The compressed address/POI containers are
  fully decoded. `.ind` is a little-endian index:
  `u32 uncompressed_size, u32 compressed_size, u32 chunk_count,
  u32 chunk_size (0x10000), u32 chunk_offset[chunk_count]`.
  Each chunk is an independent zlib stream inside `.cmp`.
  **All 194 `.ind`/`.cmp` pairs in the EU 2011 image decode with exactly the
  declared uncompressed size.**
- **`MAPAL001/` map tiles.** 45 files named `BxxRyyR.DAT` plus `LEV3456R.DAT`.
  The grid is decoded: `B`/`R` are hexadecimal, `lat_min = int(B,16)*2/3`,
  `lon_max = 108-int(R,16)`, cell 5.333° × 8°. Each tile has the common
  header, descriptor tables at `0x1ac`/`0x2ac`, and many small independent
  zlib streams addressed by `(lat, lon, section)` keys.
- **Coordinates.** `COORD001` stores 33 region bounding boxes at `0x1010`
  (14-byte BE records); `lat = (x-32768)/192`, `lon = (y-52742)/128`
  (~0.03° rms). The same grid underlies the tile names and stream keys.
- **POI/address coordinates.** `ADDRE` and `POINT` records carry a 4-byte
  lat/lon id using the same formula. POINT and ADDRE share ids, so the POI →
  address link is partially solved. `COORD001` entry *i* is the bbox of
  `ADDRE(i).DAT`.
- **`DRSTR001.DAT`.** The only manifest: no header, root node `/` at `0x0000`,
  40 name-first 40-byte node records, then 32-byte directory entries (13-byte
  name + metadata, logical size at `+0x1c`). Each node's listing matches its
  own directory; see [`docs/format/drstr.md`](docs/format/drstr.md).
- **Firmware is an uncompressed Clarion wrapper around a WinCE ROM image.**
  The 100 MB before the FAT partition contains Clarion boot sectors and a
  firmware container at `0x00200000` (`82FX210ECNI.158`, `SUM4`,
  `470-2824-34`, `NKOK`, `ECEC`). There are **no PE files**; the payload is
  SH-4/WinCE ROM code (capstone decodes it cleanly). The image is a standard
  Windows CE ROM: build A starts at `0x00200200`, with `ROMHDR` at file
  `0x01951b78`, 149 modules and 1 file. `tools/cerom.py` recovers the
  TOC, module names and section records; see
  [`docs/format/cerom.md`](docs/format/cerom.md). The `\CMP.LST` opener is
  **not** located: the old `0xc438a4` pointer was retracted (C-330).
- **Post-partition tail.** The last 402,652,160 bytes are not part of the FAT
  partition. They contain a TFAT16 volume at `0x1C8400400` and `0xff` padding;
  the rest is unexplained.

## Repository layout

```
README.md                  this overview and documentation index
AGENTS.md                  working rules for contributors and AI agents
TODO.md                    backlog and open tasks
LICENSE                    GPL-3.0
docs/format/               current knowledge: on-disk formats
docs/experiments/          append-only experiment records
docs/research/             claims, sources, comparisons, open questions
tools/                     small standard-library Python analysis tools
profiles/                  user-selectable build profiles (JSON)
archive/                   git-ignored vendor images and extracts
```

## Tools

All tools are read-only unless an explicit output path is given.

```bash
# Show MBR partition layout of a raw SD image
python3 tools/leafimg.py info /path/to/leaf2011.img

# Dump the common 512-byte map-file header
python3 tools/leafimg.py header REFER001/COORD001.DAT.cmp

# Inspect one .ind index
python3 tools/cmpind.py info REFER001/ADDRE001.DAT.ind

# Decompress a .cmp using its .ind
python3 tools/cmpind.py extract REFER001/ADDRE001.DAT.cmp \
    -o /tmp/ADDRE001.DAT

# Verify every .cmp/.ind pair in a directory
python3 tools/cmpind.py verify REFER001

# Parse DRSTR001.DAT as a directory tree
python3 tools/drstr.py parse DRSTR001.DAT

# L1 whole-card validator (root or raw image)
python3 tools/cardcheck.py --root /path/to/root
python3 tools/cardcheck.py --image /path/to/leaf2011.img

# L2 semantic and golden checks
python3 tools/l2check.py --root /path/to/root

# One cross-year verifier (auto-detects 2011/2014/2016; rejects QY8x 2019)
python3 tools/verify.py --image /path/to/leaf2011.img
python3 tools/verify.py --root /path/to/root
```

## Documentation

- [SD card and image layout](docs/format/sd-card-layout.md)
- [Common 512-byte file header](docs/format/file-header.md)
- [`.cmp` / `.ind` compressed containers](docs/format/cmp-ind.md)
- [`DRSTR001.DAT` directory index](docs/format/drstr.md)
- [`MAPAL001` map tiles](docs/format/map-tiles.md)
- [`RDSTM001` / `LCTBL001` road data](docs/format/rdstm.md)
- [`COORD001`, `ZCODE*`, `ICODE001`](docs/format/coord-zcode-icode.md)
- [`REFER001` / `REFER002` families](docs/format/refer.md)
- [Asset containers (`BICON`, `OPNG`, `SPEECH`)](docs/format/assets.md)
- [Validation, checksums and map code](docs/format/validation.md)
- [Firmware and pre-partition area](docs/format/firmware.md)
- [Embedded Windows CE ROM (`ECEC`/`ROMHDR`/TOC)](docs/format/cerom.md)
- [Research sources and external links](docs/research/sources.md)
- [Claims and evidence ledger](docs/research/claims.md) — **start here when
  checking whether something is a fact or a hypothesis**
- [Experiment log](docs/experiments/README.md) — append-only record of what
  was tried, with commands and raw results
- [Roadmap and confidence gates](docs/research/roadmap.md)
- [Reader coverage: every file type vs its firmware reader](docs/research/reader-coverage.md)
- [US unit in Europe: region gates](docs/research/us-eu-region.md)
- [**How-to: EU map card on a US 2011–2012 Leaf** (works in a car)](docs/hardware/eu-card-on-us-unit.md)
- [Map image lineage 2011 → 2019](docs/research/image-versions.md)
- [OSM data pipeline](docs/research/osm-pipeline.md)
- [Intermediate map format (IMF v1)](docs/research/intermediate-format.md)
- [Data coverage: factory map vs OSM](docs/research/data-coverage.md)
- [Build profiles: user-selectable maps](docs/research/build-profiles.md)
- [Minimal-change experiment](docs/research/minimal-change.md)
- [SD card lock/unlock tool on a Raspberry Pi Pico](docs/hardware/sd-blocker-pico.md)
- [Feedback loop and emulation options](docs/research/feedback-loop.md)
- [L3: running the original readers under Ghidra](docs/research/l3-ghidra.md)
- [Full-system emulation vs. L3 (SoC map, QEMU boot probe)](docs/research/full-system-emulation.md)
- [Open questions](docs/research/open-questions.md)
- [Data handling and licensing](docs/legal.md)

## External sources

Community and reference material used by this research:

- **osm2clarion** — prior reverse-engineering work on the Clarion map format:
  <https://github.com/albertbm/osm2clarion>
- **LeafSDTools** — community tooling for Leaf map SD cards:
  <https://github.com/developerfromjokela/leafsdtools>
- **LeafSDTools wiki — Updating Map Data**:
  <https://github.com/developerfromjokela/leafsdtools/wiki/Updating-Map-Data>
- **Map image mirror (`files.viaaq.eu`)**:
  - <https://files.viaaq.eu/maps/>
  - <https://files.viaaq.eu/sd-images/>
- **OpenStreetMap** — data source and tagging reference:
  <https://www.openstreetmap.org>
- **ODbL 1.0** — license for OSM-derived data:
  <https://opendatacommons.org/licenses/odbl/1-0/>
- **GNU GPL-3.0** — license for this project's code:
  <https://www.gnu.org/licenses/gpl-3.0.html>

Additional sources, including forum threads, issue trackers and any prior
reverse-engineering work, are collected in
[`docs/research/sources.md`](docs/research/sources.md).

## Data handling and licensing

- **Code:** GPL-3.0-or-later. See [`LICENSE`](LICENSE).
- **OSM-derived data:** ODbL-1.0, with attribution to OpenStreetMap
  contributors.
- **Vendor data:** original Nissan/Clarion/Hitachi images and extracted files
  are **not** distributed with this repository. They live in the git-ignored
  `archive/` directory or outside the repo. Only scripts, documentation,
  hashes and small analysis notes are committed.
- Reverse engineering is done for interoperability and research. Do not
  redistribute proprietary map data.

See [`docs/legal.md`](docs/legal.md) for the full policy.

## Safety

- Always back up the original SD card before touching it, and verify the
  backup hash.
- Test only on a spare SD card.
- A rejected or malformed map can leave the navigation unit unable to boot its
  map application. Treat every write to a card as potentially destructive.
- Nothing in this repository is warranted to work in a car.

## Roadmap

1. Finish the format description: tile grid, `MMAIN001.DAT`, `RDSTM001`,
  `LDTBL`/lookup tables, address/POI record layouts.
2. Decode the firmware container enough to inspect `Navi.exe` and confirm the
  reader/decompressor logic, especially `HCXCmpLib`.
3. Obtain and compare the US 2011 SD dump; document market differences.
4. Build a minimal offline toolchain: read maps → export to an intermediate
  format → regenerate byte-identical containers for unchanged tiles.
5. Only then attempt a synthetic tile and a first on-car test with a spare SD.
