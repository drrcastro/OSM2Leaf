<p align="center">
  <img src="assets/osm2leaf.png" alt="OSM2Leaf" width="96" height="96">
</p>

# OSM2Leaf (Clarion QY8 Edition)

Research repository and Windows map-builder wizard dedicated to the
**Clarion QY8xxx** navigation head unit fitted to the **2018 Nissan Leaf (ZE1)**
(and related late AZE0 / e-NV200 QY8 units).

Unlike the original upstream ZE0/QY7 (SH-4A, `X08-02-00`) project, this fork
targets the **QY8** platform: **ARM (Renesas R-Car)** running Windows CE from a
**64 MiB NOR flash**, with `X08-03-00` / `CLA-NAVI06-01` map cards.

## User Guide (Quick Start)

### Before You Start

- Turn the vehicle completely **OFF** and wait ~30 seconds before removing or
  inserting the navigation SD card.
- If Windows asks to **"Format the disk"** when you insert the SD card, click
  **Cancel** — the card contains hidden Clarion system partitions.
- On Windows, always run **Leaf SD Tools Companion** as **Administrator**
  (right-click → *Run as administrator*) to avoid raw disk write permission
  errors.
- Keep your untouched factory backup `.img` safe forever; never overwrite it.

### 1. Back Up Your SD Card (`Leaf SD Tools Companion`)

