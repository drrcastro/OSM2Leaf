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

## Verified Stock Map SD Card Layout (`GEURX-30-106-100` vs `GEURX-30-105-100`)

Reproduced with `tools/qy8_sd.py` (`EXP-2026-12-22-Q2.1-sd-census.md`,
`C-0071`–`C-0079`):

| Property | 2018 Stock (`GEURX-30-106-100`) | 2017 Reference (`GEURX-30-105-100`) |
| --- | --- | --- |
| Raw image size | `16,039,018,496` B (14.94 GiB) | `16,039,018,496` B (14.94 GiB) |
| LBA 1 (`0x200`) | `CLARION ID` shadow MBR (bytes `446..511` match `LBA 0`, `C-0220`/`C-0222`) | `CLARION ID` shadow MBR (lists both `P0` and `P1`, `C-0222`) |
| Pre-partition `NK3` (`0x02000000`) | `G318ENNI.120` (`470-6261-43`, `0x88c864` B, ARM XIP `0x01c2`, 22 modules) | Same (`G318ENNI.120`, 22 modules) |
| MBR Partition 0 (FAT32) | Type `0x0c`, LBA `888833` (`0x1b200200`), 29,855,744 sectors, 64 KiB clusters | Type `0x0c`, LBA `888833` (`0x1b200200`), 29,630,464 sectors, 64 KiB clusters |
| MBR Partition 1 | Type `0x0c`, LBA `30744577` (`0x3aa400200`), 532,480 sectors (`exFAT`, 272.6 MB) | Absent in LBA 0 (present in LBA 1: LBA `30519297`, 757,760 sectors) |
| `VER_INFO/DB_INFO.TXT` | `GEURX-30-106-100` \| `0100` \| `18-04` \| `485365201-004` \| `201800000` | `GEURX-30-105-100` \| `0100` \| `17-33` \| `485342301-033` \| `201700000` |
| Tile header (`B28R070R.DAT`) | `CLARION` / `ZENRIN` / `CLA-NAVI06-01` / `X08-03-00` / `18/02/05/01` | `CLARION` / `ZENRIN` / `CLA-NAVI06-01` / `X08-03-00` / `17/09/01/01` |
| Filesystem census | 102 dirs / 14,830 files / 14,443,884,249 B (13.45 GiB) | 102 dirs / 14,850 files / 14,296,786,697 B (13.31 GiB) |
| `MAPAL001/` | 52 tiles + `LEV3456R.DAT` (5,224,469,248 B) | 52 tiles + `LEV3456R.DAT` (5,162,906,624 B) |
| `REFER001/` | 200 `.cmp` / 200 `.ind` + `ICODE001.DAT` (adds `ZCODE038.DAT.{cmp,ind}`) | 199 `.cmp` / 199 `.ind` + `ICODE001.DAT` |
| `CMP.LST` | 200 entries | 199 entries |
| `DRSTR001.DAT` | 466,248 B, 33 nodes, 14,529 entries | 466,952 B, 33 nodes, 14,551 entries |
| `TFTBL001/` / `RDSTM001/` / `TMC/` | `TFCAT253.DAT` (868.3 MB) / 70.0 MB / `reception.dat` (208 B) | `TFCAT253.DAT` (861.0 MB) / 69.4 MB / `reception.dat` (208 B) |

Notable `NK3` (`G318ENNI.120`) modules include `wininet.dll`, `urlmon.dll`,
`libeay32.dll`, `ssleay32.dll`, `zlib.dll`, `CarPlay.exe`, `AirPlay.dll`, and
`AndroidAuto.exe`.

### LBA 1 (`CLARION ID`) Shadow MBR & Write-Guard

Verified in `EXP-2026-12-23-Q2.2-clarion-id-mbr-fix.md` (`C-0220`–`C-0224`):

- **`NK1:SDHC.dll` `SDHC_ReadSector` (`0xefa298e8..0xefa299a8`):** on sector-0
  reads, the driver reads `LBA 1`, checks `memcmp(LBA1, "CLARION ID", 10) == 0`
  (no checksum; `NK1:commondll.dll` `0x40264b68` likewise checks only
  `"CLARION ID\0"`), caches `FAT32_LBA = u32le(LBA1[0x1c6:0x1ca])` (`[sl, #0x74]`)
  and `TexFAT_LBA = u32le(LBA1[0x1d6:0x1da])` (`[sl, #0x78]`), and copies `LBA 1`
  over the caller's `LBA 0` buffer.
