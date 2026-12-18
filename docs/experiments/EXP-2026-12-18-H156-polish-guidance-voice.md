# EXP-2026-12-18-H156: Polish guidance voice in the GID archive

Status: offline build done; emulator (L4) run pending, car test not done.

## Question

Marek (2026-12-18): "Jak uzyskać Polski głos? Rozumiem że należy przetłumaczyć
kwestie. Potem potrzebujemy tts?" and "przetłumacz i wygeneruj Polski głos
... w zabawnym stylu ... wolę tryb nerdowski". The Polish UI sits in the
Italian slot (H155), which today speaks English (BE archives renamed to IT).
Can the guidance voice itself be Polish?

Sub-questions: (1) does guidance come from recorded phrases (GID) or the
SVOX engine (TTS)? (2) what is the GID grammar and codec? (3) can we write a
GID that the firmware plays?

## Method

1. Sample: `SPEECH/BE/GID/SBE00000.GID` of Marek's EU 2011 card
   (QSD-309-101), 9,479,064 B, SHA-256
   `cd27f7cbdc8d0c1cca3440768e50a30f2c8493a06bb6c6ec02dfa9059038ad13`
   (vendor data, kept in project files, never committed).
2. Reference recording: H155 run of leaf-hu-emulator (PR #2, SSI audio),
   HPB-DMAC channel 12 dump of an A4 route, 203,776 samples at 22,050 Hz,
   SHA-256 `72dfc0aa0c1ede5dd7874e22a4c03afef915d7c18c2bc9c52e51739b03db966f`.
   This is what the firmware's own decoder produced.
3. Grammar: read the member header, the 7,500-entry phrase offset table at
   member +0x40, the word lists, the sound table at +0x9080
   (`tools/gid_voice.py info|phrases`).
4. Codec: decode every clip with IMA ADPCM, cross-correlate with the
   reference recording, then fit the step table by reading the per-sample
   delta of the recording against the nibble stream at the aligned offset.
5. Labels: every clip decoded to WAV (`gid_voice.py extract`) and
   transcribed with Whisper base.en/small (sherpa-onnx 2.0.4, offline,
   models from the k2-fsa GitHub releases).
6. Translation: our own Polish for 559 of 688 clips
   (`skins/polish-ui/voice-pl.tsv`: sound id, English transcription, Polish),
   written so that the fixed clip order of each phrase reads as Polish.
   Manoeuvres short and plain; jokes only in standalone messages (arrival,
   errors, battery, speed camera, traffic). Kept as they are: 30 tones and
   jingles, 4 unclear clips (83, 298, 299, 354–356), and the 84 clips of the
   phone voice-recognition dialogue (recognition still expects English
   commands, as in H155).
7. Speech: Piper 1.3 (`piper-tts` from PyPI) with the generic voice
   `pl_PL-gosia-medium` (dataset CC0, 22,050 Hz),
   `gid_voice.py synth --length-scale 0.95`. No real person's voice is
   imitated.
8. Encode and pack: `gid_voice.py build SBE00000.GID --tsv voice-pl.tsv
   --wav-dir WAVS -o SIT00000.GID --rename IT`: trim TTS silence, scale each
   clip to the median speech level of the English clips (7,842), encode with
   a greedy encoder that runs the decoder, keep the phrase table byte for
   byte, rewrite the sound table and the archive sizes.
9. Offline check: `gid_voice.py render` joins phrases the way the table says
   (clips plus pauses); Whisper small with `language=pl` transcribes them.

## Controls

- Positive (codec): sound 13 decoded with the fitted table equals the
  reference recording sample for sample (first-difference match 1.0 over
  samples 8,000–36,000; the first 8,000 overlap the previous prompt).
- Negative (codec): the standard IMA table on the same clip gives a
  first-difference correlation of 0.99 per window but a level ratio that
  drifts 10–17×, and a waveform correlation of 0.03; one extra table entry
  (index clamp 53 instead of 51) drops the match to 0.43.
- Positive (archive): `build` with no replaced clip rebuilds the BE file byte
  for byte (`identity True`); `--selftest` round-trips a synthetic archive.

## Observations

Grammar (member offsets, member starts at file 0x38):

| Offset | Content |
| --- | --- |
| +0x00 | u32 7500 phrases, u32 0x7580 list area, u32 0x1ae0 list bytes, u32 1, then 0xabe0 0xa 0x16 0x2c 0x1e (unknown, kept) |
| +0x40 | u32 offset per phrase; a list ends where the next starts |
| +0x7580 | word lists: `0x8000xxxx` = pause xxxx ms, else the offset of a sound record, 0 = nothing |
| +0x9060 | u32 688 sounds, u32 0x2b20, u32 0x8fe7e0 data bytes, u32 0x2c0000, u32 4 |
| +0x9080 | 688 × 16 B: `02 cc 01 02`, u32 offset, u32 size padded to 4, u32 size; cc 1 = PCM s16le (17 clips: tones), 2 = 4-bit ADPCM (671) |
| +0xbb80 | clip data in record order, no gaps |

1,119 of 7,500 phrases have words (1–5 clips each). 802 s of English audio.

Codec: IMA-shaped 4-bit ADPCM, low nibble first, `delta = step>>3 +
(m&4?step) + (m&2?step>>1) + (m&1?step>>2)`, sign bit 8, index steps
`-1 -1 -1 -1 +2 +4 +6 +8`, index clamped to 0..51, predictor and index 0 at
every clip start, step table (in the units of the recording):

`8 16 24 32 40 48 56 64 72 80 96 120 144 168 200 232 280 320 376 440 504 584
672 768 896 1024 1168 1336 1528 1736 1968 2240 2544 2896 3280 3704 4192 4736
5352 6048 6832 7696 8672 9776 10992 12368 13904 15632 17560 19712 22088 24832`

Sign agreement between nibbles and recording deltas: 1.000 at the right
offset, 0.65 one sample off.

Guidance sentences are built from clips: e.g. phrase 632 = `[188] in about`
+ `[201] 2 km`; 343 = `[105] take the` + `[108] second` + `[119] exit`;
1461 = `[267] Destination is not on a known road` + 300 ms + `[273] ...`.
Road numbers are spoken letter by letter plus numbers (clips 302–448), and
country names (476–524) follow `[475] You are entering`. The TTS archive is
not needed for guidance text; Speech.exe never speaks free text here.

Polish build: 559 clips replaced, 129 kept, 9,479,064 → 9,866,316 B,
837 s of audio, SHA-256 of the IT file
`f21d96cd5fb0b91edf6f83386c765c286688eb87f8a9c15880b98e87e8f13ee0`
(depends on Piper and onnxruntime versions). Whisper small on rendered
phrases: "Za około 300 metrów.", "Teraz skręć w prawo.", "Uruchamiam
prowadzenie do celu.", "Cel nie leży na znanej drodze. Poprowadzę Cię do
najbliższej drogi.", "Bardzo niski poziom baterii. Grozi kernel panic.
Wyszukaj najbliższą ładowarkę." Single short words are misheard by Whisper
without context ("Przed tobą rondo" alone → "Czyt tobą rondo", the raw Piper
output is misheard the same way), not cut by the encoder.

## Interpretation

- Guidance is recorded phrases (GID), so a Polish voice needs no speech
  engine on the unit: translate the clips, speak them offline, encode them
  with the firmware's codec, keep the phrase table.
- The codec is fully determined by the firmware output (L4 evidence from
  the H155 recording), so files we write will decode as we hear them in
  `render`.
- Not yet shown: that Speech.exe accepts a GID that is 387 KB larger with
  new offsets (no size check is known; H155 already wrote a renamed archive
  with `imgpatch --allow-resize`). Next: emulator run with the Polish
  `SIT00000.GID` on the IT slot and the PCM dump (L4), then the car (L5).

## Reproduce

```bash
python3 tools/gid_voice.py --selftest
python3 tools/gid_voice.py info SBE00000.GID
python3 tools/gid_voice.py phrases SBE00000.GID --labels skins/polish-ui/voice-pl.tsv
pip install piper-tts   # plus the pl_PL-gosia-medium .onnx and .onnx.json
python3 tools/gid_voice.py synth --tsv skins/polish-ui/voice-pl.tsv \
    --model pl_PL-gosia-medium.onnx -o wavs --length-scale 0.95
python3 tools/gid_voice.py build SBE00000.GID --tsv skins/polish-ui/voice-pl.tsv \
    --wav-dir wavs -o SIT00000.GID --rename IT
python3 tools/gid_voice.py render SIT00000.GID 632 1490 343 -o sample.wav
python3 tools/imgpatch.py --image CARD --file SPEECH/IT/GID/SIT00000.GID \
    --from SIT00000.GID --allow-resize
```

## Addendum 2026-12-18 (2): emulator test

- Card: the Poland test card of EXP H155 (Polish UI in the Italian slot, BE TTS and
  AGM under `SPEECH/IT`) plus the OSM safety cameras of EXP H157. `SIT00000.GID`
  (9,866,316 B, SHA-256 `f21d96cd…3ee0`, 387 KB larger than the factory file) written
  with `imgpatch.py --allow-resize`; the patched file verifies.
- Run (leaf-hu-emulator with SSI audio, `-global clarion-hpbdma.pcm-dump`): language
  Polski, GPS locked on the A4 west of Wrocław, destination by coordinates, Start,
  drive east on the A4 at 80 km/h. Channel 12 recorded 13.2 s of speech; peaks reach
  full scale (0.1 % of the samples clipped; the English run of H155 peaked at 25,770).
- Whisper small (sherpa-onnx int8, `language=pl`) on 3 s windows heard: "… do celu",
  "Jedź dalej obecną trasą", "Wszystkie testy zielone", "200 metrów … fotoradar,
  uśmiech do kamery", "Za około 2 km kieruj się na …" (A4 read as "400"). The first
  two seconds (a chime) come out as [MUZYKA].
- The map at that moment shows the camera icon on the A4 ahead and the 110 km/h
  sign, so the camera phrase belongs to a real OSM camera.
- `ERR_PRC_NAVI 0x02/0x06 0x26` appears in this run (77 times) as in the English
  run of H155 (100 times): not caused by the Polish file.
- Result: the unit's speech player accepts the larger GID file and speaks the Polish
  phrases joined in order. Not yet checked in the car; the slight clipping suggests
  lowering the gain of the Polish clips a little.

## Addendum 2026-12-18 (3): peak limiter

Cause of the clipping: `build` matched the speech level of the English clips
(median 7,842), but the Piper clips have a higher crest factor, so 487 of the
559 Polish clips decoded to the ±32,767 clamp (English: median clip peak
23,249, 0 clips at the clamp). Fix in `gid_voice.py build`: after level
matching, a peak limiter (gain = minimum of cap/|x| over ±5 ms, smoothed)
caps every clip at the median English peak (23,437).

Rebuilt file: 9,866,316 B, SHA-256
`20032f0d187ab2fd2750cdd9b00d284b1549e6d0cb70455598ce5980b36f551b`. Polish
clips: median peak 24,150 (ADPCM overshoot), max 27,847, 0 at the clamp;
median speech level 6,680 (−1.4 dB from English). Whisper small (pl) still
reads "Za około 2 km.", "Teraz skręć w prawo.", "Bardzo niski poziom baterii.
Grozi kernel panic. Wyszukaj najbliższą ładowarkę." Not re-run in the
emulator; same size and phrase table as the file that ran there.
