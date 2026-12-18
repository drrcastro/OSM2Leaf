#!/usr/bin/env python3
"""Read and rebuild the recorded guidance voice archive ``S<ll>00000.GID`` (EXP H156).

The card's guidance voice (``SPEECH/<ll>/GID/S<ll>00000.GID``) is a set of
recorded clips plus a table that joins them into sentences. Speech.exe plays
sentences, never free text, so a new language needs new clips with the same
meaning, not a new speech engine.

Layout (offsets inside the single member, which starts at 0x38)::

  +0x00  u32 phrase count (7500)    +0x04 u32 phrase-list area (0x7580)
  +0x08  u32 phrase-list bytes      +0x0c..+0x3f  unknown, kept as is
  +0x40  u32 offset[phrase count]   start of each phrase's word list; the list
                                    ends where the next one starts
  lists  u32 words: 0x8000xxxx = pause of xxxx ms, otherwise the member offset
         of a 16-byte sound record (0 = nothing)
  +0x9060 u32 sound count, u32 table bytes + 0x20, u32 data bytes, u32, u32
  +0x9080 sound records: u8 2, u8 codec (1 = PCM s16le, 2 = 4-bit ADPCM),
         u8 1, u8 2, u32 offset, u32 padded size (4-byte), u32 size
  data   clips back to back, in record order, mono 22,050 Hz

The ADPCM is IMA-shaped (low nibble first, sign bit 8, index steps
-1 -1 -1 -1 +2 +4 +6 +8, index clamped to 0..51, predictor and index start at
0 for every clip) but with its own 52-entry step table (``STEP`` below). The
table was read off the firmware's own output: a guidance prompt recorded from
leaf-hu-emulator (HPB-DMAC channel 12 dump) matches this decoder sample for
sample (EXP H156).

Subcommands::

  info GID                          counts, codec mix, durations
  phrases GID [--labels TSV]        every phrase as its list of clips/pauses
  extract GID -o DIR                every clip as DIR/NNN.wav (for listening
                                    and ASR; vendor audio, never commit)
  render GID PHRASE... -o WAV       play phrases the way Speech.exe joins them
                                    (clips and pauses), one WAV to listen to
  synth --tsv TSV --model ONNX -o DIR
                                    speak column 3 of TSV with Piper (one wav
                                    per translated clip)
  build GID --tsv TSV --wav-dir DIR -o OUT [--rename LL]
                                    replace each translated clip with
                                    DIR/NNN.wav (22,050 Hz mono), keep the rest,
                                    keep the phrase table, write a new archive;
                                    --rename IT renames the member S??->SIT
  --selftest                        codec and archive round trip on synthetic data

Stdlib only, except ``synth`` (runs the ``piper`` command). Exit codes: 0 ok,
1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import array
import os
import shutil
import struct
import subprocess
import sys
import wave

RATE = 22050
MEMBER = 0x38
STEP = [8, 16, 24, 32, 40, 48, 56, 64, 72, 80, 96, 120, 144, 168, 200, 232, 280,
        320, 376, 440, 504, 584, 672, 768, 896, 1024, 1168, 1336, 1528, 1736,
        1968, 2240, 2544, 2896, 3280, 3704, 4192, 4736, 5352, 6048, 6832, 7696,
        8672, 9776, 10992, 12368, 13904, 15632, 17560, 19712, 22088, 24832]
ADJ = (-1, -1, -1, -1, 2, 4, 6, 8)
TOP = len(STEP) - 1


def _delta(step: int, m: int) -> int:
    d = step >> 3
    if m & 4:
        d += step
    if m & 2:
        d += step >> 1
    if m & 1:
        d += step >> 2
    return d


def adpcm_decode(data: bytes) -> list[int]:
    p = i = 0
    out = []
    for b in data:
        for n in (b & 15, b >> 4):
            d = _delta(STEP[i], n & 7)
            p = p - d if n & 8 else p + d
            p = -32768 if p < -32768 else 32767 if p > 32767 else p
            i += ADJ[n & 7]
            i = 0 if i < 0 else TOP if i > TOP else i
            out.append(p)
    return out


def adpcm_encode(pcm: list[int]) -> bytes:
    """Greedy encoder that runs the decoder above, so what it writes is what plays."""
    p = i = 0
    nibs = []
    for x in pcm:
        step = STEP[i]
        best_n, best_e, best_p = 0, None, 0
        # the two nibbles around the ideal magnitude, both signs
        diff = x - p
        sign = 8 if diff < 0 else 0
        m0 = min(7, max(0, int((abs(diff) * 8 // step - 1) // 2)))
        for m in {max(0, m0 - 1), m0, min(7, m0 + 1)}:
            for s in (sign, 8 - sign):
                d = _delta(step, m)
                q = p - d if s else p + d
                q = -32768 if q < -32768 else 32767 if q > 32767 else q
                e = abs(x - q)
                if best_e is None or e < best_e:
                    best_n, best_e, best_p = s | m, e, q
        nibs.append(best_n)
        p = best_p
        i += ADJ[best_n & 7]
        i = 0 if i < 0 else TOP if i > TOP else i
    if len(nibs) % 2:
        nibs.append(0)
    return bytes(nibs[k] | (nibs[k + 1] << 4) for k in range(0, len(nibs), 2))


class Gid:
    def __init__(self, data: bytes):
        if len(data) < 0x40 or not data[:16].isdigit():
            raise ValueError("not a GID archive")
        self.data = data
        self.m = m = data[MEMBER:]
        self.nphr, self.parea, self.psize = struct.unpack_from("<3I", m, 0)
        self.offs = list(struct.unpack_from("<%dI" % self.nphr, m, 0x40))
        self.tail = self.parea + self.psize           # 0x9060 in EU 2011
        self.nsnd, = struct.unpack_from("<I", m, self.tail)
        self.stab = self.tail + 0x20
        self.snd = [struct.unpack_from("<4sIII", m, self.stab + 16 * k) for k in range(self.nsnd)]

    def phrase(self, k: int) -> list[int]:
        a = self.offs[k]
        b = self.offs[k + 1] if k + 1 < self.nphr else self.tail
        return list(struct.unpack_from("<%dI" % ((b - a) // 4), self.m, a))

    def sound_index(self, word: int) -> int:
        return (word - self.stab) // 16

    def raw(self, k: int) -> bytes:
        _, o, _, sz = self.snd[k]
        return self.m[o:o + sz]

    def pcm(self, k: int) -> list[int]:
        t = self.snd[k][0]
        b = self.raw(k)
        if t[1] == 1:
            return list(array.array("h", b[:len(b) // 2 * 2]))
        return adpcm_decode(b)


def read_wav(path: str) -> list[int]:
    with wave.open(path) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path}: need mono 16-bit")
        if w.getframerate() != RATE:
            raise ValueError(f"{path}: need {RATE} Hz, got {w.getframerate()}")
        return list(array.array("h", w.readframes(w.getnframes())))


def write_wav(path: str, pcm: list[int]) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(array.array("h", pcm).tobytes())


def build(g: Gid, clips: dict[int, bytes], rename: str | None = None) -> bytes:
    """New archive: same header and phrase table, clips[k] replaces sound k (ADPCM bytes)."""
    m = bytearray(g.m[:g.stab + 16 * g.nsnd])
    data = bytearray()
    base = len(m)
    for k, (t, o, ps, sz) in enumerate(g.snd):
        if k in clips:
            body, t = clips[k], bytes((t[0], 2, t[2], t[3]))
        else:
            body = g.raw(k)
        pad = (-len(body)) % 4
        struct.pack_into("<4sIII", m, g.stab + 16 * k, t, base + len(data), len(body) + pad, len(body))
        data += body + b"\0" * pad
    struct.pack_into("<I", m, g.tail + 8, len(data))
    member = bytes(m) + bytes(data)
    head = bytearray(g.data[:MEMBER])
    struct.pack_into("<I", head, 16, MEMBER + len(member))     # archive total
    struct.pack_into("<II", head, 0x30, len(member), len(member))  # member size, size2
    if rename:
        name = head[0x20:0x2c]
        head[0x21:0x23] = rename.encode()
        assert head[0x20:0x2c] != name or name[1:3] == rename.encode()
    return bytes(head) + member


def load_tsv(path: str) -> dict[int, tuple[str, str]]:
    rows = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            parts = line.rstrip("\n").split("\t")
            parts += [""] * (3 - len(parts))
            rows[int(parts[0])] = (parts[1], parts[2])
    return rows


def trim(pcm: list[int], lead: int = 900, tail: int = 1500) -> list[int]:
    """Cut the TTS silence around a clip, keeping soft onsets and endings (s, ś, ć)."""
    peak = max((abs(x) for x in pcm), default=0)
    thr = max(120, peak // 60)
    loud = [n for n, x in enumerate(pcm) if abs(x) > thr]
    if not loud:
        return pcm
    return pcm[max(0, loud[0] - lead):loud[-1] + tail]


def limit(pcm: list[float], cap: float, win: int = 110) -> list[int]:
    """Peak limiter: gain = windowed minimum of cap/|x|, smoothed (5 ms at 22,050 Hz),
    so loud syllables come down without lowering the whole clip."""
    n = len(pcm)
    need = [min(1.0, cap / abs(x)) if x else 1.0 for x in pcm]
    lo = [1.0] * n
    for i, v in enumerate(need):          # spread each dip over +-win samples
        if v < 1.0:
            for j in range(max(0, i - win), min(n, i + win + 1)):
                if v < lo[j]:
                    lo[j] = v
    out = []
    acc = sum(lo[:win]); cnt = win
    for i in range(n):                    # moving average keeps the gain smooth
        if i + win < n:
            acc += lo[i + win]; cnt += 1
        if i - win - 1 >= 0:
            acc -= lo[i - win - 1]; cnt -= 1
        gfac = min(acc / cnt, lo[i])
        out.append(max(-32768, min(32767, int(pcm[i] * gfac))))
    return out


def level(pcm: list[int]) -> float:
    act = [x * x for x in pcm if abs(x) > 300]
    return (sum(act) / len(act)) ** 0.5 if act else 0.0


def cmd_info(g: Gid) -> int:
    codecs = {}
    secs = 0.0
    for k in range(g.nsnd):
        t = g.snd[k][0][1]
        codecs[t] = codecs.get(t, 0) + 1
        sz = g.snd[k][3]
        secs += (sz * 2 if t == 2 else sz / 2) / RATE
    used = sum(1 for k in range(g.nphr) if g.phrase(k))
    print(f"phrases {g.nphr} (with words {used}), sounds {g.nsnd}, "
          f"codec 1 (PCM) {codecs.get(1, 0)}, codec 2 (ADPCM) {codecs.get(2, 0)}, {secs:.0f} s of audio")
    return 0


def cmd_phrases(g: Gid, labels: dict[int, tuple[str, str]] | None) -> int:
    for k in range(g.nphr):
        ws = g.phrase(k)
        if not ws:
            continue
        parts = []
        for w in ws:
            if w & 0x80000000:
                parts.append(f"<{w & 0xffff}ms>")
            elif w == 0:
                parts.append("#0")
            else:
                s = g.sound_index(w)
                parts.append(f"[{s}]" + (labels[s][0] if labels and s in labels else ""))
        print(k, " + ".join(parts))
    return 0


def cmd_extract(g: Gid, out: str) -> int:
    os.makedirs(out, exist_ok=True)
    for k in range(g.nsnd):
        write_wav(os.path.join(out, "%03d.wav" % k), g.pcm(k))
    print(f"{g.nsnd} clips -> {out}")
    return 0


def render(g: Gid, phrase: int) -> list[int]:
    out: list[int] = []
    for w in g.phrase(phrase):
        if w & 0x80000000:
            out += [0] * (RATE * (w & 0xffff) // 1000)
        elif w:
            out += g.pcm(g.sound_index(w))
    return out


def cmd_render(g: Gid, phrases: list[int], out: str, gap_ms: int) -> int:
    pcm: list[int] = []
    for k in phrases:
        pcm += render(g, k) + [0] * (RATE * gap_ms // 1000)
    write_wav(out, pcm)
    print(f"{len(phrases)} phrases, {len(pcm) / RATE:.1f} s -> {out}")
    return 0


def cmd_synth(tsv: str, model: str, out: str, piper: str, length_scale: float) -> int:
    os.makedirs(out, exist_ok=True)
    rows = [(k, pl) for k, (_, pl) in sorted(load_tsv(tsv).items()) if pl]
    try:  # the piper-tts package: load the voice once
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        PiperVoice = None
    if PiperVoice:
        voice = PiperVoice.load(model)
        cfg = SynthesisConfig(length_scale=length_scale)
        for k, pl in rows:
            with wave.open(os.path.join(out, "%03d.wav" % k), "wb") as w:
                voice.synthesize_wav(pl, w, syn_config=cfg)
    else:  # the piper command, one process per clip
        exe = shutil.which(piper) or piper
        for k, pl in rows:
            subprocess.run([exe, "-m", model, "-c", model + ".json", "-f",
                            os.path.join(out, "%03d.wav" % k), "--length-scale", str(length_scale)],
                           input=pl.encode(), check=True, capture_output=True)
    print(f"{len(rows)} clips spoken -> {out}")
    return 0


def cmd_build(g: Gid, tsv: str, wav_dir: str, out: str, rename: str | None, gain: float | None) -> int:
    rows = load_tsv(tsv)
    want = [k for k, (_, pl) in rows.items() if pl]
    # loudness of the original speech clips, so the new voice plays at the same level
    ref = sorted(level(g.pcm(k)) for k in want if g.snd[k][0][1] == 2)
    target = ref[len(ref) // 2] if ref else 3000.0
    # and no louder at the peaks than they are: TTS has a higher crest factor,
    # level matching alone drove 487 clips into the +-32767 clamp (H156 run)
    peaks = sorted(max(abs(x) for x in g.pcm(k)) for k in want if g.snd[k][0][1] == 2)
    cap = peaks[len(peaks) // 2] if peaks else 23000
    clips = {}
    missing = []
    for k in want:
        path = os.path.join(wav_dir, "%03d.wav" % k)
        if not os.path.exists(path):
            missing.append(k)
            continue
        pcm = trim(read_wav(path))
        lv = level(pcm) or 1.0
        f = gain if gain else target / lv
        pcm = limit([x * f for x in pcm], cap)
        clips[k] = adpcm_encode(pcm)
    if missing:
        print(f"missing wav for {len(missing)} clips: {missing[:10]}", file=sys.stderr)
        return 1
    data = build(g, clips, rename)
    with open(out, "wb") as f:
        f.write(data)
    print(f"{len(clips)} clips replaced, {g.nsnd - len(clips)} kept, {len(g.data)} -> {len(data)} bytes, "
          f"target level {target:.0f}, peak cap {cap} -> {out}")
    return 0


def selftest() -> int:
    import math
    sig = [int(8000 * math.sin(n / 7.0) * (1 + math.sin(n / 900.0))) for n in range(6000)]
    enc = adpcm_encode(sig)
    dec = adpcm_decode(enc)
    err = (sum((a - b) ** 2 for a, b in zip(sig, dec)) / len(sig)) ** 0.5
    assert err < 900, err
    assert adpcm_decode(adpcm_encode(dec)) == dec[:len(dec)], "re-encode of a decodable signal is exact"
    # synthetic archive: 2 phrases, 2 sounds
    nphr = 2
    parea = 0x40 + 4 * nphr
    stab = parea + 12 + 0x20
    words = [stab, 0x80000032, stab + 16]
    m = bytearray(stab + 32)
    struct.pack_into("<3I", m, 0, nphr, parea, 12)
    struct.pack_into("<2I", m, 0x40, parea, parea + 4)
    struct.pack_into("<3I", m, parea, *words)
    struct.pack_into("<3I", m, parea + 12, 2, 0x40, 108)
    s0, s1 = bytes(enc[:100]), bytes(range(8))
    struct.pack_into("<4sIII", m, stab, b"\x02\x02\x01\x02", len(m), 100, 100)
    struct.pack_into("<4sIII", m, stab + 16, b"\x02\x01\x01\x02", len(m) + 100, 8, 8)
    m += s0 + s1
    head = bytearray(b"0000102020100524" + struct.pack("<4I", MEMBER + len(m), 56, 0, 1))
    head += b"SBE00000.GID" + struct.pack("<3I", MEMBER, len(m), len(m))
    g = Gid(bytes(head) + bytes(m))
    assert g.phrase(0) == [stab] and g.phrase(1) == [0x80000032, stab + 16], (g.phrase(0), g.phrase(1))
    assert g.raw(0) == s0 and g.raw(1) == s1
    new = build(g, {0: enc[:50]}, rename="IT")
    g2 = Gid(new)
    assert g2.raw(0) == enc[:50] and g2.raw(1) == s1 and g2.phrase(1) == g.phrase(1)
    assert new[0x20:0x2c] == b"SIT00000.GID"
    assert build(g, {}) == g.data, "no change rebuilds the same bytes"
    print("selftest OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--selftest", action="store_true", help="run the built-in test")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info"); p.add_argument("gid")
    p = sub.add_parser("phrases"); p.add_argument("gid"); p.add_argument("--labels")
    p = sub.add_parser("extract"); p.add_argument("gid"); p.add_argument("-o", required=True)
    p = sub.add_parser("render"); p.add_argument("gid"); p.add_argument("phrase", type=int, nargs="+")
    p.add_argument("-o", required=True); p.add_argument("--gap-ms", type=int, default=700)
    p = sub.add_parser("synth"); p.add_argument("--tsv", required=True); p.add_argument("--model", required=True)
    p.add_argument("-o", required=True); p.add_argument("--piper", default="piper")
    p.add_argument("--length-scale", type=float, default=1.0)
    p = sub.add_parser("build"); p.add_argument("gid"); p.add_argument("--tsv", required=True)
    p.add_argument("--wav-dir", required=True); p.add_argument("-o", required=True)
    p.add_argument("--rename", help="two-letter language code for the member name, e.g. IT")
    p.add_argument("--gain", type=float, help="fixed gain instead of matching the original level")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "synth":
            return cmd_synth(a.tsv, a.model, a.o, a.piper, a.length_scale)
        with open(a.gid, "rb") as f:
            g = Gid(f.read())
        if a.cmd == "info":
            return cmd_info(g)
        if a.cmd == "phrases":
            return cmd_phrases(g, load_tsv(a.labels) if a.labels else None)
        if a.cmd == "render":
            return cmd_render(g, a.phrase, a.o, a.gap_ms)
        if a.cmd == "extract":
            return cmd_extract(g, a.o)
        return cmd_build(g, a.tsv, a.wav_dir, a.o, a.rename, a.gain)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f"gid_voice: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