- **`NK1:SDHC.dll` `SDHC_WriteSector` (`0xefa29c80..0xefa29ca4`):** write-protects
  `[FAT32_LBA, TexFAT_LBA)` while allowing writes at `>= TexFAT_LBA`.
- **`NK1:SDHC.dll` `CSD` parsing (`0xefa2b254..0xefa2b2cc`):** standard SDHC
  v2/v1 (`(C_SIZE + 1) << 10` sectors for v2) with no 14 GiB card-size floor.
- **Tooling requirement:** any SD repacker (such as `tools/qy8_map_pack.py`)
  must mirror `LBA 0[446:512]` into `LBA 1[446:512]` while keeping
  `LBA 1[0:446]` intact. Editing `LBA 0` alone leaves WinCE `mspart.dll` reading
  stale factory offsets. Verified on the `4.71 GiB` Portugal-only image (`P1`
  relocated to `LBA 9,338,881`) via `qemu-clarion --dbgprint` and in a real
  2018 Leaf ZE1.

### `MMAIN001.DAT` Date Gate & Map Read Error Codes (`C-0230`–`C-0233`)

Verified in `EXP-2026-12-23-Q2.2-mmain-date-error4.md`:

- **`NK2:Navi.exe` `ChkVolDate` (`0x4989f8`):** parses UTF-16BE
  `DATA VERSION YY/MM/DD/NN` from `MMAIN001.DAT` (`+0xfa..+0x10a`, `0x498910`)
  as BCD `20 YY MM DD`, reads the unit's SMD date (`0x498974`), and checks
  `SMD >= MMAIN_date` (`0x498a60`). Newer map stamps fail with
  `OBJ_DiscRefuse(8)` (`IOM_CdStatus_readManage:ChkVolDate Unmatch![MMAIN-Dt NG]`).
- **`NK2:NaviGeneralCC.dll` `getMapReadErrorCode` (`0x42734c58..0x42734ccc`):**
  maps internal `OBJ_DiscRefuse` codes to the on-screen `Map data read error (N)`
  dialog: `9 → 1` (no SD / init / SMD), `2 → 2` (DB code mismatch), `7 → 3`
  (license error), `8 → 4` (`ChkVolDate` mismatch), `4 → 5`, `5 → 6`, `6 → 7`.
- **Consequence:** do **not** bump `map_year` in `osm2clarion` QY8 profiles
  above the unit's SMD year; `tools/qy8_map_pack.py` clamps `MMAIN001.DAT`
  `DATA VERSION` down to the kept tile header automatically.

### `DRSTR001.DAT` BFS / Child-Order Invariant (`C-0240`–`C-0243`)

Verified in `EXP-2026-12-23-Q2.2-drstr-bfs-order-black-map.md`:

- **`NK2:Navi.exe` (`0x49743c..0x4975ac`, `0x4967cc`):** assigns sequential
  `dir_id`s (`2, 3, ...`) strictly in the order subdirectories (`type == 2`)
  appear inside each parent's child listing, then attaches directory record
  `#(r6 + 1)` to `g_dir_table[r6]` **by index alone** without comparing names.
- **Consequence:** child listings must match the BFS directory record array
  exactly. Hoisting `VER_INFO` in root's child listing alone shifted 12
  top-level directories off by `+1` (`MAPAL001` → `OBJCT001`), producing a
  completely black map with zero error messages while root `MMAIN001.DAT` still
  passed `ChkVolDate`. `tools/qy8_map_pack.py` preserves exact BFS order and
  validates every built index via `verify_drstr_bfs_order()`.

### `X08-03-00` Extras Subsystems (`REFER001`, `REFER002`, `HOUSE001`)

Verified against stock 2018 Portugal files and rebuilt from 2026 OSM in
`EXP-2026-12-23-Q2.2-portugal-full-extras.md` (`C-0250`–`C-0255`):

