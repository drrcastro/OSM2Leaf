# Archived BT DUN & Live Traffic Tasks (`Q3.1`–`Q3.3`)

These task blocks were moved out of `TODO.md` into `leafsdtools_companion`
(`docs/btdun_qy8/` and `tools/qy8_traffic_bridge.py`, branch `btdun-qy8`) so
that `OSM2Leaf` stays focused strictly on navigation and OSM map building.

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
  - Result: Moved to `leafsdtools_companion/docs/btdun_qy8/EXP-2026-12-22-Q3.1-btdun-telema-traffic.md`; C-0111-C-0118

- [x] **Q3.2 — Reverse-engineer BT DUN transport and traffic protocol**
  - Status: done · Owner: local/q3.2-btdun-traffic-proto · Critical: yes
  - Depends: Q3.1
  - Precheck: List confirmed dial-up strings, endpoints/URLs, framing headers, and CONF gates (e.g., TCU/NissanConnect items) from Q3.1.
  - Scope: BT DUN/PPP/RAS dial flow, endpoint selection, HTTP(S)/binary framing, authentication/TLS, and traffic payload schema consumed by navigation.
  - Stop: Stop if live endpoint capture contradicts static assumptions; record negative evidence before revising the protocol model.
  - Goal: Document the exact transport and request/response protocol needed to supply live traffic data over Bluetooth DUN (or local proxy).
  - Done when: A reproducible protocol spec and synthetic parser/encoder tests are recorded in an `EXP-*` record.
  - Claims: C-0141–C-0170
  - Result: Moved to `leafsdtools_companion/docs/btdun_qy8/EXP-2026-12-22-Q3.2-btdun-arm-traffic-proto.md`; C-0141-C-0154

- [x] **Q3.3 — Prototype BT DUN traffic bridge and test in emulator/car**
  - Status: done · Owner: local/q3.3-traffic-bridge · Critical: no
  - Depends: Q0.2, Q3.2
  - Precheck: Verify the Q3.2 protocol spec covers both handshake/error paths and a minimal valid traffic response.
  - Scope: Host-side prototype bridge serving synthetic and live traffic payloads over BT DUN/PPP/serial to `clarion-qy8` (and subsequently to a real unit).
  - Stop: Stop before writing to vehicle flash; keep all initial tests read-only or emulator-only.
  - Goal: Prove end-to-end live traffic ingestion in `alexpalyan/leaf-hu-emulator` and define a safe vehicle test plan.
  - Done when: Emulator displays injected traffic events from the bridge, verified by an `EXP-*` record.
  - Claims: C-0171–C-0190
  - Result: Moved to `leafsdtools_companion/docs/btdun_qy8/EXP-2026-12-22-Q3.3-traffic-bridge.md`; C-0171-C-0178; `leafsdtools_companion/tools/qy8_traffic_bridge.py`
