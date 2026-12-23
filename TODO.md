# QY8 Research Board

Task board for the **Clarion QY8xxx** fork (2018 Nissan Leaf ZE1, ARM Renesas
R-Car, Windows CE, 64 MiB NOR flash, `X08-03-00` / `CLA-NAVI06-01`).

## Rules

1. One task per branch/PR; touch only the task's files, its `EXP-*` record, and
   its reserved claim range.
2. Evidence flow: `hardware/format doc → claim ID → EXP record → tool command`.
   A claim without a reproducible command is a hypothesis.
3. Never commit vendor data, NOR/NAND/SRAM/VFlash dumps, `conf_*.txt`, SD card
   images, serial numbers, or personal SD PINs. Keep them in `archive/`.
4. Edit this file and `docs/research/claims.md` with `tools/board.py` so task
   blocks and claim rows are never accidentally dropped.
5. `done` requires the task's own `Done when` check to pass and a `Result:` line
   naming the `EXP-*` record. Blocked is a valid result with `Unblock:`.
6. Firmware/reader search tasks (`Q1`, `Q3`) carry `Precheck`, `Scope`, and
   `Stop` fields before work starts.

## Priorities

1. **Q4.1** (next): document and prototype secondary QY8 tweaks (startup consent/warnings, regional/UI tweaks, `CWS_SYS` checksum / live `tcu-netdev` traffic capture).

## Q0 — Hardware, Dumps & Emulator Setup

- [x] **Q0.1 — Obtain 2018 Leaf ZE1 QY8xxx dumps via LeafSDTools**
  - Status: done · Owner: local/q0.1-dumps · Critical: yes
  - Depends: none
  - Goal: Collect full read-only backups from the 2018 Nissan Leaf ZE1 unit (`CONF BACKUP`, 64 MiB NOR flash dump, `SRAM`/`VFlash`, SD Card PIN if shown, and a raw stock map SD card image), store them in git-ignored `archive/`, and record SHA-256 hashes (no personal data committed).
  - Done when: All local dumps exist in `archive/`, SHA-256 hashes and sizes are recorded in `docs/research/claims.md` and an `EXP-*` record, and `EXP` passes `tools/exp_check.py`.
  - Claims: C-0001–C-0010
  - Result: EXP-2026-12-22-Q0.1-dumps-inventory.md; C-0001-C-0005

- [x] **Q0.2 — Identify QY8 model/build and boot NOR dump in leaf-hu-emulator**
  - Status: done · Owner: local/q0.2-emulator-boot · Critical: yes
  - Depends: Q0.1
  - Goal: Run `qemu-clarion --identify NOR` (Linux/WSL2) to record the exact QY8 model and firmware build (`G218...`), and achieve a repeatable headless and display boot of the 64 MiB NOR dump under `alexpalyan/leaf-hu-emulator` (`-M clarion-qy8`).
  - Done when: Model, region, and build ID are recorded with a verified boot log in an `EXP-*` record and `docs/research/claims.md`.
  - Claims: C-0011–C-0020
  - Result: EXP-2026-12-22-Q0.2-emulator-boot.md; C-0011-C-0015

## Q1 — Firmware Reverse Engineering (64 MiB NOR / ARM WinCE)

- [x] **Q1.1 — Map 64 MiB NOR flash layout**
  - Status: done · Owner: local/q1.1-nor-layout · Critical: yes
  - Depends: Q0.1
  - Precheck: Verify `archive/nand_*.bin` is exactly 67,108,864 bytes (64 MiB) and confirm `ECEC` signatures and `PROD`/`CONF` offsets in the raw image.
  - Scope: Entire 64 MiB CS0 NOR flash dump (bootloader, NK1/NK2 WinCE XIP regions, `PROD`, `CONF`, user stores); excludes SD card partitions.
  - Stop: Stop if dump size is not 64 MiB or appears truncated/OOB-polluted; re-dump with LeafSDTools before parsing.
  - Goal: Document the exact byte ranges, magic headers, and purposes of every partition/region inside the 64 MiB QY8 NOR flash image.
  - Done when: `docs/hardware/qy8-architecture.md` records the verified region table and an `EXP-*` record reproduces the offsets and SHA-256 hashes.
  - Claims: C-0021–C-0040
  - Result: EXP-2026-12-22-Q1.1-nor-layout.md; C-0021-C-0030; tools/qy8_nor.py

- [x] **Q1.2 — Adapt WinCE ROM tools for ARM QY8 and inventory modules**
  - Status: done · Owner: local/q1.2-arm-lzx-hives · Critical: yes
  - Depends: Q1.1
  - Precheck: Locate `ECEC`/`ROMHDR` offset(s) from Q1.1 and verify `usCPUType` in the NK1/NK2 header before changing `tools/cerom.py`.
  - Scope: `tools/cerom.py`, `tools/ce_module.py`, `tools/ce_strfind.py`, `tools/cehive.py`, and all NK1/NK2 XIP modules and registry hives discovered in the QY8 NOR dump.
  - Stop: Stop if QY8 uses a non-standard or encrypted XIP container that `ECEC`/`ROMHDR` parsing cannot validate; document findings first.
  - Goal: Parse ARM Windows CE XIP images cleanly with `tools/cerom.py`, extract/list all modules (including `Navi.exe`, `Telema.exe`, `BT_*`, `TMC*`, `SYS_INF.DLL`), and dump built-in driver/registry hives.
  - Done when: `tools/cerom.py` lists all modules and sections on the real QY8 NOR dump, `--selftest` passes with ARM fixtures, and module/hive inventory is recorded in an `EXP-*` record.
  - Claims: C-0041–C-0070
  - Result: EXP-2026-12-22-Q1.2-arm-lzx-hives.md; C-0041-C-0048; tools/ce_lzx.py