| Subsystem | Path | Key QY8 `X08-03-00` binary details |
| --- | --- | --- |
| EV chargers | `REFER002/POINT027.DAT`, `COORD001.DAT` | Uncompressed, `DATA VERSION 18/02/05/02`, slot `7` def (`0x300` B), slot `15` 3-level nearby tree with **26-byte (`0x000d` hw) leaves**, `xw = 0x0800 \| x` (`446/446` stock facs, `445/445` leaves), `w12 = 0x0020` (`412/445`), `w10` plug mask (`0x04` Type 2, `0x08` Schuko, `0x20` CHAdeMO); `COORD001.DAT` entry `20` (bit 26 = ordinal 27 = PT) stores bbox |
| Motorway exits | `REFER001/FRWAY027.DAT.{cmp,ind}` | `cr=12`, `kw=1`, 18-byte route rows, def tail offsets `df+0x11a` (routes, `2500/blk`) and `df+0x13a` (ramps, `1200/blk`), `xw = 0x0800 \| x` (`3,403/3,403` stock ramps), real tile road-link refs |
| Postcodes | `REFER001/ZCODE027.DAT.{cmp,ind}` | `cr=12`, `kw=1`, 16-byte ladder records, digit-only keys (no dash, multi-record keys allowed; `148,822` stock keys / `181,826` records) |
| POIs & settlements | `REFER001/POINT027.DAT.{cmp,ind}` | `kw=2`, `cr=14`, `nlevel=4`, UTF-8, `adm_lang=8` in slot `287` ADM name records; `subcategory_frames` requires 1-byte ASCII trie keys (`narrow_key`); mainland settlements (`cat=31`) and OSM POIs must snap to tile road links (no `0x8000` placeholders) |
| Level-0 buildings | `HOUSE001/B*.DAT` | UTF-16BE header declaring `X08-03-00` and `DATA VERSION 18/02/05/01`; total file count must match `MMAIN001.DAT` section `5` level `0` |

## Verified Emulator Boot Baseline (`leaf-hu-emulator v0.2.1`, WSL2)

Reproduced inside WSL2 Ubuntu 24.04 (`glibc 2.39`, `DISPLAY=:0`) using
`alexpalyan/leaf-hu-emulator v0.2.1` (`EXP-2026-12-22-Q0.2-emulator-boot.md`,
`C-0011`–`C-0015`):

- `qemu-clarion --identify` detects `QY8602NC`, series `QY8`
  (`clarion-qy8`, `qemu-system-arm`), firmware `G218ENNI.120` (NOR `0xac0016`),
  board `g218 (auto)`, `TMA460` touch controller, and `SGX540` revision
  `00010200`.
- `--read-only` protects both NOR and SD inputs with temporary `qcow2`
  overlays (no writes to originals).
- NOR-only headless boot runs `BL16XMNI.004` (`DIPSW=5`, `NORM(RES)>>`,
  `[ERROR]UP-00000300`, `ErrorNK1(20)`), hooks WinCE debug print routines
  (`NKvDbgPrintfW` `0x4002a99c`, `OutputDebugStringW` `0x4002992c`,
  `NKDbgPrintfW` `0x4002a9f8`), executes `CommonDLL`, `DebugShellDll`,
  `AntitheftUnlock(3)`, `FailsafeEXE`, and `GetNissanMCNCarType`, and
  completes the `clarion-dispmicom` handshake (`QEMUDISP001`) by ~15.0 virtual
  seconds.
- NOR + stock 2018 SD over slow `/mnt/c/` 9p I/O triggered
  `qemu-clarion: power cycle; restarting QEMU`; staging SD images on WSL2 ext4
  resolves the loop (`C-0098`–`C-0099`), and `qemu-clarion --dbgprint` confirms
  full `Part00`/`Part01` mount and dismount on both `14.94 GiB` and `4.71 GiB`
  images (`C-0107`, `C-0223`).

## Offline Charging Station Route Check (QY8602NC)

After confirming that both SD partitions mount, check whether the factory
interface can start and cancel a route. Use read-only images, disable
networking and telematics, and keep the simulated car in Park. Start on the
center **MENU** page with no active route and a nearby charging station in
the offline map. Wait for each screen to settle before the next action.

