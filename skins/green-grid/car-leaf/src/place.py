import math, io, os, sys, zlib, struct
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE); sys.path.insert(0,os.path.join(HERE,'../../../../tools'))
from PIL import Image
import mkleaf
PAL=[mkleaf.BODY,mkleaf.EDGE,mkleaf.GLASS,mkleaf.ROOF,mkleaf.LAMP,mkleaf.TAIL]
def frame(heading, size=(95,95), back=22, hard=True, L=40, W=20):
    SS=mkleaf.SS
    car=mkleaf.leaf(L,W)
    r=car.rotate(-heading, resample=Image.BICUBIC, expand=True)
    big=Image.new('RGBA',(size[0]*SS,size[1]*SS),(0,0,0,0))
    a=math.radians(heading)
    cx=size[0]*SS/2 - math.sin(a)*back*SS; cy=size[1]*SS/2 + math.cos(a)*back*SS
    big.alpha_composite(r,(int(cx-r.width/2),int(cy-r.height/2)))
    im=big.resize(size, Image.LANCZOS)
    if hard:
        px=im.load()
        for y in range(size[1]):
            for x in range(size[0]):
                r_,g,b,al=px[x,y]
                if al<110: px[x,y]=(0,0,0,0); continue
                c=min(PAL,key=lambda p:(p[0]-r_)**2+(p[1]-g)**2+(p[2]-b)**2)
                px[x,y]=c
    return im
def pngsize(im):
    import rom_png as RP
    w,h=im.size; raw=im.tobytes()
    rows=[bytearray(raw[y*w*4:(y+1)*w*4]) for y in range(h)]
    ihdr=struct.pack('>IIBBBBB',w,h,8,6,0,0,0)
    return RP._pack(ihdr,[0]*h,rows,4)
