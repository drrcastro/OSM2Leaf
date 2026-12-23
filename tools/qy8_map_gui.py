#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimalist desktop GUI for building Clarion QY8xxx OSM map SD images.

Uses Python standard-library ``tkinter``/``ttk`` (zero extra runtime installs)
and reuses ``tools/qy8_sd.py`` and ``tools/qy8_map_pack.py``.

Workflow:
  1. Select a read-only reference QY8 SD card ``.img`` dump.
  2. Filter and check one or more countries/regions from the Geofabrik catalog.
  3. Click ``Download`` to fetch ``.osm.pbf`` extracts into a local cache.
  4. Click ``Patch`` to run local (or WSL2) ``osm2clarion`` and repack the
     selected countries into a compact SD image via ``qy8_map_pack.py``
     (including ``LBA 1`` ``CLARION ID`` shadow-MBR synchronization).

Usage:
  python tools/qy8_map_gui.py
  python tools/qy8_map_gui.py --selftest
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import http.server
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import qy8_map_pack  # noqa: E402
import qy8_sd  # noqa: E402

GEOFABRIK_INDEX_URL = "https://download.geofabrik.de/index-v1-nogeom.json"
GEOFABRIK_BASE_URL = "https://download.geofabrik.de"
INDEX_MAX_AGE_SECONDS = 7 * 24 * 3600
DOWNLOAD_CHUNK_SIZE = 256 * 1024
USER_AGENT = "OSM2Leaf-QY8MapBuilder/1.0"

TOP_CONTINENT_IDS = frozenset({
    "africa",
    "antarctica",
    "asia",
    "australia-oceania",
    "central-america",
    "europe",
    "north-america",
    "south-america",
})

# Standard Geofabrik Europe slugs for the 42 countries in qy8_map_pack.COUNTRIES.
_EUR_GEOFABRIK_SLUGS: dict[str, str] = {
    "AL": "albania",
    "AD": "andorra",
    "AT": "austria",
    "BA": "bosnia-herzegovina",
    "BE": "belgium",
    "BY": "belarus",
    "BG": "bulgaria",
    "CH": "switzerland",
    "CZ": "czech-republic",
    "DE": "germany",
    "DK": "denmark",
    "EE": "estonia",
    "ES": "spain",
    "FI": "finland",
    "FR": "france",
    "GB": "great-britain",
    "GR": "greece",
    "HR": "croatia",
    "HU": "hungary",
    "IE": "ireland-and-northern-ireland",
    "IT": "italy",
    "LI": "liechtenstein",
    "LT": "lithuania",
    "LU": "luxembourg",
    "LV": "latvia",
    "MC": "monaco",
    "MD": "moldova",
    "ME": "montenegro",
    "MK": "macedonia",
    "NL": "netherlands",
    "NO": "norway",
    "PL": "poland",
    "PT": "portugal",
    "RO": "romania",
    "RS": "serbia",
    "SE": "sweden",
    "SI": "slovenia",
    "SK": "slovakia",
    "SM": "san-marino",
    "TR": "turkey",
    "UA": "ukraine",
    "VA": "vatican-city",
}

_WIN_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/](.*)$")


class CancelledError(RuntimeError):
    """Raised when the user cancels an active download or patch operation."""


