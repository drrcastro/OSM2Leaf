# Polish UI in the Italian slot (EXP H155)

`pl-in-it-slot.tsv`: our own Polish texts for the menus of the EU 2011-2012
player skin, written over the Italian language block. Rows are
`chunk<TAB>frame<TAB>text`, `⏎` = newline. Each text is at most as long as
the Italian text it replaces (longer texts break the UI, see the EXP).

On the unit: Settings > Other > Language > Select language > the sixth row
(it reads "Polski" after the change). Guidance voice in that setting comes
from `SPEECH/IT`; put the English (BE) archives there with
`tools/speech_swap.py`, or Italian speech stays.

```bash
python3 tools/aui_translate.py apply substance.skn skins/polish-ui/pl-in-it-slot.tsv -o pl.skn
python3 tools/aui_translate.py show substance.skn 8 560 20   # look at frames
```

Country names: `countries-pl.tsv` with `tools/icode_names.py` (Italian frame of
REFER001/ICODE001.DAT, Latin-1, so WLOCHY not WŁOCHY).

Left as they were: texts shared with Spanish or Dutch,
and the TMC traffic event texts.
