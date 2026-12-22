#!/usr/bin/env python3
"""Pure-Python Windows CE ROM LZX decompressor (``ceDecompressROM``).

Standard library only. Decodes Windows CE 5/6/7 XIP compressed files and
``o32_rom`` sections using the ``u24`` block-offset table + 16-byte chunk
header (``window_size``, ``decompressed_size``, 8 reserved bytes) + LZX
verbatim/aligned/uncompressed blocks (``5b 80 80 8d`` streams).

Algorithm ported from ``leafsdtools_companion/patch/wince/lzx.go`` (GPL-3).

Usage:
  ce_lzx.py --selftest
"""

from __future__ import annotations

import argparse
import struct

_PRETREE_NUM_ELEMENTS = 20
_SECONDARY_NUM_ELEMENTS = 249
_ALIGNED_NUM_ELEMENTS = 8
_NUM_PRIMARY_LENGTHS = 7
_NUM_CHARS = 256
_MIN_MATCH = 2

_PRETREE_MAX_SYMBOLS = _PRETREE_NUM_ELEMENTS
_PRETREE_TABLE_BITS = 6
_PRETREE_MAX_CODEWORD = 16
_MAINTREE_MAX_SYMBOLS = _NUM_CHARS + (51 << 3)
_MAINTREE_TABLE_BITS = 11
_MAINTREE_MAX_CODEWORD = 16
_LENTREE_MAX_SYMBOLS = _SECONDARY_NUM_ELEMENTS
_LENTREE_TABLE_BITS = 10
_LENTREE_MAX_CODEWORD = 16
_ALIGNTREE_MAX_SYMBOLS = _ALIGNED_NUM_ELEMENTS
_ALIGNTREE_TABLE_BITS = 7
_ALIGNTREE_MAX_CODEWORD = 8

_LENTABLE_SAFETY = 64

_BLOCK_INVALID = 0
_BLOCK_VERBATIM = 1
_BLOCK_ALIGNED = 2
_BLOCK_UNCOMPRESSED = 3

_POSITION_SLOTS = (30, 32, 34, 36, 38, 42, 50, 66, 98, 162, 290)

_EXTRA_BITS = (
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8,
    9, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15, 16, 16,
    17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17,
)

_POSITION_BASE = (
    0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512,
    768, 1024, 1536, 2048, 3072, 4096, 6144, 8192, 12288, 16384, 24576, 32768,
    49152, 65536, 98304, 131072, 196608, 262144, 393216, 524288, 655360,
    786432, 917504, 1048576, 1179648, 1310720, 1441792, 1572864, 1703936,
    1835008, 1966080, 2097152,
)


class _Reader:
    __slots__ = ("data", "pos")

    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data = data
        self.pos = pos

    def read_byte(self) -> int:
        if self.pos < len(self.data):
            b = self.data[self.pos]
            self.pos += 1
            return b
        return 0

    def read_le(self, n: int) -> int:
        v = 0
        for k in range(n):
            if self.pos < len(self.data):
                v |= self.data[self.pos] << (8 * k)
                self.pos += 1
        return v

    def read_into(self, dst: bytearray, offset: int, length: int) -> None:
        avail = max(0, min(length, len(self.data) - self.pos))
        if avail:
            dst[offset : offset + avail] = self.data[self.pos : self.pos + avail]
            self.pos += avail


class _BitBuffer:
    __slots__ = ("buffer", "bits_left", "stream")

    def __init__(self, stream: _Reader) -> None:
        self.buffer = 0
        self.bits_left = 0
        self.stream = stream

    def reset(self) -> None:
        self.buffer = 0
        self.bits_left = 0

    def ensure_bits(self, bits: int) -> None:
        while self.bits_left < bits:
            lo = self.stream.read_byte()
            hi = self.stream.read_byte()
            word = ((hi << 8) | lo) & 0xFFFF
            self.buffer = (self.buffer | (word << (16 - self.bits_left))) & 0xFFFFFFFF
            self.bits_left += 16

    def peek_bits(self, bits: int) -> int:
        return (self.buffer >> (32 - (bits & 0x1F))) & 0xFFFFFFFF

    def remove_bits(self, bits: int) -> None:
        self.buffer = (self.buffer << bits) & 0xFFFFFFFF
        self.bits_left -= bits

    def read_bits(self, bits: int) -> int:
        if bits <= 0:
            return 0
        self.ensure_bits(bits)
        ret = self.peek_bits(bits)
        self.remove_bits(bits)
        return ret