def resource_path(*parts: str) -> Path:
    """Resolve bundled data paths both from source checkout and PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.casefold().strip()


def _extract_iso2(raw: object) -> str | None:
    if isinstance(raw, str) and len(raw) == 2 and raw.isalpha():
        return raw.upper()
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and len(item) == 2 and item.isalpha():
                return item.upper()
    return None


def _fmt_bytes(n: int) -> str:
    val = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if val < 1024.0 or unit == "GiB":
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.2f} GiB"


# ---------------------------------------------------------------------------
# Region catalog & Geofabrik index parsing
# ---------------------------------------------------------------------------

@dataclass
class RegionNode:
    id: str
    name: str
    parent_id: str | None
    pbf_url: str | None
    iso2: str | None
    children: list[str] = field(default_factory=list)


class RegionCatalog:
    """Hierarchical catalog of countries and sub-regions."""

    def __init__(self, nodes: dict[str, RegionNode], roots: list[str]):
        self.nodes = nodes
        self.roots = roots

    def descendants(self, node_id: str) -> list[str]:
        out: list[str] = []
        stack = list(self.nodes[node_id].children)
        while stack:
            cid = stack.pop()
            out.append(cid)
            stack.extend(self.nodes[cid].children)
        return out

    def leaves(self, node_id: str) -> list[str]:
        node = self.nodes[node_id]
        if not node.children:
            return [node_id]
        out: list[str] = []
        for cid in node.children:
            out.extend(self.leaves(cid))
        return out

    def ancestors(self, node_id: str) -> list[str]:
        out: list[str] = []
        cur = self.nodes[node_id].parent_id
        while cur and cur in self.nodes:
            out.append(cur)
            cur = self.nodes[cur].parent_id
        return out


def parse_geofabrik_index(data: dict) -> RegionCatalog:
    """Parse Geofabrik ``index-v1-nogeom.json`` into a country-rooted catalog."""
    raw_features = data.get("features")
    if not isinstance(raw_features, list):
        raise ValueError("invalid Geofabrik index: missing 'features' list")

    nodes: dict[str, RegionNode] = {}
    for feat in raw_features:
        props = feat.get("properties") if isinstance(feat, dict) else None
        if not isinstance(props, dict):
            continue
        nid = props.get("id")
        name = props.get("name")
        if not isinstance(nid, str) or not isinstance(name, str) or not nid:
            continue
        parent = props.get("parent")
        if not isinstance(parent, str) or not parent:
            parent = None
        urls = props.get("urls") if isinstance(props.get("urls"), dict) else {}
        pbf_url = urls.get("pbf") if isinstance(urls.get("pbf"), str) else None
        iso2 = _extract_iso2(props.get("iso3166-1:alpha2"))
        nodes[nid] = RegionNode(
            id=nid,
            name=name,
            parent_id=parent,
            pbf_url=pbf_url,
            iso2=iso2,
        )

    # Lift direct children of top-level continents to roots so countries appear
    # alphabetically at top level (while omitting pure continent nodes).
    for cid in TOP_CONTINENT_IDS:
        nodes.pop(cid, None)

    for node in nodes.values():
        if node.parent_id in TOP_CONTINENT_IDS or (
            node.parent_id is not None and node.parent_id not in nodes
        ):
            node.parent_id = None

    roots: list[str] = []
    for node in nodes.values():
        if node.parent_id is None:
            roots.append(node.id)
        else:
            nodes[node.parent_id].children.append(node.id)

    # Sort roots and every children list alphabetically by display name.
    key_fn = lambda nid: _normalize_text(nodes[nid].name)
    roots.sort(key=key_fn)
    for node in nodes.values():
        node.children.sort(key=key_fn)

    # Propagate ISO2 downward to sub-regions that omit iso3166-1:alpha2.
    stack = list(roots)
    while stack:
        nid = stack.pop()
        parent_iso = nodes[nid].iso2
        for cid in nodes[nid].children:
            if not nodes[cid].iso2 and parent_iso:
                nodes[cid].iso2 = parent_iso
            stack.append(cid)

    return RegionCatalog(nodes, roots)


def build_fallback_catalog() -> RegionCatalog:
    """Offline fallback catalog for instant startup without network access."""
    nodes: dict[str, RegionNode] = {}

    def add(nid: str, name: str, parent_id: str | None, pbf_rel: str | None, iso2: str | None) -> None:
        url = f"{GEOFABRIK_BASE_URL}/{pbf_rel}" if pbf_rel else None
        nodes[nid] = RegionNode(id=nid, name=name, parent_id=parent_id, pbf_url=url, iso2=iso2)

    for spec in qy8_map_pack.COUNTRIES.values():
        slug = _EUR_GEOFABRIK_SLUGS.get(spec.code)
        pbf_rel = f"europe/{slug}-latest.osm.pbf" if slug else None
        add(f"europe/{slug}" if slug else f"europe/{spec.code.lower()}", spec.name, None, pbf_rel, spec.code)

    # Include key non-European hierarchies for faithful offline browsing.
    add("south-america/brazil", "Brazil", None, "south-america/brazil-latest.osm.pbf", "BR")
    for rid, rname in (
        ("centro-oeste", "Centro-Oeste"),
        ("nordeste", "Nordeste"),
        ("norte", "Norte"),
        ("sudeste", "Sudeste"),
        ("sul", "Sul"),
    ):
        add(
            f"south-america/brazil/{rid}",
            rname,
            "south-america/brazil",
            f"south-america/brazil/{rid}-latest.osm.pbf",
            "BR",
        )
    for sid, sname in (
        ("espirito-santo", "Espírito Santo"),
        ("minas-gerais", "Minas Gerais"),
        ("rio-de-janeiro", "Rio de Janeiro"),
        ("sao-paulo", "São Paulo"),
    ):
        add(
            f"south-america/brazil/{sid}",
            sname,
            "south-america/brazil/sudeste",
            f"south-america/brazil/{sid}-latest.osm.pbf",
            "BR",
        )

    add("north-america/canada", "Canada", None, "north-america/canada-latest.osm.pbf", "CA")
    add("north-america/us", "United States", None, "north-america/us-latest.osm.pbf", "US")

    roots: list[str] = []
    for node in nodes.values():
        if node.parent_id is None:
            roots.append(node.id)
        else:
            nodes[node.parent_id].children.append(node.id)

    key_fn = lambda nid: _normalize_text(nodes[nid].name)
    roots.sort(key=key_fn)
    for node in nodes.values():
        node.children.sort(key=key_fn)
    return RegionCatalog(nodes, roots)


def default_cache_dir() -> Path:
    env_dir = os.environ.get("OSM2LEAF_CACHE_DIR")
    if env_dir:
        return Path(env_dir)
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            return Path(local_app) / "OSM2Leaf"
    return Path.home() / ".cache" / "osm2leaf"


def load_or_fetch_catalog(cache_dir: Path, allow_network: bool = True) -> RegionCatalog:
    """Load cached Geofabrik index (<=7 days old), fetch it, or fall back."""
    cache_file = cache_dir / "geofabrik-index.json"
    try:
        if cache_file.exists():
            age = time.time() - cache_file.stat().st_mtime
            if age < INDEX_MAX_AGE_SECONDS or not allow_network:
                data = json.loads(cache_file.read_text(encoding="utf-8"))
                return parse_geofabrik_index(data)
    except Exception:
        pass

    if allow_network:
        part_file = cache_file.with_suffix(".json.part")
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(GEOFABRIK_INDEX_URL, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read()
            parsed = json.loads(raw.decode("utf-8"))
            catalog = parse_geofabrik_index(parsed)
            part_file.write_bytes(raw)
            os.replace(part_file, cache_file)
            return catalog
        except Exception:
            if part_file.exists():
                try:
                    part_file.unlink()
                except OSError:
                    pass
            # Fall back to stale cache before built-in minimal catalog.
            if cache_file.exists():
                try:
                    data = json.loads(cache_file.read_text(encoding="utf-8"))
                    return parse_geofabrik_index(data)
                except Exception:
                    pass

    return build_fallback_catalog()


# ---------------------------------------------------------------------------
# Pure-Python tri-state selection & accent-insensitive filtering
# ---------------------------------------------------------------------------

class SelectionState:
    """Tracks checked leaves in a RegionCatalog with tri-state roll-up."""

    def __init__(self, catalog: RegionCatalog):
        self.catalog = catalog
        self._checked_leaves: set[str] = set()

    def node_state(self, node_id: str) -> str:
        leaves = self.catalog.leaves(node_id)
        if not leaves:
            return "unchecked"
        hit = sum(1 for lid in leaves if lid in self._checked_leaves)
        if hit == 0:
            return "unchecked"
        if hit == len(leaves):
            return "checked"
        return "partial"

    def toggle(self, node_id: str) -> None:
        leaves = self.catalog.leaves(node_id)
        if self.node_state(node_id) == "checked":
            self._checked_leaves.difference_update(leaves)
        else:
            self._checked_leaves.update(leaves)

    def minimal_pbf_targets(self) -> list[RegionNode]:
        """Return minimal covering PBF nodes without downloading redundant children."""
        out: list[RegionNode] = []

        def walk(nid: str) -> None:
            node = self.catalog.nodes[nid]
            state = self.node_state(nid)
            if state == "unchecked":
                return
            if state == "checked" and node.pbf_url:
                out.append(node)
                return
            if node.children:
                for cid in node.children:
                    walk(cid)
            elif node.pbf_url:
                out.append(node)

        for rid in self.catalog.roots:
            walk(rid)
        return out

    def selected_country_codes(self) -> list[str]:
        codes = {n.iso2 for n in self.minimal_pbf_targets() if n.iso2}
        return sorted(codes)

    def filter_visible(self, query: str) -> set[str]:
        q = _normalize_text(query)
        if not q:
            return set(self.catalog.nodes.keys())
        visible: set[str] = set()
        for nid, node in self.catalog.nodes.items():
            haystack = _normalize_text(node.name)
            iso_match = node.iso2 is not None and node.iso2.casefold() == q
            if q in haystack or iso_match:
                visible.add(nid)
                visible.update(self.catalog.ancestors(nid))
                visible.update(self.catalog.descendants(nid))
        return visible


# ---------------------------------------------------------------------------
# Reference image inspection
# ---------------------------------------------------------------------------

def inspect_reference_image(path: Path) -> dict:
    """Validate a QY8 SD card image read-only and return summary metadata."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"reference image not found: {p}")

    with qy8_sd.Fat32Image(p) as sd:
        clarion_id = sd.read_clarion_id()
        db_raw = sd.read_file("VER_INFO/DB_INFO.TXT")
        db_info = ""
        if db_raw:
            first_line = db_raw.decode("ascii", errors="replace").splitlines()[0]
            db_info = first_line.split("|", 1)[0].strip()

        sd.fh.seek(0)
        lba0 = sd.fh.read(qy8_sd.SECTOR)
        lba1 = sd.fh.read(qy8_sd.SECTOR)
        lba1_synced = lba1[:10] == b"CLARION ID" and lba1[446:512] == lba0[446:512]

        p0_lba = sd.partitions[0]["lba_start"]
        p1_lba = sd.partitions[1]["lba_start"] if len(sd.partitions) > 1 else None
        return {
            "size_bytes": sd.size,
            "clarion_id": clarion_id,
            "db_info": db_info,
            "partition_count": len(sd.partitions),
            "p0_lba": p0_lba,
            "p1_lba": p1_lba,
            "lba1_synced": lba1_synced,
        }


