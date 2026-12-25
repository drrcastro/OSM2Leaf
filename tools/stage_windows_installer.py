#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage a self-contained Windows directory for the Inno Setup wizard.

Assembles ``<stage>/`` with:
  - ``OSM2LeafMapBuilder.exe`` (from ``dist/OSM2LeafMapBuilder.exe``)
  - ``python/`` — official relocatable Windows Embeddable Python 3.12 with
    pinned ``osm2clarion`` wheels (``osmium``, ``shapely``, ``numpy``)
  - ``osm2clarion/`` — pinned upstream checkout patched for native Windows
    and QY8 ``X08-03`` via ``tools/patch_osm2clarion.py``

No WSL2, Docker, or system Python is required on the end user's PC.

Usage:
  python tools/stage_windows_installer.py --stage installer/stage
  python tools/stage_windows_installer.py --selftest
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import patch_osm2clarion  # noqa: E402

EMBED_PYTHON_VERSION = "3.12.10"
EMBED_PYTHON_URL = (
    f"https://www.python.org/ftp/python/{EMBED_PYTHON_VERSION}/"
    f"python-{EMBED_PYTHON_VERSION}-embed-amd64.zip"
)
OSM2CLARION_REPO = "https://github.com/albertbm/osm2clarion.git"
PINNED_DEPS: tuple[str, ...] = (
    "osmium==4.3.2",
    "shapely==2.2.0",
    "numpy==2.5.4",
)
_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")


def validate_version(version: str) -> str:
    """Validate an installer version string (e.g. ``0.1.0`` or ``0.1.0-dev``)."""
    v = version.strip()
    if v.startswith("v"):
        v = v[1:]
    if not _VERSION_RE.match(v):
        raise ValueError(f"invalid version string: {version!r}")
    return v


def configure_embed_pth(pth_path: Path) -> None:
    """Update ``python312._pth`` to enable ``Lib\\site-packages``, osm2clarion paths, and ``import site``."""
    required = (
        r"Lib\site-packages",
        r"..\osm2clarion",
        r"..\osm2clarion\tools",
    )
    req_norm = {r.replace("/", "\\").lower(): r for r in required}
    lines = pth_path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    seen: set[str] = set()
    saw_import_site = False
    for line in lines:
        stripped = line.strip()
        key = stripped.replace("/", "\\").lower()
        if key in req_norm:
            seen.add(key)
            out.append(req_norm[key])
        elif stripped in ("#import site", "import site"):
            saw_import_site = True
            out.append("import site")
        else:
            out.append(line)
    missing = [r for k, r in req_norm.items() if k not in seen]
    if missing:
        insert_at = len(out) - 1 if (out and out[-1] == "import site") else len(out)
        for offset, item in enumerate(missing):
            out.insert(insert_at + offset, item)
    if not saw_import_site:
        out.append("import site")
    pth_path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


def write_hide_console_sitecustomize(site_packages: Path) -> Path:
    """Write a ``sitecustomize.py`` that hides child console windows when requested.

    Activated only when ``OSM2LEAF_HIDE_CONSOLE=1`` on Windows, so command-line
    runs outside the GUI behave identically to standard Python.
    """
    site_packages.mkdir(parents=True, exist_ok=True)
    target = site_packages / "sitecustomize.py"
    code = (
        "# SPDX-License-Identifier: GPL-3.0-or-later\n"
        '"""Suppress flashing console windows for subprocesses launched by OSM2Leaf GUI."""\n'
        "import os\n"
        "import subprocess\n"
        "import sys\n"
        "\n"
        "if sys.platform == 'win32' and os.environ.get('OSM2LEAF_HIDE_CONSOLE') == '1':\n"
        "    _orig_popen_init = subprocess.Popen.__init__\n"
        "    _no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)\n"
        "\n"
        "    def _patched_popen_init(self, *args, **kwargs):\n"
        "        flags = kwargs.get('creationflags', 0) or 0\n"
        "        kwargs['creationflags'] = flags | _no_window\n"
        "        return _orig_popen_init(self, *args, **kwargs)\n"
        "\n"
        "    subprocess.Popen.__init__ = _patched_popen_init\n"
    )
    target.write_text(code, encoding="utf-8", newline="\n")
    return target


def _download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "OSM2Leaf-InstallerBuilder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out, length=256 * 1024)


