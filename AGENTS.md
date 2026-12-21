# AGENTS.md

Research repository dedicated to the **Clarion QY8xxx** navigation head unit
(2018 Nissan Leaf ZE1 / late AZE0 / e-NV200): **ARM (Renesas R-Car)** running
Windows CE from a **64 MiB NOR flash**, with `X08-03-00` / `CLA-NAVI06-01` map
SD cards.

All repository content (code, docs, commits) is in **English**. Conversation
with the user may be in **Portuguese**.

## Target Hardware Baseline

| Item | Value |
| --- | --- |
| Primary target | 2018 Nissan Leaf (ZE1), Clarion `QY86xx` (build `G218...`) |
| Related family | Late AZE0 / e-NV200 `QY82xx` (build `G214...`) |
| CPU / SoC | ARM (Renesas R-Car) — **not** SH-4A (ZE0/QY7) |
| Firmware medium | 64 MiB NOR flash on CS0 (dumped via LeafSDTools `Read NAND`) |
| Map medium | SD card, `CLA-NAVI06-01` / `FORMAT VERSION X08-03-00` |
| Emulator | [alexpalyan/leaf-hu-emulator](https://github.com/alexpalyan/leaf-hu-emulator) (`qemu-system-arm -M clarion-qy8`) |
| Map builder | [albertbm/osm2clarion](https://github.com/albertbm/osm2clarion) |

## Where Truth Lives

| Question | File |
| --- | --- |
| Is this fact verified locally? | `docs/research/claims.md` — canonical ledger |
| What is the QY8 hardware/card baseline? | `docs/hardware/qy8-architecture.md` |
| How do I dump a QY8 unit safely? | `docs/hardware/qy8-dumping-guide.md` |
| What is on the roadmap? | `TODO.md` — streams `Q0`–`Q4` |
| What was tried and how to reproduce it? | `docs/experiments/EXP-*.md` (from `TEMPLATE.md`) |
| External community references | `docs/research/sources.md` |

Evidence flow: `hardware/format doc → claim ID → EXP record → tool command`.
Distinguish community references (`OBSERVED`) from locally reproduced facts
(`VERIFIED`).

## Editing `TODO.md` and `docs/research/claims.md`

Use `tools/board.py` for edits to `TODO.md` and `docs/research/claims.md` so
task blocks and claim rows are never accidentally dropped:

```bash
python3 tools/board.py claim Q0.1 --owner task/q0.1-dumps
python3 tools/board.py done Q0.1 --result "EXP-...; ..."
python3 tools/board.py block Q1.2 --blocker "..." --unblock Q1.1 --result "EXP-... (negative)"
python3 tools/board.py next-id Q1
python3 tools/board.py next-claims
python3 tools/board.py lost --base origin/main
```

## Standing Gate & Verification

```bash
python3 tools/gate.py                 # selftest + claims_check + todo_check + board_check
python3 tools/gate.py --board-clean   # adds todo_check --strict
python3 tools/selftest.py             # builtin and tool --selftest suites
python3 tools/claims_check.py --strict --count-check
python3 tools/todo_check.py --strict
```

New tools under `tools/` should be Python 3.10+ (standard library preferred)
and provide a `--selftest` flag.

## Data, License, and Safety

- **Never commit vendor data or personal dumps:** `archive/*`, `*.img`,
  `nand_*.bin`, `nor_*.bin`, `*.nor`, `sram_*.bin`, `vflash_*.bin`,
  `prod_*.bin`, `conf_*.txt`, `leafsdtools.log`, `.DAT`, `.cmp`, `.ind`,
  serial numbers, and SD Card PINs must never be committed.
- Commit only offsets, counts, SHA-256 hashes, scripts, documentation, and tiny
  synthetic fixtures.
- Code is `GPL-3.0-or-later`; OSM-derived data is `ODbL-1.0`.
- Keep the original SD card read-only and always test firmware or card
  modifications in `leaf-hu-emulator` before touching a vehicle.

## Commit Style

Small, logical commits in English. Imperative subject ≤ ~72 characters, no
trailing period; prefixes `docs:`, `tools:`, `fix:`, `chore:`. Explain *why* in
the body.
