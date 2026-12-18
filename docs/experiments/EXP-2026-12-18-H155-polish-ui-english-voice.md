# EXP-2026-12-18-H155: Polish UI in the Italian slot, English voice in the Italian slot

Status: done (emulator, L4). Car test: not done.

## Question

Marek (2026-12-18): "Możemy zamiast włoskiego zrobić Polski?" and "zrób
Polski jako włoski i włoskie audio podmień angielskim". Can the EU 2011-2012
card show a Polish menu when the unit is set to Italian, and speak English
guidance in that setting?

## Method

1. Card: the Poland test card with the green grid skin (H152), ephemeral,
   not committed. Factory skin `substance.skn` SHA-256
   `69e101c68796d6e35f1cc507dc0d1c8f22ff77d5b7bb6d67ee3d838578d58621`.
2. String chunks (extends M1.49): 16 chunks from file offset 0x754b4 to
   0x1211b4, header `u32 size, u32 0x802, u32 0, u32 2, u16 id, u16 7,
   u32 8`, then frames `[u32 byte_length][UTF-16LE][pad 4]`; 25,031 frames.
   Each chunk holds 7 language blocks in the order PT ES IT NL DE FR EN with
   unequal frame counts. The Italian frames were found per chunk by a
   trigram language classifier and the language-selector labels; English
   frames were aligned to them (partial, the blocks are not 1:1) so the
   translation could follow the English meaning where Italian was unclear.
3. Translation: 1,139 distinct Italian strings -> our own Polish, 1,514
   frames (`skins/polish-ui/pl-in-it-slot.tsv`, keyed by chunk and frame, no
   vendor text). Diagnostics screens and strings shared with ES/NL left as
   they are. Voice-recognition prompts keep the English commands ("Dial",
   "Yes"), because recognition follows the English voice files.
4. Writers:
   - exact slot: `tools/aui_translate.py apply` (text padded with spaces to
     the old character count; frame byte length unchanged);
   - re-serialised: longer texts, chunk size kept by trimming the longest
     Portuguese frame (scratch `chunkpool.py`).
5. Voice: Speech.exe opens `\SystemSD\SPEECH\<ll>\GID\S<ll>00000.GID`,
   `TTS\T<ll>00000.TTS`, `VR\V<ll>00000.AGM` by the language setting. The BE
   (English) archives were copied under the IT names with the member names
   in the archive table renamed `?BE*` -> `?IT*` (`tools/speech_swap.py`),
   written with `imgpatch.py --allow-resize`.
6. Emulator: neutrinus/leaf-hu-emulator `clarion-qy7`, Marek's flash,
   scratch `pltest.sh`/`pltest2.sh`: boot, MAP, MENU, Settings > Other >
   Language > Select language > row 6, wait 50 s, then screenshots of
   Settings (Navigation, Audio, Volume, Display, Other, Phone), Info,
   Destination, Route, Zero Emission menu, Energy information, map.

## Controls

- Positive: run pl1/pl3 with five exact-slot strings (Impostazioni,
  Destinazione, Informazioni, Energia utilizzata, Italiano) boots and shows
  them in Polish after the switch.
- Negative: the factory skin on the same card (H152 runs).

## Observations

| Run | Skin strings | Voice | Result |
| --- | --- | --- | --- |
| pl1 | 5 exact slot | factory | Polish titles, `Zużyta energia` drawn with ż |
| pl2 | full, re-serialised | BE->IT written while running | black screen, stuck at `SRT_COLD_I_AGREE` |
| pl3 | 5 exact slot | BE->IT | boots, Polish titles, normal UI |
| pl4 | full, re-serialised | BE->IT | black screen, stuck at `SRT_COLD_I_AGREE` |
| pl5 | full exact slot, odd-length frames grown by one char into the pad | BE->IT | restart loop: map reached 7 times, tick counter resets each time |
| pl6 | full exact slot, byte length unchanged, 73 texts cut | BE->IT | stable; menus Polish |
| pl7 | as pl6 with ~200 shortened texts, 0 cut | BE->IT | stable; 12 screens Polish, ą ć ę ł ń ó ś ź ż drawn |

- The language must be switched before the screens show Polish; the switch
  takes about 50 s in the emulator.
- Texts not in the skin stay as they were: country names in Destination
  (`REGNO UNITO`, from the map data), the green-grid images.
- Guidance speech not heard: the emulator has no SSI audio (next task).

## Interpretation

- A frame's byte length is fixed: any text longer than the one it replaces
  breaks the UI, even when the 4-byte pad has room (pl5) or the chunk size is
  kept (pl2, pl4). Something outside the chunk holds the text lengths or
  offsets; not found. `aui_translate.py` therefore refuses longer texts.
- Polish fits in the Italian lengths with abbreviations (about 200 of 1,514
  frames needed a shorter form).