def stage_installer(
    stage_dir: Path,
    exe_path: Path,
    *,
    osm2clarion_dir: Path | None = None,
    extras_exe: Path | None = None,
    skip_smoke: bool = False,
) -> None:
    if not exe_path.is_file():
        raise FileNotFoundError(f"GUI executable not found: {exe_path}")

    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    # 1. Copy standalone GUI executable (and optional native Rust qy8-extras.exe).
    shutil.copy2(exe_path, stage_dir / "OSM2LeafMapBuilder.exe")
    if extras_exe is not None and extras_exe.is_file():
        shutil.copy2(extras_exe, stage_dir / "qy8-extras.exe")
        print(f"Bundled native extras engine: {extras_exe}")

    # 2. Fetch and extract official Windows Embeddable Python 3.12.
    py_dir = stage_dir / "python"
    py_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        zip_path = Path(td) / "python-embed.zip"
        print(f"Downloading {EMBED_PYTHON_URL}...")
        _download_file(EMBED_PYTHON_URL, zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(py_dir)

    site_packages = py_dir / "Lib" / "site-packages"
    site_packages.mkdir(parents=True, exist_ok=True)
    pth_files = sorted(py_dir.glob("python*._pth"))
    if not pth_files:
        raise RuntimeError(f"no python*._pth file found in {py_dir}")
    configure_embed_pth(pth_files[0])

    # 3. Install pinned win_amd64 binary wheels into relocatable site-packages.
    pip_cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-warn-script-location",
        "--only-binary=:all:",
        "--python-version",
        "3.12",
        "--platform",
        "win_amd64",
        "--implementation",
        "cp",
        "--target",
        str(site_packages),
        *PINNED_DEPS,
    ]
    print("Installing pinned wheels:", ", ".join(PINNED_DEPS))
    subprocess.run(pip_cmd, check=True)
    write_hide_console_sitecustomize(site_packages)

    # 4. Fetch pinned osm2clarion checkout, strip .git/tests, and apply patches.
    o2c_dst = stage_dir / "osm2clarion"
    if osm2clarion_dir is not None:
        shutil.copytree(
            osm2clarion_dir,
            o2c_dst,
            ignore=shutil.ignore_patterns(".git", ".venv", "tests", "build", "__pycache__"),
        )
    else:
        with tempfile.TemporaryDirectory() as td:
            clone_dir = Path(td) / "o2c"
            subprocess.run(
                ["git", "clone", "--no-checkout", OSM2CLARION_REPO, str(clone_dir)],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(clone_dir), "checkout", patch_osm2clarion.PINNED_COMMIT],
                check=True,
            )
            shutil.copytree(
                clone_dir,
                o2c_dst,
                ignore=shutil.ignore_patterns(".git", ".venv", "tests", "build", "__pycache__"),
            )

    applied, already = patch_osm2clarion.apply_patches(o2c_dst)
    ok, missing = patch_osm2clarion.check_patches(o2c_dst)
    print(f"osm2clarion patches: applied={len(applied)} already={len(already)} ok={len(ok)}")
    if missing:
        raise RuntimeError(f"missing osm2clarion patches after apply: {missing}")

    # 5. Smoke-test bundled relocatable Python on Windows.
    if not skip_smoke and sys.platform == "win32":
        py_exe = str(py_dir / "python.exe")
        smoke_env = {**os.environ, "PYTHONUTF8": "1"}
        subprocess.run(
            [py_exe, "-c", "import importlib.metadata as m, osmium, shapely, numpy; print('wheels OK:', m.version('osmium'), shapely.__version__, numpy.__version__)"],
            env=smoke_env,
            check=True,
        )
        subprocess.run(
            [py_exe, str(o2c_dst / "build.py"), "--help"],
            env=smoke_env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [py_exe, str(o2c_dst / "tools" / "osm_turns.py"), "--help"],
            env=smoke_env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        print("Bundled Python + osm2clarion smoke test: PASS")


def run_selftest() -> int:
    passed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"FAIL {name}: {detail}")
        passed += 1

    # 1. configure_embed_pth enables Lib\site-packages and import site idempotently.
    with tempfile.TemporaryDirectory() as td:
        pth = Path(td) / "python312._pth"
        pth.write_text("python312.zip\n.\n\n# Uncomment to run site.main() automatically\n#import site\n", encoding="utf-8")
        configure_embed_pth(pth)
        first = pth.read_text(encoding="utf-8")
        check("pth_has_site_packages", r"Lib\site-packages" in first, first)
        check("pth_has_o2c", r"..\osm2clarion" in first and r"..\osm2clarion\tools" in first, first)
        check("pth_before_import_site", first.index(r"..\osm2clarion\tools") < first.index("import site"), first)
        check("pth_uncommented_import_site", "\nimport site\n" in first and "#import site" not in first, first)
        configure_embed_pth(pth)
        second = pth.read_text(encoding="utf-8")
        check("pth_idempotent", first == second, f"{first!r} != {second!r}")

    # 2. validate_version accepts valid semver/tags and rejects invalid strings.
    check("version_plain", validate_version("0.1.0") == "0.1.0")
    check("version_tag_strip", validate_version("v1.2.3-rc.1") == "1.2.3-rc.1")
    try:
        validate_version("not-a-version")
    except ValueError:
        passed += 1
    else:
        raise AssertionError("FAIL version_rejects_bad")

    # 3. Pinned dependencies cover osmium, shapely, numpy.
    dep_names = {d.split("==", 1)[0] for d in PINNED_DEPS}
    check("pinned_deps_complete", dep_names == {"osmium", "shapely", "numpy"}, str(dep_names))

    # 4. write_hide_console_sitecustomize writes valid Python guarding CREATE_NO_WINDOW.
    with tempfile.TemporaryDirectory() as td:
        sc = write_hide_console_sitecustomize(Path(td) / "site-packages")
        src = sc.read_text(encoding="utf-8")
        compile(src, str(sc), "exec")
        check(
            "sitecustomize_hide_console",
            "OSM2LEAF_HIDE_CONSOLE" in src and "CREATE_NO_WINDOW" in src,
            src,
        )

    print(f"stage_windows_installer selftest: {passed}/{passed} PASS")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage relocatable Windows installer payload")
    parser.add_argument("--selftest", action="store_true", help="Run built-in synthetic tests")
    parser.add_argument("--stage", type=Path, default=Path("installer/stage"))
    parser.add_argument("--exe", type=Path, default=Path("dist/OSM2LeafMapBuilder.exe"))
    parser.add_argument("--extras-exe", type=Path, default=None)
    parser.add_argument("--osm2clarion-dir", type=Path, default=None)
    parser.add_argument("--skip-smoke", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return run_selftest()
    stage_installer(
        args.stage,
        args.exe,
        osm2clarion_dir=args.osm2clarion_dir,
        extras_exe=args.extras_exe,
        skip_smoke=args.skip_smoke,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
