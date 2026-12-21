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

Pending local dumps from the 2018 Nissan Leaf ZE1 (see
`docs/hardware/qy8-dumping-guide.md`).

| Item | Value |
| --- | --- |
| Vehicle | 2018 Nissan Leaf (ZE1) |
| Head unit model | TBD (expected `QY86xx`) |
| Firmware build | TBD (expected `G218...`) |
| NOR flash dump (64 MiB) | pending (`archive/nand_*.bin`, SHA-256 TBD) |
| CONF backup | pending (`archive/conf_*.txt`, SHA-256 TBD) |
| SRAM / VFlash dumps | pending (`archive/sram_*.bin`, `archive/vflash_*.bin`, SHA-256 TBD) |
| Stock map SD image | pending (`archive/*.img`, SHA-256 TBD) |

## Claims

| ID | Claim | Status | Confidence | Evidence |
| --- | --- | --- | --- | --- |
