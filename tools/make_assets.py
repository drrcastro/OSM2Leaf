#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate branded icons and Inno Setup wizard artwork (pure stdlib).

Produces:
  assets/osm2leaf.png          128x128 RGBA PNG (header emblem & Tk iconphoto)
  assets/osm2leaf.ico          multi-size PNG-in-ICO (16, 32, 48, 64, 256)
  installer/wizard_large.bmp   164x314 24-bit BMP (Inno Setup modern sidebar)
  installer/wizard_small.bmp   55x55 24-bit BMP (Inno Setup header emblem)

Usage:
  python tools/make_assets.py
  python tools/make_assets.py --selftest
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import struct
import sys
import zlib

REPO_ROOT = Path(__file__).resolve().parent.parent
ICO_SIZES: tuple[int, ...] = (16, 32, 48, 64, 256)
WIZARD_LARGE = (164, 314)
WIZARD_SMALL = (55, 55)


# ---------------------------------------------------------------------------
# Pure-stdlib PNG, ICO, and BMP encoders
# ---------------------------------------------------------------------------

def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def encode_png_rgba(w: int, h: int, rgba: bytes) -> bytes:
    """Encode a tightly packed RGBA buffer as an 8-bit RGBA PNG."""
    if len(rgba) != w * h * 4:
        raise ValueError(f"expected {w * h * 4} bytes, got {len(rgba)}")
    stride = w * 4
    raw = bytearray((stride + 1) * h)
    for y in range(h):
        dst = y * (stride + 1)
        raw[dst] = 0  # filter type None
        raw[dst + 1 : dst + 1 + stride] = rgba[y * stride : (y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def encode_ico_pngs(entries: list[tuple[int, bytes]]) -> bytes:
    """Encode ``[(size, png_bytes), ...]`` as a modern PNG-in-ICO file."""
    count = len(entries)
    out = bytearray(struct.pack("<HHH", 0, 1, count))
    offset = 6 + 16 * count
    blobs = bytearray()
    for sz, png in entries:
        dim_byte = 0 if sz >= 256 else sz
        out += struct.pack("<BBBBHHII", dim_byte, dim_byte, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    out += blobs
    return bytes(out)


def encode_bmp_rgb24(w: int, h: int, rgba: bytes) -> bytes:
    """Encode an RGBA buffer as a 24-bit uncompressed bottom-up BMP."""
    if len(rgba) != w * h * 4:
        raise ValueError(f"expected {w * h * 4} bytes, got {len(rgba)}")
    row_raw = w * 3
    row_pad = (-row_raw) % 4
    row_stride = row_raw + row_pad
    pix_size = row_stride * h
    file_size = 14 + 40 + pix_size
    header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, 54)
    dib = struct.pack("<IIIHHIIIIII", 40, w, h, 1, 24, 0, pix_size, 2835, 2835, 0, 0)
    pix = bytearray(pix_size)
    for y in range(h):
        src_y = h - 1 - y
        dst = y * row_stride
        for x in range(w):
            si = (src_y * w + x) * 4
            di = dst + x * 3
            pix[di] = rgba[si + 2]      # B
            pix[di + 1] = rgba[si + 1]  # G
            pix[di + 2] = rgba[si]      # R
    return header + dib + bytes(pix)


# ---------------------------------------------------------------------------
# Vector SDF primitives & emblem renderer (4x supersampled)
# ---------------------------------------------------------------------------

def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _blend_pixel(
    buf: list[float], idx: int, r: float, g: float, b: float, a: float
) -> None:
    if a <= 0.0:
        return
    da = buf[idx + 3]
    out_a = a + da * (1.0 - a)
    if out_a <= 1e-6:
        return
    buf[idx] = (r * a + buf[idx] * da * (1.0 - a)) / out_a
    buf[idx + 1] = (g * a + buf[idx + 1] * da * (1.0 - a)) / out_a
    buf[idx + 2] = (b * a + buf[idx + 2] * da * (1.0 - a)) / out_a
    buf[idx + 3] = out_a


def _sdf_rounded_rect(x: float, y: float, cx: float, cy: float, hw: float, hh: float, r: float) -> float:
    qx = abs(x - cx) - hw + r
    qy = abs(y - cy) - hh + r
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def _point_in_poly(x: float, y: float, pts: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _dist_to_segment(x: float, y: float, x0: float, y0: float, x1: float, y1: float) -> float:
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy
    if l2 == 0.0:
        return math.hypot(x - x0, y - y0)
    t = _clamp(((x - x0) * dx + (y - y0) * dy) / l2)
    return math.hypot(x - (x0 + t * dx), y - (y0 + t * dy))


def _sdf_poly(x: float, y: float, pts: list[tuple[float, float]]) -> float:
    best = 1e9
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        d = _dist_to_segment(x, y, x0, y0, x1, y1)
        if d < best:
            best = d
    return -best if _point_in_poly(x, y, pts) else best


def _sample_emblem(nx: float, ny: float) -> tuple[float, float, float, float]:
    """Sample normalized emblem coordinates ``[0..1] x [0..1]`` -> RGBA floats."""
    # Deep teal/emerald rounded-square badge with subtle diagonal gradient.
    d_badge = _sdf_rounded_rect(nx, ny, 0.5, 0.5, 0.455, 0.455, 0.21)
    if d_badge > 0.02:
        return 0.0, 0.0, 0.0, 0.0

    t = _clamp(0.42 * nx + 0.58 * ny)
    bg_r = _lerp(10.0, 14.0, t)
    bg_g = _lerp(64.0, 126.0, t)
    bg_b = _lerp(72.0, 96.0, t)

    # Subtle inner radial highlight.
    glow = _clamp(1.0 - math.hypot(nx - 0.34, ny - 0.28) / 0.62)
    bg_r += glow * 14.0
    bg_g += glow * 34.0
    bg_b += glow * 26.0

    alpha = _clamp(0.5 - d_badge * 120.0)
    r, g, b = bg_r, bg_g, bg_b

    # Crisp border ring inside the rounded badge.
    d_ring = abs(d_badge + 0.022)
    if d_ring < 0.012:
        ring_a = _clamp(1.0 - d_ring / 0.012) * 0.24
        r = _lerp(r, 190.0, ring_a)
        g = _lerp(g, 248.0, ring_a)
        b = _lerp(b, 228.0, ring_a)

    # Subtle curved road arc across lower half of badge.
    road_dist = abs(math.hypot(nx - 0.52, ny - 0.96) - 0.42)
    if ny > 0.54 and road_dist < 0.020:
        ra = _clamp(1.0 - road_dist / 0.020) * 0.16
        r = _lerp(r, 220.0, ra)
        g = _lerp(g, 255.0, ra)
        b = _lerp(b, 240.0, ra)

    # Clean symmetrical leaf silhouette tilted upward-right (from bottom-left to top-right).
    # Rotate coordinates around (0.50, 0.50) by +45 deg so local +x points to (1, -1).
    lx = (nx - 0.50) * 0.7071 - (ny - 0.50) * 0.7071
    ly = (nx - 0.50) * 0.7071 + (ny - 0.50) * 0.7071
    u = (lx + 0.34) / 0.68
    if 0.0 < u < 1.0:
        half_w = 0.255 * (math.sin(math.pi * u) ** 0.85)
        d_leaf = abs(ly) - half_w
    else:
        tip_x = -0.34 if u <= 0.0 else 0.34
        d_leaf = math.hypot(lx - tip_x, ly)

    if d_leaf < 0.018:
        la = _clamp(0.5 - d_leaf * 110.0)
        lt = _clamp(u)
        leaf_r = _lerp(34.0, 128.0, lt)
        leaf_g = _lerp(188.0, 242.0, lt)
        leaf_b = _lerp(122.0, 174.0, lt)
        r = _lerp(r, leaf_r, la)
        g = _lerp(g, leaf_g, la)
        b = _lerp(b, leaf_b, la)

    # Crisp white navigation arrow pointing toward the leaf tip (top-right).
    arrow_pts = [
        (0.68, 0.31),  # tip
        (0.49, 0.70),  # bottom corner
        (0.46, 0.53),  # inner notch
        (0.28, 0.49),  # left wing
    ]
    d_arrow = _sdf_poly(nx, ny, arrow_pts)
    if d_arrow < 0.025:
        # Soft drop shadow under the arrow.
        d_sh = _sdf_poly(nx - 0.012, ny - 0.018, arrow_pts)
        if d_sh < 0.026:
            sa = _clamp(0.5 - d_sh * 30.0) * 0.26
            r = _lerp(r, 6.0, sa)
            g = _lerp(g, 38.0, sa)
            b = _lerp(b, 38.0, sa)
        aa = _clamp(0.5 - d_arrow * 120.0)
        ar = _lerp(255.0, 228.0, _clamp((ny - 0.31) / 0.39))
        ag = _lerp(255.0, 249.0, _clamp((ny - 0.31) / 0.39))
        ab = _lerp(255.0, 242.0, _clamp((ny - 0.31) / 0.39))
        r = _lerp(r, ar, aa)
        g = _lerp(g, ag, aa)
        b = _lerp(b, ab, aa)

    return _clamp(r, 0.0, 255.0), _clamp(g, 0.0, 255.0), _clamp(b, 0.0, 255.0), alpha


def render_icon_rgba(size: int, *, samples: int = 2) -> bytes:
    """Render the OSM2Leaf emblem as an RGBA byte buffer of ``size x size``."""
    out = bytearray(size * size * 4)
    inv_s = 1.0 / samples
    inv_n2 = 1.0 / (samples * samples)
    for y in range(size):
        for x in range(size):
            sr = sg = sb = sa = 0.0
            for sy in range(samples):
                ny = (y + (sy + 0.5) * inv_s) / size
                for sx in range(samples):
                    nx = (x + (sx + 0.5) * inv_s) / size
                    pr, pg, pb, pa = _sample_emblem(nx, ny)
                    sr += pr * pa
                    sg += pg * pa
                    sb += pb * pa
                    sa += pa
            avg_a = sa * inv_n2
            idx = (y * size + x) * 4
            if avg_a > 1e-6:
                out[idx] = int(round(_clamp(sr / sa, 0.0, 255.0)))
                out[idx + 1] = int(round(_clamp(sg / sa, 0.0, 255.0)))
                out[idx + 2] = int(round(_clamp(sb / sa, 0.0, 255.0)))
                out[idx + 3] = int(round(_clamp(avg_a * 255.0, 0.0, 255.0)))
    return bytes(out)


def render_wizard_large_rgba(w: int = WIZARD_LARGE[0], h: int = WIZARD_LARGE[1]) -> bytes:
    """Render the 164x314 modern Inno Setup sidebar banner."""
    buf = [0.0] * (w * h * 4)
    for y in range(h):
        ny = y / h
        for x in range(w):
            nx = x / w
            t = _clamp(0.35 * nx + 0.65 * ny)
            r = _lerp(11.0, 10.0, t)
            g = _lerp(56.0, 104.0, t)
            b = _lerp(66.0, 82.0, t)
            # Subtle cartographic grid lines.
            gx = abs(((x + 12) % 28) - 14)
            gy = abs(((y + 10) % 28) - 14)
            if gx == 0 or gy == 0:
                r = _lerp(r, 120.0, 0.08)
                g = _lerp(g, 220.0, 0.08)
                b = _lerp(b, 200.0, 0.08)
            # Subtle sweeping road highlight across the bottom third.
            road_y = h * (0.86 - 0.14 * math.sin(nx * math.pi * 0.9))
            dr = abs(y - road_y)
            if dr < 5.0:
                ra = _clamp(1.0 - dr / 5.0) * 0.22
                r = _lerp(r, 160.0, ra)
                g = _lerp(g, 245.0, ra)
                b = _lerp(b, 212.0, ra)
            # Subtle right-edge accent stripe separating banner from wizard page.
            if x >= w - 2:
                r = _lerp(r, 82.0, 0.45)
                g = _lerp(g, 220.0, 0.45)
                b = _lerp(b, 164.0, 0.45)
            idx = (y * w + x) * 4
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            buf[idx + 3] = 1.0

    # Composite centered emblem into upper-middle area.
    em_size = 104
    em_rgba = render_icon_rgba(em_size, samples=2)
    ox = (w - em_size) // 2
    oy = 78
    for y in range(em_size):
        dy = oy + y
        if not (0 <= dy < h):
            continue
        for x in range(em_size):
            dx = ox + x
            if not (0 <= dx < w):
                continue
            si = (y * em_size + x) * 4
            sa = em_rgba[si + 3] / 255.0
            if sa > 0.0:
                _blend_pixel(buf, (dy * w + dx) * 4, em_rgba[si], em_rgba[si + 1], em_rgba[si + 2], sa)

    out = bytearray(w * h * 4)
    for i in range(w * h):
        idx = i * 4
        out[idx] = int(round(_clamp(buf[idx], 0.0, 255.0)))
        out[idx + 1] = int(round(_clamp(buf[idx + 1], 0.0, 255.0)))
        out[idx + 2] = int(round(_clamp(buf[idx + 2], 0.0, 255.0)))
        out[idx + 3] = 255
    return bytes(out)


def render_wizard_small_rgba(w: int = WIZARD_SMALL[0], h: int = WIZARD_SMALL[1]) -> bytes:
    """Render the 55x55 Inno Setup header emblem on a white matte."""
    em = render_icon_rgba(w, samples=2)
    out = bytearray(w * h * 4)
    for i in range(w * h):
        idx = i * 4
        a = em[idx + 3] / 255.0
        out[idx] = int(round(em[idx] * a + 255.0 * (1.0 - a)))
        out[idx + 1] = int(round(em[idx + 1] * a + 255.0 * (1.0 - a)))
        out[idx + 2] = int(round(em[idx + 2] * a + 255.0 * (1.0 - a)))
        out[idx + 3] = 255
    return bytes(out)


def generate_all(root: Path = REPO_ROOT) -> list[Path]:
    assets_dir = root / "assets"
    inst_dir = root / "installer"
    assets_dir.mkdir(parents=True, exist_ok=True)
    inst_dir.mkdir(parents=True, exist_ok=True)

    # 128x128 PNG (used by Tk iconphoto & header).
    png_128 = encode_png_rgba(128, 128, render_icon_rgba(128, samples=3))
    p_png = assets_dir / "osm2leaf.png"
    p_png.write_bytes(png_128)

    # Multi-size PNG-in-ICO.
    ico_entries: list[tuple[int, bytes]] = []
    for sz in ICO_SIZES:
        s = 2 if sz >= 64 else 4
        ico_entries.append((sz, encode_png_rgba(sz, sz, render_icon_rgba(sz, samples=s))))
    p_ico = assets_dir / "osm2leaf.ico"
    p_ico.write_bytes(encode_ico_pngs(ico_entries))

    # Inno Setup wizard BMPs.
    p_large = inst_dir / "wizard_large.bmp"
    p_large.write_bytes(encode_bmp_rgb24(WIZARD_LARGE[0], WIZARD_LARGE[1], render_wizard_large_rgba()))

    p_small = inst_dir / "wizard_small.bmp"
    p_small.write_bytes(encode_bmp_rgb24(WIZARD_SMALL[0], WIZARD_SMALL[1], render_wizard_small_rgba()))

    return [p_png, p_ico, p_large, p_small]


# ---------------------------------------------------------------------------
# Fast self-test (verifies encoders + committed assets)
# ---------------------------------------------------------------------------

def run_selftest() -> int:
    passed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"FAIL {name}: {detail}")
        passed += 1

    # 1. Synthetic PNG / ICO / BMP encoder round-trip header checks.
    tiny = bytes([16, 120, 96, 255] * 16)
    png = encode_png_rgba(4, 4, tiny)
    check("png_magic", png[:8] == b"\x89PNG\r\n\x1a\n")
    pw, ph = struct.unpack(">II", png[16:24])
    check("png_dims", (pw, ph) == (4, 4), str((pw, ph)))

    ico = encode_ico_pngs([(16, png), (256, png)])
    check("ico_header", struct.unpack_from("<HHH", ico, 0) == (0, 1, 2))
    check("ico_256_zero_dim", ico[6 + 16] == 0 and ico[6 + 17] == 0)

    bmp = encode_bmp_rgb24(4, 4, tiny)
    check("bmp_magic", bmp[:2] == b"BM")
    bw, bh, _pl, bpp = struct.unpack_from("<iiHH", bmp, 18)
    check("bmp_dims_bpp", (bw, bh, bpp) == (4, 4, 24), str((bw, bh, bpp)))

    # 2. Verify committed branded assets exist with exact headers & sizes.
    p_png = REPO_ROOT / "assets" / "osm2leaf.png"
    p_ico = REPO_ROOT / "assets" / "osm2leaf.ico"
    p_large = REPO_ROOT / "installer" / "wizard_large.bmp"
    p_small = REPO_ROOT / "installer" / "wizard_small.bmp"
    for p in (p_png, p_ico, p_large, p_small):
        check(f"exists_{p.name}", p.is_file() and p.stat().st_size > 100, str(p))

    png_b = p_png.read_bytes()
    check("asset_png_128", png_b[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", png_b[16:24]) == (128, 128))
    ico_b = p_ico.read_bytes()
    check("asset_ico_5sizes", struct.unpack_from("<HHH", ico_b, 0) == (0, 1, len(ICO_SIZES)))
    lg_b = p_large.read_bytes()
    check(
        "asset_wizard_large_bmp",
        lg_b[:2] == b"BM" and struct.unpack_from("<iiHH", lg_b, 18) == (WIZARD_LARGE[0], WIZARD_LARGE[1], 1, 24),
    )
    sm_b = p_small.read_bytes()
    check(
        "asset_wizard_small_bmp",
        sm_b[:2] == b"BM" and struct.unpack_from("<iiHH", sm_b, 18) == (WIZARD_SMALL[0], WIZARD_SMALL[1], 1, 24),
    )

    print(f"make_assets selftest: {passed}/{passed} PASS")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate OSM2Leaf icons and Inno Setup wizard artwork")
    ap.add_argument("--selftest", action="store_true", help="Verify encoders and generated assets")
    args = ap.parse_args(argv)
    if args.selftest:
        return run_selftest()
    paths = generate_all()
    for p in paths:
        print(f"wrote {p.relative_to(REPO_ROOT)} ({p.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