def _make_decode_table(nsyms: int, nbits: int, length: list[int], table: list[int]) -> bool:
    bit_num = 1
    pos = 0
    table_mask = 1 << nbits
    bit_mask = table_mask >> 1
    next_symbol = bit_mask

    while bit_num <= nbits:
        for sym in range(nsyms):
            if length[sym] == bit_num:
                leaf = pos
                pos += bit_mask
                if pos > table_mask:
                    return False
                for _ in range(bit_mask):
                    table[leaf] = sym
                    leaf += 1
        bit_mask >>= 1
        bit_num += 1

    if pos != table_mask:
        for sym in range(pos, table_mask):
            table[sym] = 0

        pos <<= 16
        table_mask <<= 16
        bit_mask = 1 << 15

        while bit_num <= 16:
            for sym in range(nsyms):
                if length[sym] == bit_num:
                    leaf = pos >> 16
                    for fill in range(bit_num - nbits):
                        if table[leaf] == 0:
                            table[next_symbol << 1] = 0
                            table[(next_symbol << 1) + 1] = 0
                            table[leaf] = next_symbol
                            next_symbol += 1
                        leaf = table[leaf] << 1
                        if (pos >> (15 - fill)) & 1:
                            leaf += 1
                    table[leaf] = sym
                    pos += bit_mask
                    if pos > table_mask:
                        return False
            bit_mask >>= 1
            bit_num += 1

    if pos == table_mask:
        return True
    return all(length[sym] == 0 for sym in range(nsyms))


def _read_huff_sym(table: list[int], lengths: list[int], nsyms: int, nbits: int,
                   bb: _BitBuffer, codeword: int) -> int:
    bb.ensure_bits(codeword)
    i = table[bb.peek_bits(nbits)]
    if i >= nsyms:
        j = 1 << (32 - nbits)
        while True:
            j >>= 1
            i <<= 1
            if bb.buffer & j:
                i |= 1
            if j == 0:
                return 0
            i = table[i]
            if i < nsyms:
                break
    bb.remove_bits(lengths[i])
    return i


def _le_uint(b: bytes, off: int, n: int) -> int:
    v = 0
    end = len(b)
    for k in range(n):
        idx = off + k
        if 0 <= idx < end:
            v |= b[idx] << (8 * k)
    return v


