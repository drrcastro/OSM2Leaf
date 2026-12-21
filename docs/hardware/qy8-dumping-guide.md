# Dumping a 2018 Nissan Leaf (Clarion QY8xxx) Safely

Step-by-step guide to collect **read-only** backups from a 2018 Nissan Leaf
(ZE1) Clarion `QY8xxx` head unit using
[LeafSDTools](https://github.com/developerfromjokela/leafsdtools) and boot the
firmware dump in
[leaf-hu-emulator](https://github.com/alexpalyan/leaf-hu-emulator).

> [!CAUTION]
> Never modify or write to the original map SD card, and never commit your
> dumps, `conf_*.txt`, serial number, or SD Card PIN to Git. Keep everything
> inside `archive/` (git-ignored) and keep an offline backup copy.

## Prerequisites

- **One spare full-size SD card** (or micro-SD with adapter): at least 1 GB
  for LeafSDTools v110+; 2–16 GB recommended. Check the
  [SD Card Compatibility Table](https://github.com/developerfromjokela/leafsdtools/wiki/SD-Card-Compatibility-table).
- **Latest LeafSDTools release:**
  [111-beta](https://github.com/developerfromjokela/leafsdtools/releases/tag/111-beta)
  (`LeafSDTools-111-beta.img` or `LeafSDTools-111-beta.img.tar.gz`).
- **Image writing tool on PC:** Win32DiskImager, balenaEtcher, `dd`, or
  [LeafSDTools Companion](https://github.com/developerfromjokela/leafsdtools_companion).
- **Space on PC:** at least 20 GB free for the stock 16 GB-class map SD image
  plus NOR/SRAM/VFlash dumps.

## Step 1 — Back up the stock map SD card (on PC)

1. With the car powered **OFF**, tilt the screen and eject the stock map SD
   card.
2. Put the card in your PC reader and create a **full raw image** (`.img`):
   - **Windows:** Win32DiskImager (`Read`) → save to `archive/stock_qy8_sd.img`.
   - **Linux / WSL2:** `dd if=/dev/sdX of=archive/stock_qy8_sd.img bs=4M status=progress`.
3. Verify the file size and compute its SHA-256 hash. Do not write anything to
   the original card.

## Step 2 — Flash LeafSDTools to the spare SD card

1. Decompress `LeafSDTools-111-beta.img.tar.gz` if you downloaded the tarball.
2. Flash `LeafSDTools-111-beta.img` onto your **spare** SD card using
   Win32DiskImager, balenaEtcher, `dd`, or LeafSDTools Companion.

## Step 3 — Boot LeafSDTools on the QY8 unit

1. With the stock SD card already removed, insert the **LeafSDTools** SD card.
2. If LeafSDTools does not launch automatically within 5–10 seconds, cycle
   ignition **ACC OFF → ACC ON**.

## Step 4 — Take read-only backups (in order)

None of the steps below write to the unit's flash:

1. **`PRODUCT INF` → `CONF BACKUP`**
   - Saves all 136 factory vehicle configuration items to
     `conf_<product_id>_<serial>.txt` on the SD card.
   - Store this safely — it protects your car's camera, sonar, TCU /
     NissanConnect, and region settings if a factory reset ever happens.
2. **`Read NAND` / `Backup NAND`**
   - The menu labels it NAND, but on QY8 it dumps the raw **64 MiB NOR flash**
     (`nand_*.bin`, 67,108,864 bytes).
   - This is the ARM Windows CE firmware image used for reverse engineering and
     `leaf-hu-emulator`.
3. **`SRAM` / `VFlash` → `DUMP TO SD`**
   - Saves `sram_*.bin` and `vflash_*.bin`.
4. **SD Card PIN**
   - If shown by LeafSDTools, write it down offline (do not commit or share it).

## Step 5 — Exit update mode properly (CRITICAL)

> [!WARNING]
> Do **not** pull the LeafSDTools SD card or power off before exiting update
> mode, or the unit will remain stuck in update mode on the next boot.

1. Tap **`EXIT UPDATE`** and confirm.
2. Wait until the **green screen** appears.
3. Only then remove the LeafSDTools SD card, re-insert the **stock map SD
   card**, and cycle **ACC OFF → ACC ON** to boot back into the normal OS.

## Step 6 — Store dumps locally and record hashes

Copy all generated files from the LeafSDTools SD card into `archive/` and
record only sizes and SHA-256 hashes (no personal data) in `docs/research/claims.md`
and an `EXP-*` record (`Q0.1`):

```powershell
Get-FileHash archive\nand_*.bin, archive\sram_*.bin, archive\vflash_*.bin, archive\conf_*.txt -Algorithm SHA256
```

## Step 7 — Identify and boot in `leaf-hu-emulator`

`alexpalyan/leaf-hu-emulator` publishes prebuilt binaries for **Linux `x86_64`**
and **macOS `arm64`** (no native Windows build). On Windows, run it inside
**WSL2 (Ubuntu)** using the Linux release tarball from
[leaf-hu-emulator Releases](https://github.com/alexpalyan/leaf-hu-emulator/releases).

Work on a **copy** of your 64 MiB NOR dump (emulation can write to NOR):

```bash
cp archive/nand_XXXX.bin archive/nor-work.bin

# Identify QY8 model and firmware build (e.g. QY8602NB / G218ENNI.120)
./qemu-clarion --identify archive/nor-work.bin

# Boot the QY8 unit in read-only mode
./qemu-clarion --read-only archive/nor-work.bin
```

See `docs/clarion/clarion-qy8.md` in `alexpalyan/leaf-hu-emulator` for full
QEMU flags (`-M clarion-qy8`, serial console on SCIF3, GPS, CAN/TCU stubs, and
display options).