| Step | Action | Expected screen or state |
| --- | --- | --- |
| 1 | Tap the charging station tile | Search options |
| 2 | Choose **Near Current Location** | Station list |
| 3 | Select the first station | Destination prompt |
| 4 | Choose **Yes** | Route preview |
| 5 | Tap **Start** | Map |
| 6 | Press **MENU** | Center page |
| 7 | Press **MAP** | Map |
| 8 | Press **MENU** | Center page |
| 9 | Tap the right arrow | Right page with **Cancel Route** enabled |
| 10 | Tap **Cancel Route** | Confirmation prompt |
| 11 | Choose **Yes** | Map |
| 12 | Press **MENU** | Right page with **Cancel Route** disabled |
| 13 | Tap the on-screen **MENU** control | Center page |

**OBSERVED** in an external replay with firmware `G218ENNI.120` on Apple
silicon running macOS. Selected screen regions matched across all 13
transitions between `leaf-hu-emulator` development build `0ca3cc6980ed`
and v0.3.0 (`3a647ce2d337`). This checks the factory UI only. It leaves
map rendering, route accuracy, live station availability, voice prompts
and guidance in motion untested.

## Verified WinCE LZX Compression & Registry Hives (`Q1.2`)

Reproduced with `tools/ce_lzx.py` and `tools/qy8_nor.py`
(`EXP-2026-12-22-Q1.2-arm-lzx-hives.md`, `C-0041`–`C-0048`):

- Compressed `FILESentry` payloads and `o32_rom` sections use Microsoft's
  `ceDecompressROM` framing (`u24` LE block table + 16-byte header + LZX
  `5b 80 80 8d` streams).
- **100% coverage:** `NK1` 203/203 sections + 9/9 files; `NK2` 598/598 sections
  + 22/22 files (`0` failures).
- **OS version confirmed:** `NK2:Telema.exe` build paths reference
  `c:\wince700\...` (**Windows Embedded Compact 7**).
- **Registry hives (`NK1`):** `boot.hv` (45,056 B, 115 keys), `default.hv`
  (663,552 B, 3,441 keys), `user.hv` (40,960 B, 76 keys) — all `EKIM` valid
  with `0` dangling links.
- **`default.hv` highlights:** `ExtModems\COM8` = `BT (DUN) on COM8:`,
  `Drivers\Unimodem\Init` = `AT` / `ATE0&C1&D2`, `Comm\Ppp\Parms`, and COM
  registrations for 15 `Telema*CC` controls.

## BT DUN, Telematics & Live Traffic

BT DUN, telematics, and live-traffic research has moved to
`leafsdtools_companion` (`docs/btdun_qy8/` and `tools/qy8_traffic_bridge.py`,
branch `btdun-qy8`).

## Local Verification Status

- Complete 2018 ZE1 dump inventory (`Q0.1`): **VERIFIED** (`EXP-2026-12-22-Q0.1-dumps-inventory.md`, `C-0001`–`C-0005`).
- Emulator boot in WSL2 (`Q0.2`): **VERIFIED** (`EXP-2026-12-22-Q0.2-emulator-boot.md`, `C-0011`–`C-0015`).
- 64 MiB NOR layout table (`Q1.1`): **VERIFIED** (`EXP-2026-12-22-Q1.1-nor-layout.md`, `C-0021`–`C-0030`).
- ARM XIP decompression & hive inventory (`Q1.2`): **VERIFIED** (`EXP-2026-12-22-Q1.2-arm-lzx-hives.md`, `C-0041`–`C-0048`).
- 2018 ZE1 stock SD card census (`Q2.1`): **VERIFIED** (`EXP-2026-12-22-Q2.1-sd-census.md`, `C-0071`–`C-0079`).
- Portugal OSM `X08-03-00` card & compact country-selectable packer (`Q2.2`): **VERIFIED** (`EXP-2026-12-22-Q2.2-portugal-osm-card.md`, `EXP-2026-12-23-Q2.2-clarion-id-mbr-fix.md`, `C-0091`–`C-0108`, `C-0220`–`C-0224`).
