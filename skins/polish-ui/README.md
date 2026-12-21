# Polish UI in the Italian slot (EXP H155)

`pl-in-it-slot.tsv`: our own Polish texts for the menus of the EU 2011-2012
player skin, written over the Italian language block. Rows are
`chunk<TAB>string<TAB>text`, `string` counted inside the language block,
`⏎` = newline. An optional fourth column writes the text into more language
blocks (`all`, or `en,fr,...`): the row `10 115 Polski all` puts "Polski" in
place of "Italiano" in the language list of every block, so the list reads
"Polski" also while the unit is in English. Texts may be longer than the Italian ones (EXP H160: the frame
needs its NUL, then any length works); a label is kept at most as long as the
longest factory language of the same string, so it fits its button.

On the unit: Settings > Other > Language > Select language > the sixth row
(it reads "Polski" after the change). Guidance voice in that setting comes
from `SPEECH/IT`; put the English (BE) archives there with
`tools/speech_swap.py`, or Italian speech stays.

```bash
python3 tools/aui_translate.py apply substance.skn skins/polish-ui/pl-in-it-slot.tsv -o pl.skn
python3 tools/aui_translate.py show substance.skn 8 0 20      # Italian strings 0..19 of chunk 8
python3 tools/aui_translate.py show substance.skn 8 0 20 --slot en
```

Country names: `countries-pl.tsv` with `tools/icode_names.py` (Italian frame of
REFER001/ICODE001.DAT, Latin-1, so WLOCHY not WŁOCHY).

Left as they were: texts shared with Spanish or Dutch,
and the TMC traffic event texts.

## Polish guidance voice (EXP H156)

`voice-pl.tsv`: our Polish text for the guidance voice, one row per recorded
clip of the GID archive: `sound id<TAB>English (transcribed)<TAB>Polish`.
An empty Polish cell keeps the original clip (tones, jingles, the phone
voice-recognition dialogue, which still expects English commands). The unit
builds every sentence from clips in a fixed order (e.g. `Za około` +
`2 kilometry` + `skręć w prawo.`), so a row must read well both alone and
inside those sentences; `gid_voice.py phrases` lists them. Edit the Polish
column freely, then rebuild.

What you need: your card's `SPEECH/BE/GID/SBE00000.GID` (vendor file, never
commit it), Python 3.10+, the `piper-tts` package and a Piper voice.

```bash
# 1. Tools and a voice (any Piper pl_PL voice works: gosia, darkman, mc_speech)
python3 -m venv ~/voice-venv && ~/voice-venv/bin/pip install piper-tts
curl -LO https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-pl_PL-gosia-medium.tar.bz2
tar xjf vits-piper-pl_PL-gosia-medium.tar.bz2
V=vits-piper-pl_PL-gosia-medium/pl_PL-gosia-medium.onnx   # .onnx.json next to it

# 2. The English archive from the card (copy it from the mounted card, or mcopy)
cp /media/CARD/SPEECH/BE/GID/SBE00000.GID .

# 3. Speak every Polish row (one 22,050 Hz WAV per clip, about 30 s)
~/voice-venv/bin/python tools/gid_voice.py synth --tsv skins/polish-ui/voice-pl.tsv \
    --model "$V" -o wavs --length-scale 0.95

# 4. Encode the clips with the unit's ADPCM and write the archive for the
#    Italian slot (the member is renamed SBE -> SIT)
python3 tools/gid_voice.py build SBE00000.GID --tsv skins/polish-ui/voice-pl.tsv \
    --wav-dir wavs -o SIT00000.GID --rename IT

# 5. Listen before the car: sentences joined the way the unit joins them
python3 tools/gid_voice.py render SIT00000.GID 50 632 1490 343 1461 4061 -o sample.wav

# 6. Put it on the card in the IT slot (TTS/AGM: English renamed, as in H155)
python3 tools/imgpatch.py --image CARD.img --file SPEECH/IT/GID/SIT00000.GID \
    --from SIT00000.GID --allow-resize
```

Choose Italian on the unit (the row that reads "Polski", see above). To
change one line only: edit `voice-pl.tsv`, rerun steps 3 to 6 (step 3 can
take a copy of the TSV with only that row). `--gain` overrides the automatic
level (default: the median level of the English clips). The output bytes
depend on the Piper and onnxruntime versions; identify cards by SHA-256.
