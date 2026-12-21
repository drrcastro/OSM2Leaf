#!/usr/bin/env python3
"""labels for a CE module: IAT slots + SH-4 import thunks. usage: mklabels.py IMPORTS.txt CODE.bin CODEBASE > labels"""
import sys,struct,re
imp,code,base=sys.argv[1],sys.argv[2],int(sys.argv[3],16)
remap=[]
if len(sys.argv)>4:
    vb=None
    for l in open(sys.argv[4]):
        m=re.search(r'vbase=([0-9a-f]+)',l)
        if m: vb=int(m.group(1),16)
        m=re.search(r'rva=([0-9a-f]+) vsize=([0-9a-f]+).*realaddr=([0-9a-f]+)',l)
        if m: remap.append((vb+int(m.group(1),16),int(m.group(2),16),int(m.group(3),16)))
def fix(a):
    for lo,n,real in remap:
        if lo<=a<lo+n: return a-lo+real
    return a
slots={}
for l in open(imp):
    m=re.search(r'slot=([0-9a-f]+)\s+(\S+)',l)
    if m: slots[fix(int(m.group(1),16))]=m.group(2).split('!')[-1]
for s,n in slots.items(): print(hex(s),'imp_'+n)
d=open(code,'rb').read()
for i in range(0,len(d)-8,2):
    w0,w1,w2,w3=struct.unpack_from('<4H',d,i)
    if (w0&0xff00)==0xd000 and w1==0x6002 and w2==0x402b and w3==0x0009:
        pc=base+i; pool=((pc+4)&~3)+(w0&0xff)*4
        o=pool-base
        if 0<=o<len(d)-4:
            slot=struct.unpack_from('<I',d,o)[0]
            if slot in slots: print(hex(pc),slots[slot])
