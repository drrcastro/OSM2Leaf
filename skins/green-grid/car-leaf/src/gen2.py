"""Leaf car marks fitted to the rooms of the car arrows on a card (index = rom_png list index).

    gen2.py CARD OUTDIR [--paint NAME|#RRGGBB] [--write]

--paint picks the car's colour (mkleaf.PAINTS: blue-ocean, glacier-white, super-black, ...,
or any #RRGGBB; default the green-grid green). --write also puts the pictures onto CARD
(tools/rom_png.py replace --write). Run it on a card whose arrows are the factory ones, or
on one that already carries a car mark made here: a picture must fit the room there."""
import sys, os, math, subprocess
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE); sys.path.insert(0,os.path.join(HERE,'../../../../tools'))
args=sys.argv[1:]
write='--write' in args
if write: args.remove('--write')
if '--paint' in args:
    i=args.index('--paint'); os.environ['LEAF_COLOUR']=args[i+1]; del args[i:i+2]
import mkleaf
mkleaf.paint_rgb(os.environ.get('LEAF_COLOUR') or 'green')     # an unknown paint stops here
import rom_png as RP, place, gen
from PIL import Image
card=args[0]; out=args[1]; os.makedirs(out,exist_ok=True)
data=RP.load(card); table=RP.check_copies(data)
two=[i for i,t in enumerate(table) if t[2:]==(95,95)]; three=[i for i,t in enumerate(table) if t[2:]==(95,56)]
assert len(two)==128 and len(three)==48
def fit(base, dark, room):
    for q,alpha in ((32,True),(48,True),(64,True),(64,False),(96,False),(128,False)):
        im=base.copy()
        if not alpha:   # binary alpha
            d=im.load()
            for y in range(im.height):
                for x in range(im.width):
                    p=d[x,y]; d[x,y]=p[:3]+((255,) if p[3]>=110 else (0,))
        b=place.pngsize(gen.quant(im,dark=dark,q=q))
        if len(b)<=room: return b,(q,alpha)
    return None,None
stats={}
for k,i in enumerate(two):
    h=(180+(k//2)*5.625)%360
    b,how=fit(place.frame(h,back=21,hard=False,L=44,W=22), k%2==1, RP._room(data,table,i))
    assert b, i; stats[how]=stats.get(how,0)+1; open('%s/%03d.png'%(out,i),'wb').write(b)
for k,i in enumerate(three):
    b,how=fit(gen.view3d((k//2)*15), k%2==1, RP._room(data,table,i))
    assert b, i; stats[how]=stats.get(how,0)+1; open('%s/%03d.png'%(out,i),'wb').write(b)
print(stats)
if write:
    subprocess.run([sys.executable, os.path.join(HERE, '../../../../tools/rom_png.py'), card, 'replace', out, '--write'], check=True)
