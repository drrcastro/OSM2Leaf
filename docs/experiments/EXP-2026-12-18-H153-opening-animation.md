# EXP-2026-12-18-H153: the opening animation decoded, rebuilt and drawn in the emulator

- **Status:** done
- **Date:** 2026-12-18
- **Sample:** `OPNG/MKR_OPNG/NISSAN/OIXXEVNI.001` of the EU 2011 card
  (`LEAF_2011-2012_QSD-309-101_navi158_eu.img`, card SHA-256 `105e2032…76307`),
  1,606,224 B, SHA-256
  `f07d89b47484a8023eb5c60bae6827d920d1f8aabfb81a33777db04d527d7910`; the same
  bytes at card offset `0x5c00200`. Test card: the Poland card of EXP H150 with
  the three unit patches and the skin of EXP H152.
- **Tools:** `python3 3.13.18`; `tools/opng.py` (frames, build, card: new),
  `tools/skin_recolour.py` (its PNG reader), `tools/imgpatch.py`; fork
  `neutrinus/leaf-hu-emulator` (`qemu-clarion`, machine `clarion-qy7`) with
  the owner's unit flash. No recompression is involved (no zlib).
- **Claims:** none new (format facts in `docs/format/assets.md`)
- **Supersedes:** the "pixel data is not decoded" reading of
  EXP-2026-11-22-M4.91-opening-picture (that record stays as written)
- **Superseded by:** none

## Question

What is the pixel coding of the 35 opening-animation frames, and does the
unit software play an animation made from our own pictures?

## Hypothesis

The payload statistics of M4.91 (top words `0x00a0`, `0x0041`, `0x00e0`; the
frame-0 payload of 1,504 B for a black screen) fit a run-length code over
RGB565 words. Falsifier: a frame that does not decode to exactly 384,000
pixels, a decoded picture that is not a plausible image, a rebuild that is not
byte-identical, or a self-made animation that the emulator does not draw.

## Method

1. **Sample and hash.** As above. Frames 0..34, payloads from the frame table
   (`opng.py info`).
2. **Commands.**

   ```bash
   python3 tools/opng.py frames OIXXEVNI.001 -o frames/
   python3 tools/opng.py build --like OIXXEVNI.001 --frames frames/ \
       --durations 400,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,70,2290 \
       -o rebuilt.001
   cmp rebuilt.001 OIXXEVNI.001
   python3 tools/opng.py card CARD.img --save slot.001 && cmp slot.001 OIXXEVNI.001
   python3 tools/opng.py build --like OIXXEVNI.001 --frames own/ -o own.001
   python3 tools/opng.py card CARD.img --write own.001
   ```

   then a cold boot of `CARD.img` in the emulator with a screenshot every
   ~1.5 s for the first 45 s.
3. **Controls.** Positive: the factory file decodes, its pictures look like
   the logo animation seen on the unit, and it rebuilds byte-identically.
   Negative: (a) only the FAT file `OPNG/.../OIXXEVNI.001` replaced (with
   `imgpatch.py --allow-resize`), the raw slot left; (b) a file coded with a
   wrong rule (a pixel with bit 5 set written as a run of one).
   `opng.py --selftest` (23 checks, synthetic data).
4. **Scope.** The EU 2011 file (35 frames). The US file has the same payloads
   (M4.91). Own animation: 35 frames, 800 x 480, six colours, 2,340,568 B.
5. **Falsifier.** Stated in the hypothesis.

## Observations

- Rule. A `u16` word with bit 5 set is a run marker: low six bits `0x20`,
  run length `word >> 6`; the next word is the pixel. A word with bit 5 clear
  is one RGB565 pixel. All 35 factory frames decode to 384,000 pixels; the
  factory files have 0 runs of one, longest run 1,023, and 0 single pixels
  with bit 5 set (single pixels by low six bits: `0x01` 96,742, `0x02`
  63,165, `0x00` 33,719, ...).
- Pictures. Frame 0 is black (375 runs of 1,023 and one of 375); the frames
  build the "e" logo and the words "Zero Emission"; frame 34 (2,290 ms) is the
  full logo, the same picture as on the unit and in the emulator boot.
- Checksum. The word at `0x04` (`0xd8433757`) is the sum of the
  little-endian `u32` words from `0x08` to the end of the file.
- Rebuild. `frames` then `build` gives a file equal to the factory file
  (`cmp` silent).
- Raw slot. Card offset `0x5c00000`: a 512-byte sector `BASS`, `u32`
  `0x00000c42` (3,138 sectors = the file rounded up), zeros, `BASS` in bytes
  508..511; the factory file at `0x5c00200`; the FAT32 partition starts at
  LBA 204,802 (`0x6400400`). The boot log line is `Load Opening Image Data to
  0x8c6e0000 (Size=4198400 Bytes)`.
- Negative (a): FAT file replaced, slot left: the factory logo animation
  plays.
- Negative (b): files coded with runs of one for bit-5 pixels (2,986,832 B
  and 1,598,136 B): the animation plays as full-width horizontal streaks.
- Own animation (rule as above) in the slot: frames show the boot-log text in
  order, the last one for about two seconds, then `Please wait...` and the
  normal start; no streaks. Second file (1,576,476 B, ten lines a screen):
  the same. One boot (of two with the 2,340,568 B file) went from black
  straight to `Please wait...` without the animation; the next boot with the
  same file played it.

## Interpretation

- **FACT:** the frame coding is run-length RGB565 with bit 5 as the run flag;
  the header word at `0x04` is a 32-bit sum. A rebuild is byte-identical.
- **FACT:** the unit boots the animation from the raw slot at `0x5c00000`,
  not from the FAT file (emulator, L4).
- **OBSERVED:** a 2.3 MB animation (factory 1.6 MB) plays; the load size
  (4,198,400 B) bounds the file at 4,197,888 B.
- **UNKNOWN:** why one boot skipped the animation; whether frame count and
  durations other than the factory's (35; 400, 70 x 33, 2,290 ms) are played
  as written. Not tested in a car.

## Conclusion

`docs/format/assets.md` §OPNG now has the pixel rule, the checksum and the
raw slot; `tools/opng.py` gained `frames`, `build` and `card`. An own boot
animation can be put on a card; the raw slot must be written, the FAT copy is
not read at boot.