class _LZXDecoder:
    def __init__(self, window_bits: int) -> None:
        if window_bits < 15 or window_bits > 21:
            raise ValueError(f"unsupported LZX window size bits: {window_bits}")
        self.r0 = 1
        self.r1 = 1
        self.r2 = 1
        self.main_elements = _NUM_CHARS + (_POSITION_SLOTS[window_bits - 15] << 3)
        self.header_read = False
        self.block_type = _BLOCK_INVALID
        self.block_length = 0
        self.block_remaining = 0
        self.intel_filesize = 0
        self.intel_started = False

        self.pretree_table = [0] * ((1 << _PRETREE_TABLE_BITS) + (_PRETREE_MAX_SYMBOLS << 1))
        self.pretree_len = [0] * (_PRETREE_MAX_SYMBOLS + _LENTABLE_SAFETY)
        self.maintree_table = [0] * ((1 << _MAINTREE_TABLE_BITS) + (_MAINTREE_MAX_SYMBOLS << 1))
        self.maintree_len = [0] * (_MAINTREE_MAX_SYMBOLS + _LENTABLE_SAFETY)
        self.lentree_table = [0] * ((1 << _LENTREE_TABLE_BITS) + (_LENTREE_MAX_SYMBOLS << 1))
        self.lentree_len = [0] * (_LENTREE_MAX_SYMBOLS + _LENTABLE_SAFETY)
        self.aligntree_table = [0] * ((1 << _ALIGNTREE_TABLE_BITS) + (_ALIGNTREE_MAX_SYMBOLS << 1))
        self.aligntree_len = [0] * (_ALIGNTREE_MAX_SYMBOLS + _LENTABLE_SAFETY)

        self.window_size = 1 << window_bits
        self.window = bytearray(b"\xdc" * self.window_size)
        self.window_posn = 0

    def _read_lengths(self, lens: list[int], first: int, last: int, bb: _BitBuffer) -> None:
        for x in range(20):
            self.pretree_len[x] = bb.read_bits(4)
        _make_decode_table(_PRETREE_MAX_SYMBOLS, _PRETREE_TABLE_BITS, self.pretree_len, self.pretree_table)

        x = first
        while x < last:
            z = _read_huff_sym(
                self.pretree_table, self.pretree_len, _PRETREE_MAX_SYMBOLS,
                _PRETREE_TABLE_BITS, bb, _PRETREE_MAX_CODEWORD,
            )
            if z == 17:
                y = bb.read_bits(4) + 4
                for _ in range(y):
                    lens[x] = 0
                    x += 1
            elif z == 18:
                y = bb.read_bits(5) + 20
                for _ in range(y):
                    lens[x] = 0
                    x += 1
            elif z == 19:
                y = bb.read_bits(1) + 4
                z2 = _read_huff_sym(
                    self.pretree_table, self.pretree_len, _PRETREE_MAX_SYMBOLS,
                    _PRETREE_TABLE_BITS, bb, _PRETREE_MAX_CODEWORD,
                )
                val = (lens[x] + 17 - z2) % 17
                for _ in range(y):
                    lens[x] = val
                    x += 1
            else:
                lens[x] = (lens[x] + 17 - z) % 17
                x += 1

    def _decompress_block(self, bb: _BitBuffer) -> None:
        win = self.window
        wsize = self.window_size
        wpos = self.window_posn
        rem = self.block_remaining
        btype = self.block_type

        mt, ml = self.maintree_table, self.maintree_len
        lt, ll = self.lentree_table, self.lentree_len
        at, al = self.aligntree_table, self.aligntree_len
        r0, r1, r2 = self.r0, self.r1, self.r2

        while rem > 0:
            elem = _read_huff_sym(mt, ml, _MAINTREE_MAX_SYMBOLS, _MAINTREE_TABLE_BITS, bb, _MAINTREE_MAX_CODEWORD)
            if elem < _NUM_CHARS:
                win[wpos] = elem
                wpos += 1
                rem -= 1
                continue

            elem -= _NUM_CHARS
            match_len = elem & _NUM_PRIMARY_LENGTHS
            if match_len == _NUM_PRIMARY_LENGTHS:
                match_len += _read_huff_sym(
                    lt, ll, _LENTREE_MAX_SYMBOLS, _LENTREE_TABLE_BITS, bb, _LENTREE_MAX_CODEWORD
                )
            match_len += _MIN_MATCH

            slot = elem >> 3
            if slot > 2:
                extra = _EXTRA_BITS[slot]
                if btype == _BLOCK_ALIGNED and extra >= 3:
                    verbatim_bits = bb.read_bits(extra - 3) << 3
                    aligned_bits = _read_huff_sym(
                        at, al, _ALIGNTREE_MAX_SYMBOLS, _ALIGNTREE_TABLE_BITS, bb, _ALIGNTREE_MAX_CODEWORD
                    )
                else:
                    verbatim_bits = bb.read_bits(extra)
                    aligned_bits = 0
                match_off = _POSITION_BASE[slot] + verbatim_bits + aligned_bits - 2
                r2, r1, r0 = r1, r0, match_off
            elif slot == 0:
                match_off = r0
            elif slot == 1:
                match_off = r1
                r1, r0 = r0, match_off
            else:
                match_off = r2
                r2, r0 = r0, match_off

            rundest = wpos
            rem -= match_len

            if wpos >= match_off:
                runsrc = rundest - match_off
            else:
                runsrc = rundest + (wsize - match_off)
                copy_len = match_off - wpos
                if copy_len < match_len:
                    match_len -= copy_len
                    wpos += copy_len
                    for _ in range(copy_len):
                        win[rundest] = win[runsrc]
                        rundest += 1
                        runsrc += 1
                    runsrc = 0

            wpos += match_len
            for _ in range(match_len):
                win[rundest] = win[runsrc]
                rundest += 1
                runsrc += 1

        self.window_posn = wpos
        self.block_remaining = rem
        self.r0, self.r1, self.r2 = r0, r1, r2

    def _undo_e8(self, out: bytearray) -> None:
        out_len = len(out)
        if out_len < 10 or not self.intel_started:
            return
        file_size = self.intel_filesize
        i = 0
        limit = out_len - 10
        while i < limit:
            if out[i] == 0xE8:
                abs_val = struct.unpack_from("<i", out, i + 1)[0]
                if -i <= abs_val < file_size:
                    rel = (abs_val - i) if abs_val >= 0 else (abs_val + file_size)
                    struct.pack_into("<i", out, i + 1, rel)
                i += 5
            else:
                i += 1

    def decompress(self, reader: _Reader, in_len: int, out_len: int) -> bytes:
        bb = _BitBuffer(reader)
        start_pos = reader.pos
        end_pos = start_pos + in_len
        togo = out_len

        if not self.header_read:
            if bb.read_bits(1) == 1:
                hi = bb.read_bits(16)
                lo = bb.read_bits(16)
                self.intel_filesize = (hi << 16) | lo
            self.header_read = True

        while togo > 0:
            if self.block_remaining == 0:
                if self.block_type == _BLOCK_UNCOMPRESSED:
                    if self.block_length & 1:
                        reader.pos += 1
                    self.block_type = _BLOCK_INVALID
                    bb.reset()

                self.block_type = bb.read_bits(3)
                self.block_length = bb.read_bits(24)
                self.block_remaining = self.block_length

                if self.block_type == _BLOCK_ALIGNED:
                    for i in range(8):
                        self.aligntree_len[i] = bb.read_bits(3)
                    _make_decode_table(
                        _ALIGNTREE_MAX_SYMBOLS, _ALIGNTREE_TABLE_BITS,
                        self.aligntree_len, self.aligntree_table,
                    )

                if self.block_type in (_BLOCK_VERBATIM, _BLOCK_ALIGNED):
                    self._read_lengths(self.maintree_len, 0, 256, bb)
                    self._read_lengths(self.maintree_len, 256, self.main_elements, bb)
                    _make_decode_table(
                        _MAINTREE_MAX_SYMBOLS, _MAINTREE_TABLE_BITS,
                        self.maintree_len, self.maintree_table,
                    )
                    if self.maintree_len[0xE8] != 0:
                        self.intel_started = True
                    self._read_lengths(self.lentree_len, 0, _SECONDARY_NUM_ELEMENTS, bb)
                    _make_decode_table(
                        _LENTREE_MAX_SYMBOLS, _LENTREE_TABLE_BITS,
                        self.lentree_len, self.lentree_table,
                    )
                elif self.block_type == _BLOCK_UNCOMPRESSED:
                    if end_pos <= reader.pos + 4:
                        raise ValueError("truncated LZX uncompressed block header")
                    self.intel_started = True
                    bb.ensure_bits(16)
                    if bb.bits_left > 16:
                        reader.pos -= 2
                    self.r0 = reader.read_le(4)
                    self.r1 = reader.read_le(4)
                    self.r2 = reader.read_le(4)
                else:
                    raise ValueError(f"invalid LZX block type: {self.block_type}")

            if reader.pos > start_pos + in_len:
                if reader.pos > start_pos + in_len + 2 or bb.bits_left < 16:
                    raise ValueError("LZX input overrun")

            if self.block_remaining > togo:
                togo -= self.block_remaining
            else:
                togo = 0

            self.window_posn &= self.window_size - 1
            if self.window_posn + self.block_remaining > self.window_size:
                raise ValueError("LZX window overflow")

            if self.block_type in (_BLOCK_VERBATIM, _BLOCK_ALIGNED):
                try:
                    self._decompress_block(bb)
                except IndexError as exc:
                    raise ValueError(f"corrupt LZX stream: {exc}") from exc
            elif self.block_type == _BLOCK_UNCOMPRESSED:
                if reader.pos >= end_pos:
                    raise ValueError("LZX uncompressed block past EOF")
                reader.read_into(self.window, self.window_posn, self.block_remaining)
                self.window_posn += self.block_remaining
            else:
                raise ValueError(f"invalid LZX block type: {self.block_type}")

        if togo != 0:
            raise ValueError(f"LZX remaining byte mismatch: {togo}")

        start_wpos = self.window_posn if self.window_posn != 0 else self.window_size
        start_wpos -= out_len
        if start_wpos < 0 or start_wpos + out_len > len(self.window):
            raise ValueError("LZX output slice out of window bounds")

        out = bytearray(self.window[start_wpos : start_wpos + out_len])
        self._undo_e8(out)
        return bytes(out)


