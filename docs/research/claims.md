# Claims and evidence ledger

Canonical list of what is verified, observed, hypothesized, or unknown for the
**Clarion QY8xxx** head unit (2018 Nissan Leaf ZE1 / late AZE0, ARM Renesas
R-Car, Windows CE, 64 MiB NOR flash, `X08-03-00` / `CLA-NAVI06-01`).

## Status labels

| Label | Meaning |
| --- | --- |
| **VERIFIED** | Reproduced directly from our own sample bytes with a runnable command; another researcher can re-run the check. |
| **OBSERVED** | Seen in the data or in a community reference, but not yet reproduced locally on our own dump. |
| **HYPOTHESIS** | Plausible explanation consistent with current evidence, not yet confirmed. |
| **UNKNOWN** | No reliable answer yet. |

Confidence: **H** = high, **M** = medium, **L** = low.

Claims are never deleted: mark superseded rows `RETRACTED` and add a new row
referencing `Supersedes: C-xxxx`. Evidence should cite an append-only
`docs/experiments/EXP-...` record and/or a runnable `tools/` command.

## Reference sample

Local read-only dumps from the 2018 Nissan Leaf ZE1 (filenames anonymized; unit
serial excluded).

| Item | Value |
| --- | --- |
| Vehicle | 2018 Nissan Leaf (ZE1, EUR) |
| Head unit model | `QY8602NC` |
| Firmware build | `G118ENNI.120` (NK1) / `G218ENNI.120` (NK2) / `AD18XXNI.639` (SH-4A) |
| NOR flash dump (64 MiB) | `archive/<qy8-nor>.bin`, `67,108,864` B, SHA-256 `a82f4f77efa5d7f86f96fce07cb572a45c2ce378e67c57973b68eec7a9086d83` |
| CONF backup | `archive/<qy8-conf>.txt`, `7,268` B, SHA-256 `f334f21ce2f2d5f7165b015bfdbc122afb26f89586a37f3aeac4db520078425a` |
| PROD backup | `archive/<qy8-prod>.bin`, `17,170` B, SHA-256 `1908ae9b1a2378dc3b4e1850a6d84f1fc0ccf999412ecae3b7f21c0b3532362b` |
| PROD2 backup | `archive/<qy8-prod2>.bin`, `17,170` B, SHA-256 `381c4ad1a4a76d82c821e64e3c1c0b0810779a4fd0587b2d55e86bbfcdac575c` |
| SRAM dump | `archive/<qy8-sram>.bin`, `262,144` B, SHA-256 `ca2a7cd9c5e17b8bbb8a719221334cf5650a220802fd5e9448459b56ff2379ac` |
| VFlash dump | `archive/<qy8-vflash>.bin`, `131,072` B, SHA-256 `36bc33504a9a3ea7db1e2c075094d01c9ceb7ee09d01fc9eb389bf9835fa112f` |
| Stock map SD image (2018) | `archive/<qy8-sd-2018>.img`, `16,039,018,496` B, SHA-256 `df107b174c410ca3d52782394231db0c02db303a92649fc283722ae00127f92e` |
| Reference SD image (2017) | `archive/<qy8-sd-2017>.img`, `16,039,018,496` B, SHA-256 `2d7b804eaeb2774003bf9667c9e11a7488612b67929a38523cae5a18c8b0f624` |

## Claims