## Q2 — Updated Maps (`X08-03-00` / `CLA-NAVI06-01`)

- [x] **Q2.1 — Census stock 2018 QY8 SD card layout**
  - Status: done · Owner: local/q2.1-sd-census · Critical: no
  - Depends: Q0.1
  - Goal: Record partition layout, directory/file census, `.cmp`/`.ind` counts (`REFER001`), tile inventory (`MAPAL001`), `DRSTR001.DAT`, `CMP.LST`, `VER_INFO/DB_INFO.TXT`, `TMC/`, `RDSTM001/`, and `TFTBL001/`, cross-checked against `albertbm/osm2clarion` documentation.
  - Done when: Verified census and diffs vs `albertbm/osm2clarion` `docs/FORMAT.md` are recorded in an `EXP-*` record and `docs/research/claims.md`.
  - Claims: C-0071–C-0090
  - Result: EXP-2026-12-22-Q2.1-sd-census.md; C-0071-C-0079; tools/qy8_sd.py

- [x] **Q2.2 — Build and validate OSM map card with osm2clarion**
  - Status: done · Owner: local/q2.2-portugal-osm-card · Critical: no
  - Depends: Q0.2, Q2.1
  - Goal: Build a test `X08-03-00` map card using `albertbm/osm2clarion`, boot it in `alexpalyan/leaf-hu-emulator` (`clarion-qy8`), and investigate remaining known gaps (e.g., on-screen map version display, region/POI behavior).
  - Done when: Emulator boots the generated card with working map rendering/routing and remaining gaps are documented in an `EXP-*` record.
  - Claims: C-0091–C-0110
  - Result: EXP-2026-12-22-Q2.2-portugal-osm-card.md; C-0091-C-0099; docs/maps/portugal-qy8.toml

## Q3 — Live Traffic Data via BT DUN & Telematics

- [x] **Q3.1 — Locate telematics, BT DUN, and traffic modules**
  - Status: done · Owner: local/q3.1-btdun-telema-traffic · Critical: yes
  - Depends: Q1.2
  - Precheck: Confirm Q1.2 module list and readable sections/strings for `Telema*`, `BT_*`, `Navi.exe`, and traffic-related DLLs.
  - Scope: All NK1/NK2 modules referencing DUN, PPP, RAS, `Telema`, HTTP/SOAP, `TMC`, `RDSTM001`, or `TFTBL001`.
  - Stop: Stop if target sections are compressed and cannot yet be decoded; open a blocker task for ARM section decompression.
  - Goal: Map every QY8 binary, registry key, and data file involved in Bluetooth DUN connectivity, telematics requests, and traffic ingestion/display (`RDSTM001`/`TFTBL001`/`TMC`).
  - Done when: Module/entry-point inventory and string/import cross-references are recorded in an `EXP-*` record and `docs/research/claims.md`.
  - Claims: C-0111–C-0140
  - Result: EXP-2026-12-22-Q3.1-btdun-telema-traffic.md; C-0111-C-0118

- [x] **Q3.2 — Reverse-engineer BT DUN transport and traffic protocol**
  - Status: done · Owner: local/q3.2-btdun-traffic-proto · Critical: yes
  - Depends: Q3.1
  - Precheck: List confirmed dial-up strings, endpoints/URLs, framing headers, and CONF gates (e.g., TCU/NissanConnect items) from Q3.1.
  - Scope: BT DUN/PPP/RAS dial flow, endpoint selection, HTTP(S)/binary framing, authentication/TLS, and traffic payload schema consumed by navigation.
  - Stop: Stop if live endpoint capture contradicts static assumptions; record negative evidence before revising the protocol model.
  - Goal: Document the exact transport and request/response protocol needed to supply live traffic data over Bluetooth DUN (or local proxy).
  - Done when: A reproducible protocol spec and synthetic parser/encoder tests are recorded in an `EXP-*` record.
  - Claims: C-0141–C-0170
  - Result: EXP-2026-12-22-Q3.2-btdun-arm-traffic-proto.md; C-0141-C-0154

- [x] **Q3.3 — Prototype BT DUN traffic bridge and test in emulator/car**
  - Status: done · Owner: local/q3.3-traffic-bridge · Critical: no
  - Depends: Q0.2, Q3.2
  - Precheck: Verify the Q3.2 protocol spec covers both handshake/error paths and a minimal valid traffic response.
  - Scope: Host-side prototype bridge serving synthetic and live traffic payloads over BT DUN/PPP/serial to `clarion-qy8` (and subsequently to a real unit).
  - Stop: Stop before writing to vehicle flash; keep all initial tests read-only or emulator-only.
  - Goal: Prove end-to-end live traffic ingestion in `alexpalyan/leaf-hu-emulator` and define a safe vehicle test plan.
  - Done when: Emulator displays injected traffic events from the bridge, verified by an `EXP-*` record.
  - Claims: C-0171–C-0190
  - Result: EXP-2026-12-22-Q3.3-traffic-bridge.md; C-0171-C-0178; tools/qy8_traffic_bridge.py

## Q4 — Additional QY8 Enhancements

- [ ] **Q4.1 — Document and prototype secondary QY8 tweaks**
  - Status: open · Owner: — · Critical: no
  - Depends: Q1.2
  - Goal: Identify feasible quality-of-life improvements (startup consent/warnings, regional/UI tweaks, CONF inspection helpers) and prioritize candidates that can be tested safely in `leaf-hu-emulator`.
  - Done when: Candidate list with firmware module/offset evidence and emulator test results is recorded in an `EXP-*` record.
  - Claims: C-0191–C-0210
