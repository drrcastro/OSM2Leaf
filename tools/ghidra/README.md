# Headless Ghidra decompile of Navi.exe (M4.98)

`NaviDecomp.java` is a Ghidra post-script. It maps `Navi.exe`'s decompressed
`.data` at `0x55d000`, creates every function listed in `.pdata` (7,596 in EU
2011 build A), and writes the decompiled C of the functions that hold the given
VAs (or `ALL`). No auto-analysis runs, so it is fast (about 20 s to import, a
few seconds per batch of functions).

```bash
G=…/ghidra_11.4.2_PUBLIC          # Ghidra 11.4.2, JDK 21
W=…/navi; P=…/proj                 # scratch dirs, outside the repository
python3 tools/cerom.py --image-start 0x200200 archive/head256.img extract Navi.exe -o $W
python3 tools/cerom.py --image-start 0x200200 archive/head256.img decompress --modules Navi.exe --out $W/dec
$G/support/analyzeHeadless $P navi -import $W/Navi.exe.00011000.bin -overwrite -noanalysis \
  -processor SuperH4:LE:32:default -loader BinaryLoader -loader-baseAddr 0x11000 \
  -scriptPath tools/ghidra -postScript NaviDecomp.java \
  $W/dec/Navi.exe.0054d000.bin $W/dec/Navi.exe.0153f000.bin out.c 0x363834 0x3582a4
# later runs on the same project: -process Navi.exe.00011000.bin instead of -import …
```

The output is decompiled vendor code: keep it out of the repository; commit
only VAs, field rules and counts. Pool constants show as `_DAT_xxxxxxxx`; read
their values from the `.bin` files. `tools/callgraph.py callers/callees` gives
the call hierarchy around a function.

# Any CE module: `ce_decomp.sh` + `ce_annotate.py` (M1.65)

`ce_decomp.sh` extracts one module with `cerom.py` (raw and decompressed
sections), labels its import slots and SH-4 import thunks (`ce_labels.py`),
imports the code section into Ghidra at its VA, maps every other section at
its `realaddr`, creates one function per `.pdata` entry (`CeModDecomp.java`)
and decompiles all of them. `ce_annotate.py` then replaces each pool word
`_DAT_xxxxxxxx` by the import name, `FUN_` address, string or value it holds.
Five modules take about a minute together.

```bash
export GHIDRA=…/ghidra_11.4.2_PUBLIC WORK=…/scratch     # WORK outside the repository
bash tools/ghidra/ce_decomp.sh rdscc CARD_HEAD.img 0x200200 RDSCC.dll
python3 tools/ghidra/ce_annotate.py rdscc               # -> $WORK/out/rdscc.a.c
# NK1 modules: append NK1 to the first 100 MiB of a card, image start 0x6400000
bash tools/ghidra/ce_decomp.sh anwdrv combo.img 0x6400000 anwdrv.dll 0x6400000
```

Pool constants loaded with `mov.w` show as `0xNNNNNNNN/*_DAT_…|s:0xVVVV*/`:
the 16-bit value after `s:` is the one used. Output is vendor code: never
commit it.
