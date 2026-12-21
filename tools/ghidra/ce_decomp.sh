#!/bin/bash
# ce_decomp.sh TAG IMG START MODULE [RESOLVE_START] -> $WORK/out/TAG.c (every .pdata function), then
# python3 ce_annotate.py TAG -> $WORK/out/TAG.a.c (pool words replaced by names, strings, values).
# Env: GHIDRA (install dir, 11.4.2 tested), WORK (scratch dir outside the repository).
# The output is decompiled vendor code: never commit it.
set -e
TAG=$1 IMG=$2 START=$3 MOD=$4 RES=${5:-0x3e00200}
HERE=$(cd "$(dirname "$0")" && pwd); T=$HERE/../cerom.py; G=${GHIDRA:?set GHIDRA to the Ghidra install}/support/analyzeHeadless; WORK=${WORK:-$PWD/ghidra-work}
W=$WORK/m/$TAG; mkdir -p $W/dec $WORK/proj/$TAG $WORK/out
python3 $T --image-start $START $IMG extract $MOD -o $W >/dev/null 2>&1 || true
python3 $T --image-start $START $IMG decompress --modules $MOD --out $W/dec >/dev/null 2>&1 || true
python3 $T --image-start $START $IMG imports $MOD --resolve-with $RES > $W/imp.txt 2>&1 || true
SEC=$(python3 $T --image-start $START $IMG sections $MOD)
CODE=""; ARGS=(); PDATA=""
while read -r line; do
  ra=$(echo "$line" | sed -n 's/.*rva=\([0-9a-f]*\).*/\1/p'); real=$(echo "$line" | sed -n 's/.*realaddr=\([0-9a-f]*\).*/\1/p')
  [ -z "$ra" ] && continue
  if echo "$line" | grep -q COMPRESSED; then f=$(ls $W/dec/$MOD.$(printf %08x 0x$ra).bin); else f=$W/$MOD.$real.bin; fi
  if [ -z "$CODE" ]; then CODE=$f; CB=0x$real; continue; fi
  ARGS+=("$f@0x$real")
  # pdata guess: first word inside code range and second word looks like length flags
  python3 - "$f" $CB <<'P' && PDATA=$f
import sys,struct
d=open(sys.argv[1],'rb').read(64); cb=int(sys.argv[2],16)
w=struct.unpack_from('<16I',d)
ok=all(cb<=w[i]<cb+0x2000000 for i in range(0,16,2)) and all(w[i]<w[i+2] for i in range(0,14,2))
sys.exit(0 if ok else 1)
P
done <<< "$(echo "$SEC" | tail -n +2)"
echo "$SEC" > $W/sections.txt; python3 $HERE/ce_labels.py $W/imp.txt $CODE ${CB#0x} $W/sections.txt > $W/labels.txt
echo "$TAG code=$CODE base=$CB pdata=$PDATA blocks=${ARGS[*]}" | tee $W/blocks.txt
$G $WORK/proj/$TAG $TAG -import $CODE -overwrite -noanalysis -processor SuperH4:LE:32:default -loader BinaryLoader -loader-baseAddr $CB \
  -scriptPath $HERE -postScript CeModDecomp.java $WORK/out/$TAG.c ALL "${ARGS[@]}" pdata=$PDATA labels=$W/labels.txt > $WORK/out/$TAG.log 2>&1
grep -c "^// =====" $WORK/out/$TAG.c
