# Clarion QY8xxx Hardware & Map Card Baseline

> [!NOTE]
> Everything on this page is compiled from **OCW community documentation**
> (`alexpalyan/leaf-hu-emulator`, `albertbm/osm2clarion`, and
> `developerfromjokela/leafsdtools`) and is considered `OBSERVED` reference data
> until reproduced locally on our own 2018 Leaf ZE1 dump (`Q0.1`–`Q2.1`).

## Known QY8 Models & Firmware Builds

Source: `alexpalyan/leaf-hu-emulator` (`docs/clarion/units.md`).

| QY model | Vehicle | Region | Firmware build | Board / touch |
| --- | --- | --- | --- | --- |
| `QY8202NA` | AZE0 | EUR | `G214ELNI.062` | `G214` (TMA616) |
| `QY8202NC` | AZE0 | EUR | `G214ELNI.066` | `G214` (TMA616) |
| `QY8252NA` | AZE0 | EUR | `G214ELNI.062` | `G214` (TMA616) |
| `QY8252NF` | AZE0 | EUR | `G214ELNI.112` | `G214` (TMA616) |
| `QY8202PB` | e-NV200 | EUR | `G214ELNI.017` | `G214` (TMA616) |
| `QY8600NE` | ZE1 | USA | `G218NNNI.161` | `G218` (TMA460) |
| `QY8602NA` | ZE1 | EUR | `G218ENNI.094` | `G218` (TMA460) |
| `QY8602NB` | ZE1 | EUR | `G218ENNI.120` | `G218` (TMA460) |
| `QY8602NC` | ZE1 | EUR | `G218ENNI.120` | `G218` (TMA460) *(verified locally, C-0021)* |
| `QY8652NB` | ZE1 | EUR | `G218ENNI.120` | `G218` (TMA460) |
| `QY8605NB` | ZE1 | JPN | `G218JNNI.271` | `G218` (TMA460) |

Region follows the market letter in the firmware build: `E` Europe, `N` North
America, `J` Japan.

## Platform Architecture (Community Reference)

Source: `alexpalyan/leaf-hu-emulator` (`docs/clarion/clarion-qy8.md`).

| Subsystem | Observed detail |
| --- | --- |
| CPU / SoC | ARM (Renesas R-Car); emulated via `qemu-system-arm -M clarion-qy8` |
| OS | Windows CE |
| Boot / OS flash | 64 MiB CS0 NOR flash (`cfi.pflash02`), mapped at physical address `0x00000000` |
| Display | 800 × 480, dot clock modeled at 33.33 MHz, 2DG graphics block, GIC SPI 31 |
| Serial peripherals | `SCIF1` display panel MCU · `SCIF2` u-blox GNSS · `SCIF3` guest console · `SCIF4` companion MCU |
| I2C buses | `I2C0`..`I2C2` (tuner DSP stub at `I2C0` `0x1c`) |
| Vehicle / TCU | CAN bus with TCU `ID_INFO`, `ReadTcuState`, GSM/service flags |
| Motion sensors | `clarion-motion-sensors` (`0xffc5a000` gyro-A / `0xffc5b000` SPDPLS-B, GIC SPI 109 / IRQ 141) |
| Board selection | Chosen from NK2 firmware header (`G214…` vs `G218…`) |

## Vehicle Configuration (`CONF` Block)

Source: `developerfromjokela/leafsdtools` (`CONF_ITEMS.md`).

- Stored in the `CONF` block of the NOR flash.
- Accessed via `SYS_CNF_read(id, buffer, length)` and
  `SYS_CNF_write(id, buffer, length)` in `SYS_INF.DLL` (`0x88` = 136 items).
- Controls body shape, vehicle type, camera/sonar calibration, steering
  switches, HVAC, TCU / NissanConnect gate, Bluetooth name, audio region/amp,
  IMMO check (item `0x0F`), and empty app slots.
- Always save a `CONF BACKUP` via LeafSDTools before making changes.

## Map SD Card Layout (`X08-03-00` / `CLA-NAVI06-01`)

Source: `albertbm/osm2clarion` (`docs/FORMAT.md`, measured on 2014/2017 EUR
cards; Japanese QY8 cards differ and are not tile-based).

- Single VFAT partition (~13.8 GB on EUR base cards).
- Format declaration: `FORMAT VERSION X08-03-00` (`CLA-NAVI06-01`).
- Key paths:
  - `MAPAL001/` — 52 map tiles + `LEV3456R.DAT` (uncompressed surface).
  - `REFER001/` — 199 `.cmp` + `.ind` pairs (addresses, intersections, POIs,
    postcodes, freeways, `COORD`, `ZIPFR`).
  - `REFER002/ICODE001.DAT` — place-name index.
  - `DRSTR001.DAT` — headerless directory index.
  - `CMP.LST` — NUL-separated list of compressed files.
  - `VER_INFO/DB_INFO.TXT` — version metadata (line 2 must read `0100`).
  - Additional directories: `BICON001`, `DFRMR001`, `HOUSE001`, `MMAIN001.DAT`,
    `OBJCT001`, `OPNG`, `RDSTM001`, `SPEECH`, `TFTBL001`, `TMC`, `XPICT001`.
