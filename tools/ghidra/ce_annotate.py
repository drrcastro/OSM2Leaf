#!/usr/bin/env python3
"""ce_annotate.py TAG: replace _DAT_xxxxxxxx in $WORK/out/TAG.c by import names, FUN_ addresses,
strings or values (16-bit view after s:) -> $WORK/out/TAG.a.c. Run after ce_decomp.sh."""
import sys,re,struct,glob,os
WORK=os.environ.get('WORK',os.path.join(os.getcwd(),'ghidra-work'))
tag=sys.argv[1]; W=os.path.join(WORK,'m',tag)
blocks=[]
for f in glob.glob(W+'/*.bin')+glob.glob(W+'/dec/*.bin'):
    pass
log=open(os.path.join(W,'blocks.txt')).read()
m=re.search(r'^%s code=(\S+) base=(\S+) pdata=\S* blocks=(.*)$'%tag,log,re.M)
code,base,rest=m.group(1),int(m.group(2),16),m.group(3).split()
blocks.append((base,open(code,'rb').read()))
for r in rest:
    p,a=r.rsplit('@',1); blocks.append((int(a,16),open(p,'rb').read()))
labels={}
for l in open(W+'/labels.txt'):
    a,n=l.split(); labels[int(a,16)]=n
def rd(a,n):
    for b,d in blocks:
        if b<=a and a+n<=b+len(d): return d[a-b:a-b+n]
def string(a):
    d=rd(a,2)
    if d is None: return None
    # utf16?
    raw=b''
    for i in range(0,400,2):
        c=rd(a+i,2)
        if c is None or c==b'\0\0': break
        raw+=c
    if len(raw)>=6:
        try:
            s=raw.decode('utf-16-le')
            if all(32<=ord(ch)<127 or ch in '\r\n\t' for ch in s): return 'L"%s"'%s.replace('\n','\\n').replace('\r','\\r')
        except: pass
    raw=b''
    for i in range(0,300):
        c=rd(a+i,1)
        if c is None or c==b'\0': break
        raw+=c
    if len(raw)>=4 and all(32<=x<127 or x in (9,10,13) for x in raw): return '"%s"'%raw.decode().replace('\n','\\n').replace('\r','\\r')
    return None
def sub(m):
    a=int(m.group(1),16); pre=m.group(0)
    d=rd(a,4)
    if d is None: return pre
    v=struct.unpack('<I',d)[0]
    if v in labels: return labels[v]
    s=string(v)
    if s: return s
    v2=struct.unpack('<H',d[:2])[0]
    if base<=v<base+len(blocks[0][1]): return 'FUN_%08x'%v
    return '0x%x/*%s|s:0x%x*/'%(v,pre,v2)
txt=open(os.path.join(WORK,'out','%s.c'%tag)).read()
txt=re.sub(r'_DAT_([0-9a-f]{8})',sub,txt)
open(os.path.join(WORK,'out','%s.a.c'%tag),'w').write(txt)
