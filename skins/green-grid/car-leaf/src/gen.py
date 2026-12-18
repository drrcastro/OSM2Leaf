"""All map car marks as a top view of a Leaf: 2D (95x95, 64 headings x 2 shades) and 3D (95x56, 24 x 2)."""
import math, os, sys, struct
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE); sys.path.insert(0,os.path.join(HERE,'../../../../tools'))
from PIL import Image
import mkleaf, place
SS=mkleaf.SS
def quant(im, dark=False, q=32):
    d=im.load()
    for y in range(im.height):
        for x in range(im.width):
            r,g,b,a=d[x,y]
            a=0 if a<40 else 255 if a>215 else (a//64)*64+32
            if a==0: d[x,y]=(0,0,0,0); continue
            if dark: r,g,b=int(r*.78),int(g*.78),int(b*.78)
            d[x,y]=tuple(min(255,(v+q//2)//q*q) for v in (r,g,b))+(a,)
    return im
def shadow(car):
    """Car with a dark side under it, for the 3D view."""
    sh=Image.new('RGBA',car.size,(0,0,0,0)); a=car.split()[3]
    sh.paste((6,40,18,255),(0,0),a)
    out=Image.new('RGBA',(car.width,car.height+3*SS),(0,0,0,0)); out.alpha_composite(sh,(0,3*SS)); out.alpha_composite(car,(0,0)); return out
def view3d(g, L=38, W=19, back=21):
    s=0.58; Wd,Hd=95,round(56/s)
    car=mkleaf.leaf(L,W)
    r=car.rotate(-g,resample=Image.BICUBIC,expand=True)
    big=Image.new('RGBA',(Wd*SS,Hd*SS),(0,0,0,0))
    a=math.radians(g); cx=47.5*SS-math.sin(a)*back*SS; cy=(24/s)*SS+math.cos(a)*back*SS
    big.alpha_composite(r,(int(cx-r.width/2),int(cy-r.height/2)))
    big=big.resize((Wd*SS,56*SS),Image.BICUBIC)
    big=shadow(big).crop((0,0,Wd*SS,56*SS))
    return big.resize((95,56),Image.LANCZOS)