# ---------------------------------------------------------------------------
# Geofabrik PBF downloader
# ---------------------------------------------------------------------------

def pbf_cache_path(cache_dir: Path, node: RegionNode) -> Path:
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", node.id.replace("/", "_"))
    return cache_dir / "pbf" / f"{safe_id}-latest.osm.pbf"


def download_pbfs(
    targets: list[RegionNode],
    cache_dir: Path,
    on_progress: Callable[[str], None],
    cancel_event: threading.Event,
) -> list[Path]:
    """Download missing Geofabrik PBF extracts atomically into ``cache_dir``."""
    if not targets:
        raise ValueError("no regions selected")
    pbf_dir = cache_dir / "pbf"
    pbf_dir.mkdir(parents=True, exist_ok=True)
    results: list[Path] = []

    for idx, node in enumerate(targets, start=1):
        if cancel_event.is_set():
            raise CancelledError("download cancelled")
        if not node.pbf_url:
            raise ValueError(f"region has no PBF URL: {node.name}")

        dest = pbf_cache_path(cache_dir, node)
        if dest.is_file() and dest.stat().st_size > 0:
            on_progress(f"[{idx}/{len(targets)}] Cached: {node.name} ({_fmt_bytes(dest.stat().st_size)})")
            results.append(dest)
            continue

        part = dest.with_name(dest.name + ".part")
        on_progress(f"[{idx}/{len(targets)}] Downloading {node.name}...")
        req = urllib.request.Request(node.pbf_url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp, part.open("wb") as out:
                total_hdr = resp.headers.get("Content-Length")
                total = int(total_hdr) if total_hdr and total_hdr.isdigit() else 0
                got = 0
                last_report = 0.0
                while True:
                    if cancel_event.is_set():
                        raise CancelledError("download cancelled")
                    chunk = resp.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
                    now = time.monotonic()
                    if now - last_report >= 0.25:
                        last_report = now
                        if total > 0:
                            pct = min(100.0, got * 100.0 / total)
                            on_progress(
                                f"[{idx}/{len(targets)}] Downloading {node.name}: "
                                f"{pct:.1f}% ({_fmt_bytes(got)} / {_fmt_bytes(total)})"
                            )
                        else:
                            on_progress(
                                f"[{idx}/{len(targets)}] Downloading {node.name}: {_fmt_bytes(got)}"
                            )
            os.replace(part, dest)
            on_progress(f"[{idx}/{len(targets)}] Downloaded {node.name} ({_fmt_bytes(dest.stat().st_size)})")
            results.append(dest)
        except Exception:
            if part.exists():
                try:
                    part.unlink()
                except OSError:
                    pass
            raise

    return results


# ---------------------------------------------------------------------------
# Local / WSL2 osm2clarion + qy8_map_pack pipeline
# ---------------------------------------------------------------------------

def win_to_wsl_path(path: Path) -> str:
    """Convert a Windows drive path to ``/mnt/<drive>/...``; leave POSIX as-is."""
    s = str(path)
    m = _WIN_DRIVE_RE.match(s)
    if not m:
        return s.replace("\\", "/")
    drive = m.group(1).lower()
    rest = m.group(2).replace("\\", "/")
    return f"/mnt/{drive}/{rest}"


def validate_output_path(ref_img: Path, out_img: Path) -> None:
    """Ensure the output image never overwrites the reference image."""
    if out_img.resolve() == ref_img.resolve():
        raise ValueError("output image path must differ from the reference image")


def _probe_python_osmium(py_exe: str) -> bool:
    try:
        r = subprocess.run(
            [py_exe, "-c", "import osmium"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
        return r.returncode == 0
    except Exception:
        return False


def _candidate_native_backends(
    app_dir: Path,
    extra_dirs: list[Path] | None = None,
    *,
    is_frozen: bool = False,
) -> list[tuple[Path, list[Path]]]:
    """Return ordered ``(osm2clarion_dir, python_candidates)`` pairs to probe."""
    pairs: list[tuple[Path, list[Path]]] = []
    seen: set[str] = set()

    def add(o2c_dir: Path) -> None:
        key = str(o2c_dir)
        if key in seen:
            return
        seen.add(key)
        pys = [
            app_dir / "python" / "python.exe",
            app_dir / "python" / "python",
            o2c_dir / ".venv" / "bin" / "python",
            o2c_dir / ".venv" / "Scripts" / "python.exe",
        ]
        if not is_frozen:
            pys.append(Path(sys.executable))
        pairs.append((o2c_dir, pys))

    # Prefer bundled sibling osm2clarion + embeddable python (installed .exe).
    add(app_dir / "osm2clarion")
    if extra_dirs:
        for d in extra_dirs:
            add(d)
    add(app_dir.parent / "osm2clarion")
    add(Path.home() / "osm2clarion")
    return pairs


def detect_osm2clarion_backend() -> dict:
    """Locate a working native or WSL2 ``osm2clarion`` checkout."""
    is_frozen = bool(getattr(sys, "frozen", False))
    app_dir = (
        Path(sys.executable).resolve().parent
        if is_frozen
        else Path(__file__).resolve().parent.parent
    )
    extra: list[Path] = []
    env_dir = os.environ.get("OSM2CLARION_DIR")
    if env_dir:
        extra.append(Path(env_dir))

    for cand, py_candidates in _candidate_native_backends(
        app_dir, extra_dirs=extra, is_frozen=is_frozen
    ):
        if not (cand / "build.py").is_file():
            continue
        for py in py_candidates:
            if py.is_file() and _probe_python_osmium(str(py)):
                return {"mode": "native", "dir": str(cand), "python": str(py)}

    if os.name == "nt" and shutil.which("wsl"):
        probe_script = (
            'for d in "$HOME/osm2clarion" /home/*/osm2clarion; do '
            'if [ -f "$d/build.py" ] && [ -x "$d/.venv/bin/python" ]; then '
            'echo "$d"; break; fi; done'
        )
        try:
            r = subprocess.run(
                ["wsl", "--", "bash", "-lc", probe_script],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            wsl_dir = r.stdout.strip().splitlines()[0].strip() if r.stdout.strip() else ""
            if r.returncode == 0 and wsl_dir:
                return {
                    "mode": "wsl",
                    "dir": wsl_dir,
                    "python": f"{wsl_dir}/.venv/bin/python",
                }
        except Exception:
            pass

    raise RuntimeError(
        "Could not find a working osm2clarion installation (native or WSL2). "
        "Clone https://github.com/albertbm/osm2clarion to ~/osm2clarion (or set "
        "OSM2CLARION_DIR) with its .venv configured."
    )


def _stream_subprocess(
    cmd: list[str],
    on_progress: Callable[[str], None],
    cancel_event: threading.Event,
    proc_holder: list,
    cwd: str | None = None,
) -> None:
    if cancel_event.is_set():
        raise CancelledError("patch cancelled")
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    proc_holder.clear()
    proc_holder.append(proc)
    last_lines: list[str] = []
    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            if cancel_event.is_set():
                proc.terminate()
                raise CancelledError("patch cancelled")
            line = raw_line.strip()
            if line:
                last_lines.append(line)
                if len(last_lines) > 20:
                    last_lines.pop(0)
                on_progress(line)
        rc = proc.wait()
        if cancel_event.is_set():
            raise CancelledError("patch cancelled")
        if rc != 0:
            tail = last_lines[-1] if last_lines else f"exit code {rc}"
            raise RuntimeError(f"osm2clarion failed (rc={rc}): {tail}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        proc_holder.clear()


def run_patch_pipeline(
    ref_img: Path,
    out_img: Path,
    targets: list[RegionNode],
    pbf_paths: list[Path],
    on_progress: Callable[[str], None],
    cancel_event: threading.Event,
    proc_holder: list,
) -> dict:
    """Compile selected OSM PBFs via osm2clarion and pack a compact QY8 SD image."""
    ref_img = Path(ref_img)
    out_img = Path(out_img)
    validate_output_path(ref_img, out_img)
    inspect_reference_image(ref_img)

    if len(targets) != len(pbf_paths) or not targets:
        raise ValueError("matching non-empty targets and PBF paths are required")

    iso_codes = sorted({n.iso2 for n in targets if n.iso2})
    supported_codes = [c for c in iso_codes if c in qy8_map_pack.COUNTRIES]
    if not supported_codes:
        raise ValueError(
            "selected regions are not mapped to QY8 European country ordinals "
            f"({', '.join(iso_codes) or 'unknown'})"
        )

    backend = detect_osm2clarion_backend()
    mode = backend["mode"]
    o2c_dir = backend["dir"]
    o2c_py = backend["python"]
    on_progress(f"Using {mode} osm2clarion at {o2c_dir}")

    pt_profile_host = resource_path("docs", "maps", "portugal-qy8.toml")
    stage_id = f"osm2leaf_gui_{os.getpid()}_{int(time.time())}"
    wsl_stage = f"/tmp/{stage_id}"
    native_stage: Path | None = None

    def _run_o2c(args: list[str]) -> None:
        if mode == "wsl":
            cmd = ["wsl", "--", o2c_py, f"{o2c_dir}/build.py", *args]
            _stream_subprocess(cmd, on_progress, cancel_event, proc_holder)
        else:
            cmd = [o2c_py, str(Path(o2c_dir) / "build.py"), *args]
            _stream_subprocess(cmd, on_progress, cancel_event, proc_holder, cwd=o2c_dir)

    try:
        if mode == "wsl":
            ref_wsl = win_to_wsl_path(ref_img.resolve())
            _stream_subprocess(
                ["wsl", "--", "bash", "-lc", f"mkdir -p '{wsl_stage}/work' '{wsl_stage}/local' && cp '{ref_wsl}' '{wsl_stage}/base.img'"],
                on_progress,
                cancel_event,
                proc_holder,
            )
            cur_base = f"{wsl_stage}/base.img"
        else:
            native_stage = Path(tempfile.mkdtemp(prefix=f"{stage_id}_"))
            (native_stage / "work").mkdir()
            (native_stage / "local").mkdir()
            cur_base = str(ref_img.resolve())

        built_base_wsl = cur_base
        built_base_native = cur_base
        for idx, (node, pbf_path) in enumerate(zip(targets, pbf_paths), start=1):
            if cancel_event.is_set():
                raise CancelledError("patch cancelled")
            iso2 = (node.iso2 or "").upper()
            if not iso2:
                raise ValueError(f"region lacks ISO2 country code: {node.name}")

            if mode == "wsl":
                pbf_arg = win_to_wsl_path(pbf_path.resolve())
                step_out = f"{wsl_stage}/step_{idx}.img"
                work_arg = f"{wsl_stage}/work"
                local_arg = f"{wsl_stage}/local"
                profile_arg = f"{wsl_stage}/local/{iso2.lower()}.profile.toml"
                if iso2 == "PT" and pt_profile_host.is_file():
                    profile_arg = win_to_wsl_path(pt_profile_host)
                else:
                    on_progress(f"[{idx}/{len(targets)}] Generating osm2clarion profile for {node.name}...")
                    _run_o2c([
                        "init", "--card", built_base_wsl, "--country", iso2,
                        "--osm", pbf_arg, "--out", step_out,
                        "--local-dir", local_arg, "--yes", "--no-doctor",
                    ])
                on_progress(f"[{idx}/{len(targets)}] Building {node.name} with osm2clarion...")
                _run_o2c([
                    "--profile", profile_arg, "--base", built_base_wsl,
                    "--out", step_out, "--osm", pbf_arg,
                    "--work", work_arg, "--no-doctor",
                ])
                built_base_wsl = step_out
            else:
                assert native_stage is not None
                pbf_arg = str(pbf_path.resolve())
                step_out = str(native_stage / f"step_{idx}.img")
                work_arg = str(native_stage / "work")
                local_arg = str(native_stage / "local")
                profile_arg = str(native_stage / "local" / f"{iso2.lower()}.profile.toml")
                if iso2 == "PT" and pt_profile_host.is_file():
                    profile_arg = str(pt_profile_host)
                else:
                    on_progress(f"[{idx}/{len(targets)}] Generating osm2clarion profile for {node.name}...")
                    _run_o2c([
                        "init", "--card", built_base_native, "--country", iso2,
                        "--osm", pbf_arg, "--out", step_out,
                        "--local-dir", local_arg, "--yes", "--no-doctor",
                    ])
                on_progress(f"[{idx}/{len(targets)}] Building {node.name} with osm2clarion...")
                _run_o2c([
                    "--profile", profile_arg, "--base", built_base_native,
                    "--out", step_out, "--osm", pbf_arg,
                    "--work", work_arg, "--no-doctor",
                ])
                built_base_native = step_out

        if cancel_event.is_set():
            raise CancelledError("patch cancelled")

        # Pack compact QY8 SD image (automatically syncs LBA 1 CLARION ID MBR).
        on_progress(f"Packing compact QY8 SD image ({', '.join(supported_codes)})...")
        countries = qy8_map_pack.parse_country_codes(",".join(supported_codes))
        speech_dirs = qy8_map_pack.parse_speech_dirs(None, countries)

        if mode == "wsl":
            pack_in_path = Path(tempfile.mkdtemp(prefix=f"{stage_id}_host_")) / "merged.img"
            try:
                _stream_subprocess(
                    ["wsl", "--", "bash", "-lc", f"cp '{built_base_wsl}' '{win_to_wsl_path(pack_in_path)}'"],
                    on_progress,
                    cancel_event,
                    proc_holder,
                )
                pack_res = qy8_map_pack.pack_image(pack_in_path, out_img, countries, speech_dirs)
            finally:
                shutil.rmtree(pack_in_path.parent, ignore_errors=True)
        else:
            pack_res = qy8_map_pack.pack_image(Path(built_base_native), out_img, countries, speech_dirs)

        on_progress(
            f"Done — wrote {out_img.name} ({_fmt_bytes(pack_res['output_bytes'])})"
        )
        return pack_res
    finally:
        if mode == "wsl":
            subprocess.run(
                ["wsl", "--", "rm", "-rf", wsl_stage],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        elif native_stage is not None:
            shutil.rmtree(native_stage, ignore_errors=True)


# ---------------------------------------------------------------------------
# Minimalist native Tk GUI (strictly matching mockup)
# ---------------------------------------------------------------------------

def _run_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    CHECK_GLYPHS = {
        "unchecked": "☐",
        "partial": "⊟",
        "checked": "☑",
    }

    class MapBuilderApp:
        def __init__(self, root: tk.Tk):
            self.root = root
            self.root.title("OSM2Leaf — Image & OSM Map Selector")
            self.root.geometry("860x540")
            self.root.minsize(700, 440)

            style = ttk.Style(root)
            for candidate in ("vista", "xpnative", "clam"):
                if candidate in style.theme_names():
                    style.theme_use(candidate)
                    break

            self.cache_dir = default_cache_dir()
            self.catalog = build_fallback_catalog()
            self.selection = SelectionState(self.catalog)
            self.dropdown_open = True
            self.ref_info: dict | None = None
            self.busy = False
            self.cancel_event = threading.Event()
            self.proc_holder: list = []

            self.ref_path_var = tk.StringVar()
            self.filter_var = tk.StringVar()
            self.status_var = tk.StringVar(value="Ready")
            self._filter_placeholder_active = True

            self._build_ui()
            self._populate_tree()
            self._start_catalog_refresh()

        def _build_ui(self) -> None:
            outer = ttk.Frame(self.root, padding=10)
            outer.pack(fill=tk.BOTH, expand=True)

            # 1. Reference Image
            ref_frame = ttk.LabelFrame(outer, text="Reference Image", padding=10)
            ref_frame.pack(fill=tk.X, pady=(0, 8))
            ttk.Label(ref_frame, text="Image path:").pack(side=tk.LEFT, padx=(0, 8))
            self.ref_entry = ttk.Entry(ref_frame, textvariable=self.ref_path_var)
            self.ref_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
            self.browse_btn = ttk.Button(ref_frame, text="Browse...", command=self._on_browse)
            self.browse_btn.pack(side=tk.LEFT)

            # 2. OpenStreetMap (OSM) Map
            map_frame = ttk.LabelFrame(outer, text="OpenStreetMap (OSM) Map", padding=10)
            map_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

            filter_row = ttk.Frame(map_frame)
            filter_row.pack(fill=tk.X, pady=(0, 2))
            ttk.Label(filter_row, text="Select OSM Map:").pack(side=tk.LEFT, padx=(0, 8))
            self.filter_entry = ttk.Entry(filter_row, textvariable=self.filter_var)
            self.filter_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self.filter_entry.insert(0, "Filter maps...")
            self.filter_entry.bind("<FocusIn>", self._on_filter_focus_in)
            self.filter_entry.bind("<FocusOut>", self._on_filter_focus_out)
            self.filter_var.trace_add("write", lambda *_: self._on_filter_change())

            self.toggle_btn = ttk.Button(filter_row, text="▲", width=3, command=self._toggle_dropdown)
            self.toggle_btn.pack(side=tk.LEFT, padx=(4, 0))

            self.tree_container = ttk.Frame(map_frame, borderwidth=1, relief=tk.SOLID)
            self.tree_container.pack(fill=tk.BOTH, expand=True)

            self.tree = ttk.Treeview(self.tree_container, show="tree", selectmode="browse")
            vscroll = ttk.Scrollbar(self.tree_container, orient=tk.VERTICAL, command=self.tree.yview)
            self.tree.configure(yscrollcommand=vscroll.set)
            self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vscroll.pack(side=tk.RIGHT, fill=tk.Y)

            self.tree.bind("<Button-1>", self._on_tree_click)
            self.tree.bind("<space>", self._on_tree_space)

            # 3. Bottom status bar + buttons (Cancel, Download, Patch)
            bottom = ttk.Frame(outer)
            bottom.pack(fill=tk.X)
            ttk.Label(bottom, textvariable=self.status_var, anchor=tk.W).pack(
                side=tk.LEFT, fill=tk.X, expand=True, padx=(2, 8)
            )
            self.patch_btn = ttk.Button(bottom, text="Patch", command=self._on_patch, width=11)
            self.patch_btn.pack(side=tk.RIGHT, padx=(6, 0))
            self.download_btn = ttk.Button(bottom, text="Download", command=self._on_download, width=11)
            self.download_btn.pack(side=tk.RIGHT, padx=(6, 0))
            self.cancel_btn = ttk.Button(bottom, text="Cancel", command=self._on_cancel, width=11)
            self.cancel_btn.pack(side=tk.RIGHT)

            self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        def _set_status(self, text: str) -> None:
            self.root.after(0, lambda t=text: self.status_var.set(t))

        def _set_busy(self, busy: bool) -> None:
            def _apply() -> None:
                self.busy = busy
                state = tk.DISABLED if busy else tk.NORMAL
                self.browse_btn.configure(state=state)
                self.download_btn.configure(state=state)
                self.patch_btn.configure(state=state)
                self.ref_entry.configure(state=state)
            self.root.after(0, _apply)

        def _current_query(self) -> str:
            if self._filter_placeholder_active:
                return ""
            return self.filter_var.get()

        def _on_filter_focus_in(self, _event) -> None:
            if self._filter_placeholder_active:
                self._filter_placeholder_active = False
                self.filter_entry.delete(0, tk.END)

        def _on_filter_focus_out(self, _event) -> None:
            if not self.filter_var.get().strip():
                self._filter_placeholder_active = True
                self.filter_entry.delete(0, tk.END)
                self.filter_entry.insert(0, "Filter maps...")

        def _on_filter_change(self) -> None:
            if self._filter_placeholder_active:
                return
            self._populate_tree()

        def _toggle_dropdown(self) -> None:
            self.dropdown_open = not self.dropdown_open
            if self.dropdown_open:
                self.tree_container.pack(fill=tk.BOTH, expand=True)
                self.toggle_btn.configure(text="▲")
            else:
                self.tree_container.pack_forget()
                self.toggle_btn.configure(text="▼")

        def _format_node_text(self, nid: str) -> str:
            glyph = CHECK_GLYPHS[self.selection.node_state(nid)]
            return f"{glyph}  {self.catalog.nodes[nid].name}"

        def _populate_tree(self) -> None:
            open_ids = {iid for iid in self._all_tree_items() if self.tree.item(iid, "open")}
            self.tree.delete(*self.tree.get_children())
            query = self._current_query()
            visible = self.selection.filter_visible(query)
            auto_expand = bool(_normalize_text(query))

            def insert(parent_iid: str, nid: str) -> None:
                if nid not in visible:
                    return
                node = self.catalog.nodes[nid]
                should_open = auto_expand or (nid in open_ids)
                self.tree.insert(
                    parent_iid,
                    tk.END,
                    iid=nid,
                    text=self._format_node_text(nid),
                    open=should_open,
                )
                for cid in node.children:
                    insert(nid, cid)

            for rid in self.catalog.roots:
                insert("", rid)

        def _all_tree_items(self) -> list[str]:
            out: list[str] = []
            stack = list(self.tree.get_children())
            while stack:
                iid = stack.pop()
                out.append(iid)
                stack.extend(self.tree.get_children(iid))
            return out

        def _refresh_check_glyphs(self) -> None:
            for iid in self._all_tree_items():
                if iid in self.catalog.nodes:
                    self.tree.item(iid, text=self._format_node_text(iid))

        def _on_tree_click(self, event) -> str | None:
            elem = self.tree.identify_element(event.x, event.y)
            iid = self.tree.identify_row(event.y)
            if not iid:
                return None
            # Let Tk's native disclosure triangle expand/collapse.
            if "indicator" in elem:
                return None
            self.selection.toggle(iid)
            self._refresh_check_glyphs()
            self.tree.selection_set(iid)
            return "break"

        def _on_tree_space(self, _event) -> str:
            sel = self.tree.selection()
            if sel:
                self.selection.toggle(sel[0])
                self._refresh_check_glyphs()
            return "break"

        def _start_catalog_refresh(self) -> None:
            def worker() -> None:
                cat = load_or_fetch_catalog(self.cache_dir, allow_network=True)

                def _swap() -> None:
                    prev_checked = self.selection._checked_leaves.intersection(cat.nodes.keys())
                    self.catalog = cat
                    self.selection = SelectionState(cat)
                    self.selection._checked_leaves.update(prev_checked)
                    self._populate_tree()

                self.root.after(0, _swap)

            threading.Thread(target=worker, daemon=True).start()

        def _on_browse(self) -> None:
            picked = filedialog.askopenfilename(
                title="Select reference QY8 SD image",
                filetypes=[("Disk images", "*.img *.IMG"), ("All files", "*.*")],
            )
            if not picked:
                return
            self.ref_path_var.set(picked)
            self._set_status("Inspecting reference image...")

            def worker() -> None:
                try:
                    info = inspect_reference_image(Path(picked))
                    self.ref_info = info
                    label = info["db_info"] or info["clarion_id"] or "QY8 SD"
                    self._set_status(f"Ready — {label} ({_fmt_bytes(info['size_bytes'])})")
                except Exception as exc:
                    self.ref_info = None
                    self._set_status(f"Invalid reference image: {exc}")

            threading.Thread(target=worker, daemon=True).start()

        def _on_download(self) -> None:
            if self.busy:
                return
            targets = self.selection.minimal_pbf_targets()
            if not targets:
                messagebox.showinfo("No map selected", "Select at least one country or region first.")
                return
            self.cancel_event.clear()
            self._set_busy(True)

            def worker() -> None:
                try:
                    download_pbfs(targets, self.cache_dir, self._set_status, self.cancel_event)
                    self._set_status(f"Ready — downloaded {len(targets)} map extract(s)")
                except CancelledError:
                    self._set_status("Download cancelled")
                except Exception as exc:
                    self._set_status(f"Download error: {exc}")
                finally:
                    self._set_busy(False)

            threading.Thread(target=worker, daemon=True).start()

        def _on_patch(self) -> None:
            if self.busy:
                return
            ref_str = self.ref_path_var.get().strip()
            if not ref_str:
                messagebox.showinfo("Missing reference image", "Select a reference QY8 SD .img file first.")
                return
            ref_img = Path(ref_str)
            targets = self.selection.minimal_pbf_targets()
            if not targets:
                messagebox.showinfo("No map selected", "Select at least one country or region first.")
                return

            missing = [n for n in targets if not (pbf_cache_path(self.cache_dir, n).is_file() and pbf_cache_path(self.cache_dir, n).stat().st_size > 0)]
            if missing:
                names = ", ".join(n.name for n in missing[:5])
                if len(missing) > 5:
                    names += f", ... (+{len(missing) - 5})"
                if not messagebox.askyesno(
                    "Download required",
                    f"Download {len(missing)} missing OSM extract(s) ({names}) before patching?",
                ):
                    return

            out_str = filedialog.asksaveasfilename(
                title="Save patched QY8 SD image",
                defaultextension=".img",
                filetypes=[("Disk images", "*.img"), ("All files", "*.*")],
            )
            if not out_str:
                return
            out_img = Path(out_str)
            try:
                validate_output_path(ref_img, out_img)
            except ValueError as exc:
                messagebox.showerror("Invalid output path", str(exc))
                return

            self.cancel_event.clear()
            self._set_busy(True)

            def worker() -> None:
                try:
                    pbf_paths = download_pbfs(targets, self.cache_dir, self._set_status, self.cancel_event)
                    run_patch_pipeline(
                        ref_img,
                        out_img,
                        targets,
                        pbf_paths,
                        self._set_status,
                        self.cancel_event,
                        self.proc_holder,
                    )
                except CancelledError:
                    self._set_status("Patch cancelled")
                except Exception as exc:
                    self._set_status(f"Patch error: {exc}")
                finally:
                    self._set_busy(False)

            threading.Thread(target=worker, daemon=True).start()

        def _on_cancel(self) -> None:
            if self.busy:
                self.cancel_event.set()
                if self.proc_holder:
                    try:
                        self.proc_holder[0].terminate()
                    except Exception:
                        pass
                self._set_status("Cancelling...")
            else:
                self._on_close()

        def _on_close(self) -> None:
            self.cancel_event.set()
            if self.proc_holder:
                try:
                    self.proc_holder[0].terminate()
                except Exception:
                    pass
            self.root.destroy()

    root = tk.Tk()
    MapBuilderApp(root)
    root.mainloop()
    return 0


# ---------------------------------------------------------------------------
# Headless selftest (no Tk window, no external network)
# ---------------------------------------------------------------------------

def run_selftest() -> int:
    passed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"FAIL {name}: {detail}")
        passed += 1

    # 1. parse_geofabrik_index: lifts countries to roots and propagates iso2.
    sample_index = {
        "type": "FeatureCollection",
        "features": [
            {"properties": {"id": "europe", "name": "Europe", "urls": {"pbf": "http://x/eu.pbf"}}},
            {"properties": {"id": "south-america", "name": "South America", "urls": {"pbf": "http://x/sa.pbf"}}},
            {"properties": {"id": "portugal", "parent": "europe", "name": "Portugal", "iso3166-1:alpha2": ["PT"], "urls": {"pbf": "http://x/pt.pbf"}}},
            {"properties": {"id": "spain", "parent": "europe", "name": "Spain", "iso3166-1:alpha2": ["ES"], "urls": {"pbf": "http://x/es.pbf"}}},
            {"properties": {"id": "brazil", "parent": "south-america", "name": "Brazil", "iso3166-1:alpha2": ["BR"], "urls": {"pbf": "http://x/br.pbf"}}},
            {"properties": {"id": "sudeste", "parent": "brazil", "name": "Sudeste", "urls": {"pbf": "http://x/se.pbf"}}},
            {"properties": {"id": "sao-paulo", "parent": "sudeste", "name": "São Paulo", "urls": {"pbf": "http://x/sp.pbf"}}},
            {"properties": {"id": "minas-gerais", "parent": "sudeste", "name": "Minas Gerais", "urls": {"pbf": "http://x/mg.pbf"}}},
        ],
    }
    cat = parse_geofabrik_index(sample_index)
    check(
        "parse_roots_lifted",
        cat.roots == ["brazil", "portugal", "spain"],
        str(cat.roots),
    )
    check(
        "parse_iso2_inherited",
        cat.nodes["sao-paulo"].iso2 == "BR" and cat.nodes["sudeste"].iso2 == "BR",
        str(cat.nodes["sao-paulo"].iso2),
    )

    # 2. SelectionState tri-state toggle (unchecked -> partial -> checked -> unchecked).
    sel = SelectionState(cat)
    check("sel_initial_unchecked", sel.node_state("brazil") == "unchecked")
    sel.toggle("sao-paulo")
    check(
        "sel_partial_parent",
        sel.node_state("sao-paulo") == "checked"
        and sel.node_state("sudeste") == "partial"
        and sel.node_state("brazil") == "partial",
    )
    sel.toggle("minas-gerais")
    check(
        "sel_full_parent",
        sel.node_state("sudeste") == "checked" and sel.node_state("brazil") == "checked",
    )
    sel.toggle("brazil")
    check("sel_uncheck_all", sel.node_state("sao-paulo") == "unchecked")

    # 3. minimal_pbf_targets collapses fully-checked parent with PBF URL.
    sel.toggle("brazil")
    sel.toggle("portugal")
    targets = [n.id for n in sel.minimal_pbf_targets()]
    check("minimal_targets_collapsed", targets == ["brazil", "portugal"], str(targets))
    sel.toggle("minas-gerais")
    targets_partial = [n.id for n in sel.minimal_pbf_targets()]
    check(
        "minimal_targets_partial",
        targets_partial == ["sao-paulo", "portugal"],
        str(targets_partial),
    )
    check("selected_country_codes", sel.selected_country_codes() == ["BR", "PT"])

    # 4. Accent-insensitive filtering includes ancestors and descendants.
    vis = sel.filter_visible("sao paulo")
    check("filter_accent_insensitive", vis == {"brazil", "sudeste", "sao-paulo"}, str(vis))

    # 5. win_to_wsl_path conversion & bundled backend priority.
    check(
        "win_to_wsl_drive",
        win_to_wsl_path(Path(r"C:\Users\demo\map.img")) == "/mnt/c/Users/demo/map.img",
    )
    app_dir = Path(r"C:\Program Files\OSM2Leaf")
    pairs = _candidate_native_backends(app_dir, is_frozen=True)
    check(
        "bundled_backend_first",
        pairs[0][0] == app_dir / "osm2clarion"
        and pairs[0][1][0] == app_dir / "python" / "python.exe"
        and Path(sys.executable) not in pairs[0][1],
        str(pairs[0]),
    )

    # 6. validate_output_path refuses overwriting reference image.
    with tempfile.TemporaryDirectory() as td:
        a = Path(td) / "a.img"
        b = Path(td) / "b.img"
        try:
            validate_output_path(a, a)
        except ValueError:
            passed += 1
        else:
            raise AssertionError("FAIL validate_output_same")
        validate_output_path(a, b)
        passed += 1

    # 7. download_pbfs via loopback HTTP server (streams, caches, cleans .part on cancel).
    payload = b"OSM-PBF-SYNTHETIC-" * 1024

    class _Handler(http.server.BaseHTTPRequestHandler):
        hits = 0

        def do_GET(self) -> None:
            _Handler.hits += 1
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, _fmt: str, *_args) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()
    try:
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            node = RegionNode("europe/portugal", "Portugal", None, f"http://127.0.0.1:{port}/pt.pbf", "PT")
            msgs: list[str] = []
            cancel = threading.Event()
            paths = download_pbfs([node], cdir, msgs.append, cancel)
            check("download_stream_ok", paths[0].read_bytes() == payload and _Handler.hits == 1)
            paths2 = download_pbfs([node], cdir, msgs.append, cancel)
            check("download_cache_skip", paths2 == paths and _Handler.hits == 1)
            node2 = RegionNode("europe/spain", "Spain", None, f"http://127.0.0.1:{port}/es.pbf", "ES")
            cancel.set()
            try:
                download_pbfs([node2], cdir, msgs.append, cancel)
            except CancelledError:
                part = pbf_cache_path(cdir, node2).with_name(pbf_cache_path(cdir, node2).name + ".part")
                check("download_cancel_clean", not part.exists())
            else:
                raise AssertionError("FAIL download_cancel_clean: did not raise")
    finally:
        server.shutdown()
        server.server_close()

    # 8. inspect_reference_image on a synthetic 2-partition QY8 image.
    with tempfile.TemporaryDirectory() as td:
        img = Path(td) / "ref.img"
        p0_lba = 64
        geom = qy8_map_pack._choose_fat32_geometry(1024 * 1024, 256 * 1024, min_clusters=16, align_sectors=8)
        with img.open("wb") as fh:
            pre = bytearray(p0_lba * qy8_sd.SECTOR)
            pre[0x1FE:0x200] = b"\x55\xaa"
            import struct

            struct.pack_into("<B3xB3xII", pre, 446, 0, 0x0C, p0_lba, geom["total_sectors"])
            struct.pack_into("<B3xB3xII", pre, 446 + 16, 0, 0x0C, p0_lba + geom["total_sectors"], 16)
            pre[0x200:0x20A] = b"CLARION ID"
            pre[0x200 + 446 : 0x200 + 512] = pre[446:512]
            fh.write(pre)
            b = qy8_map_pack.Fat32Builder(fh, p0_lba, geom)
            dv = b.mkdir(b.root_clus, "VER_INFO")
            b.add_file_bytes(dv, "DB_INFO.TXT", b"GEURX-30-106-100 | 0100 | 18-04\n")
            b.finalize()
            fh.seek((p0_lba + geom["total_sectors"] + 16) * qy8_sd.SECTOR - 1)
            fh.write(b"\x00")
        info = inspect_reference_image(img)
        check(
            "inspect_ref_image",
            info["clarion_id"] == "CLARION ID"
            and info["db_info"] == "GEURX-30-106-100"
            and info["partition_count"] == 2
            and info["lba1_synced"] is True,
            str(info),
        )

    print(f"qy8_map_gui selftest: {passed}/{passed} PASS")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Minimalist QY8 OSM map builder GUI")
    parser.add_argument("--selftest", action="store_true", help="Run headless synthetic tests")
    args = parser.parse_args(argv)
    if args.selftest:
        return run_selftest()
    return _run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