- Note on `osm2clarion` status for QY8: roads, names, routing, roundabouts,
  speed limits/cameras, addresses, and POIs work; on-screen map version string
  remains an open gap.

## Verified 64 MiB NOR Flash Map (`QY8602NC` / `G218ENNI.120`)

Reproduced with `tools/qy8_nor.py` on the local 64 MiB dump
(`EXP-2026-12-22-Q1.1-nor-layout.md`, `C-0021`–`C-0030`):

| Offset range | Size | Name | Format | Details |
| --- | ---: | --- | --- | --- |
| `0x00000000..0x00040000` | 256 KiB | `IPL` | WinCE XIP (`SUM4`) | `BL16XMNI.004`, part `470-5497-03`, `cpu=0x01c2`, 1 module |
| `0x00040000..0x00048000` | 32 KiB | `PROD` | `PROD` | Model `QY8602NC` at `+0x40` (serial excluded) |
| `0x00048000..0x00060000` | 96 KiB | `PROD2` | `PROD2` | Model `QY8602NC` at `+0x40` (serial excluded) |
| `0x00060000..0x000e0000` | 512 KiB | `LDR2` | WinCE XIP (`SUM4`) | `PS13XXXX.001`, part `470-4110-00`, `cpu=0x01c2`, 1 module |
| `0x000e0000..0x00100000` | 128 KiB | `CONF` | `CONF` | Dual copies with `CMPL` markers at `0x000e11d8`, `0x000e23a4` |
| `0x00100000..0x00120000` | 128 KiB | `VEUP` | `VEUP` | Update flag block |
| `0x00120000..0x00180000` | 384 KiB | `ASLG` | `ASLG` | System log block |
| `0x00180000..0x001c0000` | 256 KiB | `BE14` | `SUM4` | `BE14XXNI.018`, part `485-1822-00` |
| `0x001c0000..0x00ac0000` | 9 MiB | `NK1` | WinCE XIP (`SUM4`) | `G118ENNI.120`, part `470-6259-43`, map `GEURX-30-100-100`, `cpu=0x01c2`, 98 modules, 14 files (`boot.hv`/`default.hv`/`user.hv`) |
| `0x00ac0000..0x02ae0000` | 32.125 MiB | `NK2` | `MTLD`/`MTCP` WinCE XIP | `G218ENNI.120`, part `470-6260-43`, seg0 `MTCP` raw LZ4 (14 chunks → 28,048,896 B) + seg1 raw (20,658,176 B) → 48,707,072 B, `cpu=0x01c2`, 298 modules, 44 files |
| `0x02ae0000..0x02ec3600` | 3.89 MiB | `AD18` | `MTLD`/`MTCP` SH-4A | `AD18XXNI.639`, part `470-6796-05`, seg0 raw SH-4A + seg1 `MTCP` (1 chunk) |
| `0x02ec3600..0x03fb0000` | 16.92 MiB | `ASSETS` | Resources | Non-`0xFF` data ending at `0x03fb0000` |
| `0x03fb0000..0x03fc0000` | 64 KiB | `FREE` | Erased | `0xFF` |
| `0x03fc0000..0x04000000` | 256 KiB | `SMST` | `SMST` | Persistent state store |

### `MTLD` / `MTCP` Container Structure

- Clarion wrapper header is 512 bytes (`+0x00` payload length, `+0x16` build
  string, `+0x30` `SUM4`, `+0x50` part number, `+0x70` `MTLD` + `u32 count` +
  `u32 checksum`, `+0x90 + i*0x20` segment descriptors, `+0x1fc` `NKOK`).
- Each 32-byte `MTLD` entry holds `start_sector`, `num_sectors`, `byte_size`,
  `checksum`, 4-byte magic (`MTCP` or zero for raw), and `dst_offset`.
- `MTCP` headers are 512 bytes (`magic="MTCP"`, `u32 chunk_count`,
  `u32 chunk_size`), followed by 32-byte chunk descriptors (`sectors`, `ulen`,
  `clen`, `checksum`) and raw LZ4 blocks aligned to 512-byte sectors.

## Local Verification Status

- 64 MiB NOR layout table (`Q1.1`): **VERIFIED** (`EXP-2026-12-22-Q1.1-nor-layout.md`, `C-0021`–`C-0030`).
- ARM XIP module & hive inventory (`Q1.2`): **pending**.
- 2018 ZE1 stock SD card census (`Q2.1`): **pending** (card imaging in progress).
- BT DUN / telematics / traffic modules (`Q3.1`): **pending** (modules identified in NK2 by `Q1.1`).