| ID | Claim | Status | Confidence | Evidence |
| --- | --- | --- | --- | --- |
| C-0001 | The primary 2018 Leaf ZE1 (`QY8602NC`) backup set contains a 67,108,864-byte NOR dump (`a82f4f77efa5d7f86f96fce07cb572a45c2ce378e67c57973b68eec7a9086d83`), `CONF` (7,268 B, `f334f21c…78425a`), `PROD` (17,170 B, `1908ae9b…32362b`), and `PROD2` (17,170 B, `381c4ad1…cdac575c`). | VERIFIED | H | EXP-2026-12-22-Q0.1-dumps-inventory.md; `python tools/qy8_nor.py info archive/<qy8-nor>.bin` |
| C-0002 | Persistent store backups from the same unit are `SRAM` (262,144 B, SHA-256 `ca2a7cd9c5e17b8bbb8a719221334cf5650a220802fd5e9448459b56ff2379ac`) and `VFlash` (131,072 B, SHA-256 `36bc33504a9a3ea7db1e2c075094d01c9ceb7ee09d01fc9eb389bf9835fa112f`). | VERIFIED | H | EXP-2026-12-22-Q0.1-dumps-inventory.md |
| C-0003 | The stock 2018 map SD card image is 16,039,018,496 bytes (SHA-256 `df107b174c410ca3d52782394231db0c02db303a92649fc283722ae00127f92e`), matching `GEURX-30-106-100`. | VERIFIED | H | EXP-2026-12-22-Q0.1-dumps-inventory.md; `python tools/qy8_sd.py info archive/<qy8-sd-2018>.img` |
| C-0004 | An additional 2017 EUR reference SD card image is 16,039,018,496 bytes (SHA-256 `2d7b804eaeb2774003bf9667c9e11a7488612b67929a38523cae5a18c8b0f624`), matching `GEURX-30-105-100`. | VERIFIED | H | EXP-2026-12-22-Q0.1-dumps-inventory.md; `python tools/qy8_sd.py info archive/<qy8-sd-2017>.img` |
| C-0005 | All three companion SD images carry identical `G318ENNI.120` pre-partition headers (`total_len=0x88c864`, part `470-6261-43`, 22 modules). | VERIFIED | H | EXP-2026-12-22-Q0.1-dumps-inventory.md; `python tools/qy8_sd.py info archive/<qy8-sd-2018>.img` |
| C-0011 | `alexpalyan/leaf-hu-emulator` `v0.2.1` (`qemu-clarion --identify`) detects the NOR dump as `QY8602NC`, series `QY8` (`clarion-qy8`, `qemu-system-arm`), firmware `G218ENNI.120` (`NOR 0xac0016`), board `g218 (auto)`, `TMA460` touch controller. | VERIFIED | H | EXP-2026-12-22-Q0.2-emulator-boot.md; `qemu-clarion --identify archive/<qy8-nor>.bin` |
| C-0012 | `qemu-clarion --read-only` creates temporary `qcow2` overlays for both NOR and SD inputs, leaving original dumps untouched, and runs natively on WSL2 Ubuntu 24.04 (`glibc 2.39`, `DISPLAY=:0`) without extra packages. | VERIFIED | H | EXP-2026-12-22-Q0.2-emulator-boot.md |
| C-0013 | NOR-only headless boot executes `BL16XMNI.004` (`DIPSW=5`, `NORM(RES)>>`, 4× `[ERROR]UP-00000300`, `BMF=0`, `ErrorNK1(20)`), and `libclarion-dbgprint.so` hooks `NKvDbgPrintfW` (`0x4002a99c`), `OutputDebugStringW` (`0x4002992c`), and `NKDbgPrintfW` (`0x4002a9f8`). | VERIFIED | H | EXP-2026-12-22-Q0.2-emulator-boot.md |
| C-0014 | During NOR-only boot, `--dbgprint` records `CommonDLL Init`, `DebugShellDll`, `tagANTITHEFT_SHARED_DATA`, `CImplSetting::AntitheftUnlock(3)`, `FailsafeEXE::WinMain::START(20)`, and `GetNissanMCNCarType`, and `clarion-dispmicom` completes its panel handshake (`QEMUDISP001`) by virtual 15.0 s. | VERIFIED | H | EXP-2026-12-22-Q0.2-emulator-boot.md |
| C-0015 | Attaching the stock 2018 SD image (`--read-only --headless`) clears `[ERROR]UP-00000300` and `ErrorNK1(20)` after `NORM(RES)>>` but triggers repeated `qemu-clarion: power cycle; restarting QEMU` (cause open for `Q2.2`). | OBSERVED | H | EXP-2026-12-22-Q0.2-emulator-boot.md |
| C-0021 | The NOR dump is 67,108,864 bytes (64 MiB), SHA-256 `a82f4f77efa5d7f86f96fce07cb572a45c2ce378e67c57973b68eec7a9086d83`; `PROD` (`0x40040`) and `PROD2` (`0x48040`) identify model `QY8602NC`; NK2 (`0xac0016`) identifies build `G218ENNI.120` (part `470-6260-43`). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py info archive/<qy8-nor>.bin` |
| C-0022 | The 64 MiB QY8 NOR layout consists of `IPL` (`0x00000000`), `PROD` (`0x00040000`), `PROD2` (`0x00048000`), `LDR2` (`0x00060000`), `CONF` (`0x000e0000`), `VEUP` (`0x00100000`), `ASLG` (`0x00120000`), `BE14` (`0x00180000`), `NK1` (`0x001c0000`), `NK2` (`0x00ac0000`), `AD18` (`0x02ae0000`), `ASSETS` (`0x02ec3600..0x03fb0000`), `FREE` (`0x03fb0000..0x03fc0000`), and `SMST` (`0x03fc0000..0x04000000`). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py regions archive/<qy8-nor>.bin` |
| C-0023 | `IPL` (`BL16XMNI.004`, `0x00000000`, `phys=0x97c00000..0x97c2560c`) and `LDR2` (`PS13XXXX.001`, `0x00060000`, `phys=0xa0050000..0xa0054100`) are valid ARM WinCE XIP images (`usCPUType = 0x01c2`, 1 module, 0 files each). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py regions archive/<qy8-nor>.bin` |
| C-0024 | `NK1` (`0x001c0000`, `G118ENNI.120`, part `470-6259-43`, map `GEURX-30-100-100`) is an uncompressed ARM WinCE XIP image (`usCPUType = 0x01c2`, `phys=0x88000000..0x887f6028`) with 98 modules (including `SYS_INF.dll`, `TouchPaneldrv_TMA460.dll`, `tomato_RDSTMCDAB_ML.dll`) and 14 files (including `boot.hv`, `default.hv`, `user.hv`). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py info archive/<qy8-nor>.bin` |
| C-0025 | `NK2` (`0x00ac0000`, `G218ENNI.120`) uses a 2-segment `MTLD` wrapper (`+0x70`) ending with `NKOK` (`+0x1fc`): segment 0 is `MTCP` (`0x00ac0200`, 14 raw LZ4 chunks decompressing to 28,048,896 bytes) and segment 1 is a raw uncompressed tail (`0x0158d400`, 20,658,176 bytes). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py regions archive/<qy8-nor>.bin` |
| C-0026 | Reconstructing `NK2` produces 48,707,072 bytes (`0x02e73600`, SHA-256 `b620d1c370ec5f98c0e1fcdcf142f363bc78079ff88fa70b0d920b370bf0ae9b`), a valid ARM WinCE XIP image (`ECEC` at `+0x40`, `usCPUType = 0x01c2`, `phys=0x88840000..0x8b6b343c`, RAM `0x8d6d0000..0x8e0d0000`) with 298 modules and 44 files (including `ReleaseMain.skn`); `WINCE500` appears in the NK2 raw tail at `0x0190c3af`. | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py info archive/<qy8-nor>.bin` |
| C-0027 | `NK2` contains 20 `Telema*` modules, 7 `BT`/`Bt`/`PhoneBTA` modules, and `NaviTrfCC.dll`, including `Navi.exe`, `NaviTrfCC.dll`, `Telema.exe`, `TelemaCarwingsCC.dll`, `Prb_Apl.dll`, `Cws_Apl.dll`, `DCM_API.dll`, `BT_Modem.dll`, `BT_MGR.dll`, `ppp.dll`, `tapi.dll`, `unimodem.dll`, `tcpip.dll`, and `schannel.dll`. | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py modules archive/<qy8-nor>.bin --image all --filter telema` |
| C-0028 | `0x02ae0000` holds a second `MTLD`/`MTCP` image (`AD18XXNI.639`, part `470-6796-05`, total length `0x003e3600`): segment 0 starts with SH-4A coprocessor code (`0x02ae0200`, `0x33fe00` bytes) and segment 1 is a 1-chunk `MTCP` container at `0x02e20000` (`0xa3800` bytes). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py regions archive/<qy8-nor>.bin` |
| C-0029 | `CONF` (`0x000e0000`) holds dual copies terminated by `CMPL` markers at `0x000e11d8` and `0x000e23a4`; `SMST` occupies `0x03fc0000..0x04000000` (256 KiB). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py regions archive/<qy8-nor>.bin` |
| C-0030 | `tools/qy8_nor.py --selftest` passes 16 synthetic checks (LZ4 literal/match round-trip, 4 LZ4 negative controls, synthetic `MTLD`+`MTCP` WinCE XIP reconstruction, signature rejections, and serial-free `read_model`). | VERIFIED | H | EXP-2026-12-22-Q1.1-nor-layout.md; `python tools/qy8_nor.py --selftest` |
| C-0071 | The 2018 QY8 SD card has a 2-partition MBR: P0 FAT32 (`0x0c`, LBA `888833`, 29,855,744 sectors, 64 KiB clusters) and P1 `exFAT` (`0x0c`, LBA `30744577`, 532,480 sectors, 272,629,760 B); the 2017 card has P0 FAT32 only (LBA `888833`, 29,630,464 sectors). | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py info archive/<qy8-sd-2018>.img` |
| C-0072 | Both 2018 and 2017 cards carry `CLARION ID` at LBA 1 (`0x200`) and `G318ENNI.120` (part `470-6261-43`, `0x88c864` B) at `0x02000000`, an uncompressed ARM WinCE XIP image (`usCPUType = 0x01c2`, `phys=0x8b8d0000..0x8c15c864`) with 22 modules and 0 files. | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py nk3-modules archive/<qy8-sd-2018>.img` |
| C-0073 | `NK3` (`G318ENNI.120`) contains `zlib.dll`, `wininet.dll`, `urlmon.dll`, `libeay32.dll`, `ssleay32.dll`, `CarPlay.exe`, `AirPlay.dll`, and `AndroidAuto.exe` among its 22 modules. | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py nk3-modules archive/<qy8-sd-2018>.img` |
| C-0074 | `VER_INFO/DB_INFO.TXT` reports `GEURX-30-106-100 \| 0100 \| 18-04 \| 485365201-004 \| 201800000` on the 2018 card and `GEURX-30-105-100 \| 0100 \| 17-33 \| 485342301-033 \| 201700000` on the 2017 card. | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py info archive/<qy8-sd-2018>.img` |
| C-0075 | `MAPAL001/B28R070R.DAT` on both cards carries the UTF-16BE header `CLARION` / `ZENRIN` / `CLA-NAVI06-01` / `FORMAT VERSION X08-03-00`, with `DATA VERSION 18/02/05/01` (2018) and `17/09/01/01` (2017). | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py info archive/<qy8-sd-2018>.img` |
| C-0076 | Full FAT32 census yields 102 dirs / 14,830 files / 14,443,884,249 B on the 2018 card and 102 dirs / 14,850 files / 14,296,786,697 B on the 2017 card, both with 52 tiles + `LEV3456R.DAT` in `MAPAL001/`. | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py census archive/<qy8-sd-2018>.img` |
| C-0077 | `REFER001/` holds 200 `.cmp`/`.ind` pairs (+ `ICODE001.DAT`, `CMP.LST` = 200) on the 2018 card vs 199 pairs (+ `ICODE001.DAT`, `CMP.LST` = 199) on the 2017 card; the sole addition in 2018 is `ZCODE038.DAT.cmp` + `ZCODE038.DAT.ind`. | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py census archive/<qy8-sd-2018>.img` |
| C-0078 | `DRSTR001.DAT` parses via `tools/drstr.py` with 33 nodes and 14,529 entries (466,248 B) on 2018 and 33 nodes and 14,551 entries (466,952 B) on 2017; `TMC/` holds `reception.dat` (208 B) on both. | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py census archive/<qy8-sd-2018>.img` |
| C-0079 | `tools/qy8_sd.py --selftest` passes 16 synthetic checks (MBR/FAT32/LFN parsing, `DB_INFO.TXT`, `X08-03-00` header, `CMP.LST`, and 3 negative controls). | VERIFIED | H | EXP-2026-12-22-Q2.1-sd-census.md; `python tools/qy8_sd.py --selftest` |