- English guidance in the Italian slot boots and does not disturb the UI;
  whether it speaks correctly is not yet tested (no audio in the emulator,
  no car test).

## Reproduce

```bash
python3 tools/aui_translate.py apply substance.skn skins/polish-ui/pl-in-it-slot.tsv -o pl.skn
python3 tools/skin_recolour.py CARD --from-skn pl.skn --perm green --replace skins/green-grid --write
python3 tools/speech_swap.py rename TBE00000.TTS --src BE --dst IT -o TIT00000.TTS   # and S*.GID, V*.AGM
python3 tools/imgpatch.py --image CARD --file SPEECH/IT/TTS/TIT00000.TTS --from TIT00000.TTS --allow-resize
```

## Addendum 2026-12-18: hearing the voice in the emulator

Question: does the English voice really speak in the Italian (now "Polski")
setting? leaf-hu-emulator had no SSI block, so no sound could be recorded.

Method: neutrinus/leaf-hu-emulator PR #2 (branch `qy7-ssi-audio`): SSI
registers at 0xffe00000/0x1fe00000 with SSISR reading idle, HPB-DMAC
channels 12/13 paced at 22050 frames/s (the TTS archives' WAV header rate),
`-global clarion-hpbdma.pcm-dump=PREFIX` writes the PCM. Card as above
(Polish skin, BE voice under IT), language switched to row 6, car moved
along the A4 west of Wrocław (`drive_route.py`, scratch `a4s.gpx`), route
by coordinates to 51°01'11" N 17°01'11" E, then A4 eastbound at 80 km/h
(`a4r.gpx`). Speech recognised offline with pocketsphinx 5 (en-us model).

Observations:
- Without the SSI model the driver writes SSICR 0x1c09c033 / 0x1009c033 /
  0x0009c03a and then polls SSISR (+0x10004) forever; with the first DMA
  model (whole plane at once, no pacing) only the first plane of each sound
  came out.
- Settings > Volume > guidance "+": 0.5 s sample on channel 12.
- Route run (au8): 815,104 bytes = 9.2 s at 22050 Hz, mono written as
  identical L/R pairs. pocketsphinx: "assuming guidance to your destination
  to you on the current route in about two kilometers on and a four
  hundred ...", i.e. English guidance.

Interpretation: the English (BE) archives renamed into the IT slot are
loaded and spoken when the unit is set to the Italian slot. The exact
sentence and the true SSI clock are not established (pacing only changes
timing, not the samples). Car test still to do.

## Addendum 2026-12-18 (2): service screens and country names

Marek: "Komunikaty serwisowe na polski proszę też" and country names "po
polsku".

- Service/diagnostic screens: 130 more Italian frames translated (1,645 in
  `pl-in-it-slot.tsv`), all within the Italian lengths. Boot not re-checked
  on these screens (service menu not opened in the emulator).
- Country names are not in the skin. A RAM dump of the Destination screen
  (QMP `pmemsave`) shows `REGNO UNITO` alone; it comes from
  `REFER001/ICODE001.DAT` (compressed pair), area-name frames per language
  in volume-table slot 13: 5 DE, 4 FR, 2 EN, 7 IT, 10 NL, 6 ES, 8 PT and 20
  (local names, e.g. POLSKA, DEUTSCHLAND). Each frame starts with the 33
  country rows; regions and towns below POLAND are the same in every frame.
- `tools/icode_names.py set --lang 7` rewrites only that top chain, keeping
  its total length (Italian `STATO DELLA CITTÀ DEL VATICANO` frees the room
  for `WIELKA BRYTANIA`); only bytes 0x27d7f01..0x27d81c0 of 111,378,432
  change. Written with `imgpatch.py --allow-resize` (.cmp 33,342,389 ->
  33,342,368 B, .ind same size).
- Emulator (run ct1): Destination shows `WIELKA BRYTANIA`; the country list
  is sorted by the new names (SZWAJCARIA, SZWECJA, WATYKAN, WEGRY, WIELKA
  BRYTANIA, WLOCHY). Run ct2 with UTF-8 names: `WŁOCHY` drawn as `WÅ` plus a
  wrong glyph, so the names are Latin-1; Polish letters other than Ó cannot
  be written here.

## Addendum 2026-12-18 (3): the Back button

- The `Back` caption of the title-bar button is one frame of the language
  chunks, not an image: chunk 4 frame 657 (between `TMC` and the details
  caption) and chunk 2 frame 589 (music screen). The Italian block leaves
  both in English, so the Polish slot showed `Back`. Both now read `Wróć`
  (same length).
- The object tree also holds 38 frames `Back` (u32 length 8) outside the
  language chunks. Changing them to `Wróć` (run ct4) did not change the
  button; they are left as they are.
- The selected row of the country list (`WIELKA BRYTANIA`) is readable on
  the new pale selected fill of `skins/green-grid` (EXP H152, run ct4).
