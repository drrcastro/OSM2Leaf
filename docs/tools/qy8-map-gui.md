# QY8 OSM Map Builder GUI (`tools/qy8_map_gui.py`)

Minimalist desktop GUI (`tkinter`/`ttk`, standard library only) for building
compact Clarion QY8xxx OSM map SD card images locally.

## Features

- **Reference Image (`Browse...`):** Opens a stock QY8 `.img` dump read-only,
  validates `CLARION ID` (`LBA 1`), `VER_INFO/DB_INFO.TXT`, and partition layout,
  and never overwrites the original image.
- **OpenStreetMap (OSM) Map selector:** Accent-insensitive filter box
  (`Filter maps...`) over a collapsible hierarchical tree loaded from
  Geofabrik's `index-v1-nogeom.json` (with an instant offline fallback covering
  all 42 European QY8 countries). Tri-state checkboxes (`☐` / `⊟` / `☑`) select
  whole countries or individual sub-regions while downloading only the minimal
  covering `.osm.pbf` extracts.
- **`Download`:** Streams selected Geofabrik `.osm.pbf` extracts atomically into
  the local cache (`%LOCALAPPDATA%\OSM2Leaf\pbf` on Windows,
  `~/.cache/osm2leaf/pbf` elsewhere, or `$OSM2LEAF_CACHE_DIR`), skipping files
  already cached and removing partial downloads on cancel.
- **`Patch`:** Invokes a local or WSL2 `albertbm/osm2clarion` checkout to build
  the selected extracts (`docs/maps/portugal-qy8.toml` is reused for `PT`), then
  packs a compact QY8 SD image via `tools/qy8_map_pack.py` (automatically
  mirroring `LBA 0[446:512]` into `LBA 1[446:512]` so `NK1:SDHC.dll` mounts
  both partitions cleanly).
- **`Cancel`:** Terminates active downloads or `osm2clarion` subprocesses; when
  idle, closes the window.

## Running from source

Requires Python 3.10+ (standard library only; `tkinter` is included with the
standard Windows Python installer):

```powershell
python tools/qy8_map_gui.py
```

Run the headless synthetic self-test (no window, no external network):

```powershell
python tools/qy8_map_gui.py --selftest
```

## Building `OSM2LeafMapBuilder.exe`

```powershell
pip install pyinstaller
pyinstaller tools/qy8_map_gui.spec
```

The standalone executable is written to `dist/OSM2LeafMapBuilder.exe`.

## `osm2clarion` prerequisites

The `Patch` action expects a working `albertbm/osm2clarion` checkout with its
`.venv` (`osmium` installed) at one of:

- `$OSM2CLARION_DIR`
- sibling `../osm2clarion` or `~/osm2clarion` (native)
- `~/osm2clarion` inside WSL2 (auto-detected on Windows; images are staged in
  `/tmp/` on ext4 to avoid `/mnt/c/` 9p I/O stalls)

## Windows Setup Wizard (`OSM2Leaf-Setup.exe`)

For end users who should not have to install Python, `git`, or WSL2, the repo
includes a self-contained Inno Setup 6 pipeline that produces a single Windows
installer bundling:

- `OSM2LeafMapBuilder.exe` (PyInstaller GUI + `tools/qy8_map_pack.py`)
- `python/` — official relocatable Windows Embeddable Python `3.12.10` with
  pinned `win_amd64` wheels (`osmium==4.3.2`, `shapely==2.2.0`, `numpy==2.5.4`)
- `osm2clarion/` — pinned commit `127b8a17c68a1d57044916b729c8e041ae9ba809`
  patched via `tools/patch_osm2clarion.py` for native Windows compatibility
  (`cardcopy.py`, `bg_osm.py`, `house_encode.py`, `doctor.py`) and QY8
  `X08-03` (`addre_io.py`, `lev_roads.py`, `C-0093`)

When launched from the installed folder, `OSM2LeafMapBuilder.exe` detects the
bundled sibling `osm2clarion/` and `python/python.exe` automatically.

### Building via GitHub Actions

`.github/workflows/release-windows.yml` runs on `windows-latest`:

- Trigger manually via **Actions → Windows Setup Wizard Release → Run workflow**
  to download the installer artifact (`OSM2Leaf-Setup-<version>.exe` +
  `SHA256SUMS.txt`).
- Push a `v*` tag (e.g. `v0.1.0`) to build and publish directly to a GitHub
  Release.

### Local staging (optional)

```powershell
pyinstaller --noconfirm tools/qy8_map_gui.spec
python tools/stage_windows_installer.py --stage installer/stage --exe dist/OSM2LeafMapBuilder.exe
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.1.0 /DStageDir=stage installer/OSM2Leaf.iss
```