1. Download and open
   [developerfromjokela/leafsdtools_companion](https://github.com/developerfromjokela/leafsdtools_companion)
   (as **Administrator** on Windows).
2. Open the **Backup** tab.
3. Select your navigation SD card (click **Refresh** if needed).
4. Click **Save as...**, choose a safe filename (e.g.
   `SD_navi_stock_backup.img`, ~15 GiB), and click **Start backup**.
5. Wait until `Backup complete` appears in the log. Keep this original file
   read-only as your master backup and reference image.

### 2. Apply Optional Unit Patches (`Leaf SD Tools Companion`)

*(Optional)* To apply QY8 patches such as removing the startup OK/Decline
consent screen or enabling BT DUN:

1. In **Leaf SD Tools Companion**, open the **Patches** tab.
2. Select **Disk image (`.img`)** mode and pick a **copy** of your backup
   `.img` (or patch the finished `.img` produced by OSM2Leaf).
3. Choose the desired patch from the dropdown and click **Apply patch**.

OSM2Leaf preserves Partition 1 (the hidden WinCE system partition) verbatim, so
patches applied to a copy of your stock image are automatically carried over
into every map image you build.

### 3. Build & Apply Updated OpenStreetMap Maps (`OSM2Leaf`)

1. Download and install the latest **`OSM2Leaf-Setup-…exe`** from
   [GitHub Releases](https://github.com/drrcastro/OSM2Leaf/releases) (or run
   `python tools/qy8_map_gui.py` from source).
   On Windows, Defender SmartScreen may display an unrecognized-app warning
   because releases are currently unsigned; click **More info → Run anyway**.
2. Switch between **English** and **Português** in the top-right corner if
   needed.
3. **Reference SD Image:** click **Browse...** and choose your stock backup
   `.img`. OSM2Leaf reads it read-only and shows a badge with the card version
   and size.
4. **Select Regions:** search and check one or more supported countries or
   sub-regions (e.g. `Portugal`, `Portugal → Azores`, `Spain → Galicia`).
5. **Optional Layers:** choose which extras to rebuild alongside roads,
   addresses, signposts, and TTS street names: **POIs**, **EV Chargers**,
   **Motorway Exits**, **3D Buildings** (uses OSM height/levels, defaulting to
   1 floor when untagged), and **Compact output image** (~4–5 GiB image
   stripping unused country tiles).
6. Click **Download** (or click **Patch** directly to fetch Geofabrik
   `.osm.pbf` extracts automatically), choose a new output `.img` filename, and
   wait for the build to complete. Click **Open Folder** when done.

> **Multi-car / Fleet tip:** Compiled map data is cached locally
> (`Fleet Cache HIT`), so updating a second car's SD backup with the same map
> selection reuses the compiled files and finishes much faster.

### Current Limitations

- **Europe (`EUR`) QY8 cards only:** currently supports **42 European
  countries**, European sub-regions, plus **Azores**, **Madeira**, and
  **Canary Islands**. Other regions (North America, Japan, Oceania, etc.) are
  not unlocked yet and require regional card and firmware dumps.
- **No cross-region flashing:** you cannot install another continent's maps
  (e.g. US maps) onto a European QY8 unit or card due to firmware and database
  coordinate bounds.
- **Original CID-locked SD card required:** QY8 head units authenticate the
  card's hardware CID. Write the finished `.img` back to the **original stock
  SD card** (or a CID-cloned card), not an ordinary replacement SD card.
- **Compact images as reference:** compact images strip untouched countries to
  save space. To add a different country later, always select your **full
  stock backup `.img`** as the reference image (shifted island profiles such
  as Azores can still be added on top of a compact Portugal image).
- **Overlapping sub-region tiles:** updating a sub-region rebuilds every map
  tile intersecting that sub-region. Combining adjacent sub-regions that share
  tiles requires building the parent country or accepting border warnings.
- **Disk space & build time:** rebuilding full countries with POIs and 3D
  buildings requires at least **~8 GiB of free disk space** (more for large
  countries) and takes several minutes on the first build.
- **Beta status:** always test newly built maps on the head unit (or in
  `leaf-hu-emulator`) before relying on them for navigation.

### 4. Write to the SD Card & Restore Factory Stock (`Leaf SD Tools Companion`)

1. Insert your original navigation SD card (click **Cancel** if Windows prompts
   to format it).
2. Open **Leaf SD Tools Companion** as **Administrator** and switch to the
   **Restore** tab.
3. Click **Open image...** and select either:
   - your **new OSM2Leaf `.img`** to install the updated maps, or
   - your untouched **`SD_navi_stock_backup.img`** to revert completely to
     factory stock at any time.
4. Select your SD card in the target device dropdown (**double-check device
   name and size** — restoring overwrites the entire card).
5. Keep **Verify after write** checked, click **Start restore**, confirm the
   warning, and wait through **Writing → Flushing → Verifying** until
   `Restore complete, verification passed.` appears.
6. Safely eject the card, insert it into the car with ignition **OFF**, then
   power on and allow the navigation unit to initialize.

## Goals

| Area | Objective | Task stream |
| --- | --- | --- |
| Dumps & emulation | Obtain full read-only backups from a 2018 Leaf ZE1 and boot them in `leaf-hu-emulator` | `Q0` |
| Firmware RE | Map the 64 MiB NOR layout, adapt WinCE ROM tools for ARM, inventory modules and hives | `Q1` |
| Updated maps | Validate and build `X08-03-00` OpenStreetMap cards with `osm2clarion` | `Q2` |
| Enhancements | Explore safe UI, warning, and configuration improvements | `Q4` |

*(BT DUN, telematics, and live-traffic research has moved to
`leafsdtools_companion`, branch `btdun-qy8`.)*

## OCW Community Ecosystem

This repository builds on and interoperates with the open community tools:

- **[alexpalyan/leaf-hu-emulator](https://github.com/alexpalyan/leaf-hu-emulator)** — QEMU fork providing full-system emulation (`qemu-system-arm -M clarion-qy8`) for Clarion QY8 units.
- **[albertbm/osm2clarion](https://github.com/albertbm/osm2clarion)** — OpenStreetMap map builder targeting Clarion QY8 (`X08-03-00`) and QY7 (`X08-02-00`) head units.
- **[developerfromjokela/leafsdtools](https://github.com/developerfromjokela/leafsdtools)** — SD-card toolbox for backing up QY8 NOR flash (`Read NAND`), `SRAM`, `VFlash`, and `CONF` items without hardware modification.
- **[developerfromjokela/leafsdtools_companion](https://github.com/developerfromjokela/leafsdtools_companion)** — Desktop companion for backing up/restoring SD cards and applying QY8/QY7 patches.

## Developer & Research Setup

1. **Back up your unit first:** follow
   [docs/hardware/qy8-dumping-guide.md](docs/hardware/qy8-dumping-guide.md)
   to image the stock map SD card and collect read-only dumps with LeafSDTools.
2. **Understand the platform baseline:** read
   [docs/hardware/qy8-architecture.md](docs/hardware/qy8-architecture.md)
   for hardware and card-format notes from OCW community documentation.
3. **Check open tasks:** see [TODO.md](TODO.md) and
   [docs/research/claims.md](docs/research/claims.md).
4. **Run the repository checks:**

```bash
python3 tools/gate.py
```

## Safety and Data Policy

- **Never commit vendor data or personal dumps:** NOR/NAND/SRAM/VFlash images,
  `conf_*.txt`, stock SD card images, serial numbers, and SD Card PINs belong in
  git-ignored `archive/` only.
- **Keep original media read-only:** work on copies of card images and keep a
  verified backup before any write operation.
- **Research only:** nothing modifying a vehicle unit is warranted. Always test
  in `leaf-hu-emulator` first.

See [docs/legal.md](docs/legal.md) and [LICENSE](LICENSE) (`GPL-3.0-or-later`).
