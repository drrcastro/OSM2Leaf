# Tools

Standard-library Python 3.10+ utilities retained for the **Clarion QY8xxx**
research fork (2018 Nissan Leaf ZE1 / late AZE0, ARM Renesas R-Car, Windows CE,
64 MiB NOR flash, `X08-03-00` / `CLA-NAVI06-01`).

## Research governance

| Tool | Purpose |
| --- | --- |
| `board.py` | Safe single-splice editor and integrity checker for `TODO.md` and `docs/research/claims.md` |
| `claims_check.py` | Validates the claims ledger (duplicates, unregistered claims, evidence paths, selftest counts) |
| `todo_check.py` | Lints `TODO.md` structure, required fields, claim ranges, and dependencies (`Q`/`H`/`M` streams) |
| `exp_check.py` | Checks experiment record structure against `docs/experiments/TEMPLATE.md` |
| `selftest.py` | Discovers and runs builtin and `--selftest` tool suites |
| `gate.py` | Standing gate running `selftest`, `claims_check`, `todo_check`, and `board_check` with one PASS/FAIL/SKIP policy |

## Windows CE ROM, registry, and compression

> **Note:** These tools originated in the ZE0/QY7 (SH-4A) codebase and are
> baseline helpers to be adapted for QY8 ARM (Renesas R-Car) Windows CE XIP
> images once dumps are available (task `Q1.2`).

| Tool | Purpose |
| --- | --- |
| `cerom.py` | Windows CE ROM image (`ECEC`/`ROMHDR`, module TOC, sections, exports, `FILESentry`) reader |
| `ce_rom_parse.py` | Legacy CE ROM segment parser wrapper |
| `ce_module.py` | CE module section and import helper |
| `cehive.py` | Windows CE registry hive parser |
| `ce_drivers.py` | Built-in driver and `Init` launch table extractor from CE hives |
| `cecompress.py` | Windows CE ROM section compression/decompression codec helpers |
| `ce_lzx.py` | Pure-Python Windows CE ROM LZX decompressor (`ceDecompressROM` / `5b 80 80 8d` framing) |
| `ce_strfind.py` | String search across uncompressed and compressed CE ROM sections |
| `qy8_nor.py` | Clarion QY8 64 MiB NOR parser (`PROD` model, region map, `MTLD`/`MTCP` LZ4 NK2 reconstruction, `decompress-check`, `hives`, `strings`) |
| `qy8_sd.py` | Clarion QY8 SD card image inspector (MBR, pre-partition `G3...` XIP, FAT32+LFN census, `DB_INFO.TXT`, tile headers) |

## Clarion containers, grid, and utilities

| Tool | Purpose |
| --- | --- |
| `cmpind.py` | CLI to inspect, extract, and verify `REFER001/*.cmp` + `.ind` pairs |
| `cmpind_codec.py` | Multi-chunk zlib stream reader/writer library for `.cmp`/`.ind` |
| `cmpind_writer.py` | Rebuilds `.cmp`/`.ind` containers preserving unchanged chunks |
| `drstr.py` | Parser for the headerless `DRSTR001.DAT` directory index |
| `mesh_grid.py` | Clarion `BxxRyyR.DAT` tile bounding-box and grid utilities |
| `hashutil.py` | SHA-256 and hashing helpers |
| `zlibinfo.py` | Reports Python/zlib runtime (stock zlib vs zlib-ng) for byte-identical claims |

## Quick check

```bash
python3 tools/gate.py
```
