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

## Local Verification Status

- 64 MiB NOR layout table: **pending `Q1.1`**.
- ARM XIP module & hive inventory: **pending `Q1.2`**.
- 2018 ZE1 stock SD card census: **pending `Q2.1`**.
- BT DUN / telematics / traffic modules: **pending `Q3.1`**.