def bin_decompress_rom(buf: bytes, amount: int, max_output: int) -> bytes:
    """Decompress one WinCE ROM LZX chunk (16-byte header + LZX stream)."""
    if len(buf) < 16 or amount < 0:
        raise ValueError("truncated LZX chunk header")
    reader = _Reader(buf, 0)
    window_bits = reader.read_le(4)
    decomp_size = reader.read_le(4)
    reader.pos += 8  # reserved metadata words

    if decomp_size > max_output:
        raise ValueError(f"chunk decompressed size {decomp_size} exceeds buffer {max_output}")
    decoder = _LZXDecoder(window_bits)
    return decoder.decompress(reader, amount, decomp_size)


def ce_decompress_rom(buf: bytes, uncompressed_size: int, blocksize: int = 4096) -> bytes:
    """Decompress a full WinCE ROM ``FILESentry`` or ``o32_rom`` section."""
    if uncompressed_size == 0:
        return b""
    if len(buf) <= 2:
        raise ValueError("compressed ROM buffer too short")

    block_bits = 12 if blocksize == 4096 else 10
    first_u24 = _le_uint(buf, 0, 3)
    num_blocks = 2 if first_u24 == 0 else (((first_u24 - 1) >> block_bits) + 2)
    cur_pos = num_blocks * 3
    if cur_pos > len(buf):
        raise ValueError(f"LZX block table ({cur_pos} B) exceeds buffer ({len(buf)} B)")

    out = bytearray(uncompressed_size)
    out_pos = 0
    remaining = uncompressed_size
    in_table_pos = 3

    for _blk in range(1, num_blocks):
        if remaining == 0:
            break
        next_pos = _le_uint(buf, in_table_pos, 3)
        in_table_pos += 3
        if cur_pos > len(buf) or next_pos < cur_pos or out_pos > len(out):
            raise ValueError("invalid LZX block offset table")
        chunk = bin_decompress_rom(buf[cur_pos:], next_pos - cur_pos, remaining)
        out[out_pos : out_pos + len(chunk)] = chunk
        out_pos += len(chunk)
        remaining -= len(chunk)
        cur_pos = next_pos

    return bytes(out[:out_pos])


# ---------------------------------------------------------------------------
# Synthetic selftest
# ---------------------------------------------------------------------------


def _pack_uncompressed_lzx_chunk(payload: bytes, window_bits: int = 16) -> bytes:
    """Build a valid 16-byte-header LZX uncompressed-block chunk for testing."""
    # Bit stream (MSB-first within 16-bit LE words):
    #   1 bit: header flag = 0 (no E8)
    #   3 bits: block type = 3 (uncompressed)
    #   24 bits: block length = len(payload)
    # Total = 28 bits -> pad to 32 bits (two 16-bit LE words).
    n = len(payload)
    val = (0 << 31) | (_BLOCK_UNCOMPRESSED << 28) | ((n & 0xFFFFFF) << 4)
    w0 = (val >> 16) & 0xFFFF
    w1 = val & 0xFFFF
    stream = struct.pack("<HHIII", w0, w1, 1, 1, 1) + payload + (b"\x00" if (n & 1) else b"")
    hdr = struct.pack("<IIII", window_bits, n, 0, 0)
    return hdr + stream


def selftest() -> int:
    checks = 0
    fails = 0

    def check(name: str, cond: bool) -> None:
        nonlocal checks, fails
        checks += 1
        if not cond:
            fails += 1
            print(f"FAIL: {name}")

    # 1. Single uncompressed chunk round-trip (even & odd length)
    for label, data in [
        ("even payload", b"WINCE-LZX-TEST!!" * 8),
        ("odd payload", b"QY8-LZX-ODD-LEN!" * 3 + b"X"),
    ]:
        chunk = _pack_uncompressed_lzx_chunk(data)
        got = bin_decompress_rom(chunk, len(chunk), len(data))
        check(f"bin_decompress_rom {label}", got == data)

    # 2. Multi-block ce_decompress_rom round-trip (2 x 4 KiB-framed blocks)
    part0 = bytes((i * 7 + 3) & 0xFF for i in range(4096))
    part1 = b"TAIL-BLOCK-" * 50
    c0 = _pack_uncompressed_lzx_chunk(part0)
    c1 = _pack_uncompressed_lzx_chunk(part1)
    total_u = len(part0) + len(part1)
    # num_blocks = ((total_u - 1) >> 12) + 2 = 3 -> 9-byte u24 table
    off1 = 9 + len(c0)
    off2 = off1 + len(c1)
    framed = (
        struct.pack("<I", total_u)[:3]
        + struct.pack("<I", off1)[:3]
        + struct.pack("<I", off2)[:3]
        + c0
        + c1
    )
    check("ce_decompress_rom multi-block", ce_decompress_rom(framed, total_u) == part0 + part1)
    check("ce_decompress_rom empty", ce_decompress_rom(b"", 0) == b"")

    # 3. Negative controls
    bad_win = struct.pack("<IIII", 10, 4, 0, 0) + b"\x00" * 16
    for label, fn in [
        ("bad window bits", lambda: bin_decompress_rom(bad_win, len(bad_win), 4)),
        ("size exceeds buffer", lambda: bin_decompress_rom(_pack_uncompressed_lzx_chunk(b"ABCDEFGH"), 64, 4)),
        ("invalid block type 0", lambda: bin_decompress_rom(struct.pack("<IIII", 16, 4, 0, 0) + b"\x00" * 16, 16, 4)),
        ("truncated table", lambda: ce_decompress_rom(b"\x00\x20\x00\x01", 8192)),
        ("short buffer", lambda: ce_decompress_rom(b"\x01\x02", 16)),
    ]:
        try:
            fn()
            check(f"rejects {label}", False)
        except ValueError:
            check(f"rejects {label}", True)

    print(f"ce_lzx selftest: {'OK' if fails == 0 else 'FAIL'} ({checks} checks, {fails} failed)")
    return 0 if fails == 0 else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pure-Python WinCE ROM LZX decompressor.")
    ap.add_argument("--selftest", action="store_true", help="Run synthetic self-tests")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
