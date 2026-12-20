"""Top view of a Nissan Leaf (own drawing) as the map car mark. Car points up in local coords."""
import math, io, sys
from PIL import Image, ImageDraw
SS=8
import os
# Paint of the car: LEAF_COLOUR = a name of PAINTS or #RRGGBB (gen2.py --paint sets it).
# The default is the green of the green-grid skin. Body colours are near the 2011-2012 ZE0
# paints as they look on a map, not factory paint codes.
PAINTS = {
    'green': (60, 255, 120),            # the green-grid skin
    'blue': (80, 165, 220),             # Blue Ocean, the owner's car
    'blue-ocean': (80, 165, 220),
    'glacier-white': (236, 238, 240),
    'pearl-white': (244, 242, 234),
    'brilliant-silver': (186, 192, 198),
    'super-black': (34, 36, 40),
    'red-alert': (200, 30, 36),
    'cayenne-red': (150, 24, 30),
    'metallic-slate': (96, 104, 112),
    'coulis-red': (176, 20, 40),
}


def paint_rgb(name):
    """(r, g, b) of a PAINTS name or a #RRGGBB code."""
    n = name.strip().lower().replace(' ', '-').replace('_', '-')
    if n in PAINTS:
        return PAINTS[n]
    h = n.lstrip('#')
    if len(h) == 6 and all(c in '0123456789abcdef' for c in h):
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    raise ValueError('unknown paint %r: one of %s, or #RRGGBB' % (name, ', '.join(sorted(PAINTS))))


def scheme(rgb):
    """Body, edge, glass, roof and 3D side colours from the body colour. A dark car gets a
    light edge, so it still stands out on the map."""
    r, g, b = rgb
    light = (0.299 * r + 0.587 * g + 0.114 * b) > 70
    mul = lambda f: tuple(max(0, min(255, round(v * f))) for v in rgb) + (255,)
    if rgb == PAINTS['green']:          # the green-grid set exactly as drawn first
        return (60, 255, 120, 255), (8, 60, 26, 255), (10, 40, 24, 255), (40, 200, 95, 255), (6, 40, 18, 255)
    if rgb == PAINTS['blue']:           # ../car-leaf-blue as drawn first
        return (80, 165, 220, 255), (12, 44, 72, 255), (14, 30, 46, 255), (58, 135, 190, 255), (10, 32, 56, 255)
    edge = mul(0.18) if light else (200, 204, 210, 255)
    glass = mul(0.15) if light else (90, 110, 130, 255)
    side = mul(0.13) if light else (12, 12, 14, 255)
    return rgb + (255,), edge, glass, mul(0.8) if light else mul(1.6), side


BODY, EDGE, GLASS, ROOF, SIDE = scheme(paint_rgb(os.environ.get('LEAF_COLOUR') or 'green'))
LAMP=(255,243,160,255); TAIL=(255,60,60,255)

def rrect(d, box, r, **kw): d.rounded_rectangle(box, r, **kw)

def leaf(L=44, W=22):
    """RGBA image of the car, size (W+4)*SS x (L+4)*SS, front at top."""
    w,h=(W+4)*SS,(L+4)*SS; im=Image.new('RGBA',(w,h),(0,0,0,0)); d=ImageDraw.Draw(im)
    s=SS; x0,y0=2*s,2*s; X=lambda f:x0+f*W*s; Y=lambda f:y0+f*L*s
    # body: rounded nose, straight sides, flat-ish tail
    pts=[]
    for i in range(0,181,10):   # nose arc
        a=math.radians(180+i); pts.append((X(0.5+0.5*math.cos(a)), Y(0.16+0.16*math.sin(a))))
    pts+= [(X(1.0),Y(0.30)),(X(0.98),Y(0.93)),(X(0.90),Y(1.0)),(X(0.10),Y(1.0)),(X(0.02),Y(0.93)),(X(0.0),Y(0.30))]
    d.polygon(pts, fill=BODY, outline=EDGE, width=int(1.3*s))
    # mirrors
    for sx in (-1,1):
        cx=X(0.5+sx*0.56); d.ellipse((cx-1.6*s,Y(0.36)-1.2*s,cx+1.6*s,Y(0.36)+1.2*s), fill=BODY, outline=EDGE, width=s)
    # headlamps: long bulges up the hood
    for sx in (-1,1):
        cx=0.5+sx*0.33
        d.polygon([(X(cx-0.10),Y(0.06)),(X(cx+0.10),Y(0.06)),(X(cx+0.07),Y(0.24)),(X(cx-0.07),Y(0.24))], fill=LAMP)
    # windscreen, roof, rear window
    d.polygon([(X(0.12),Y(0.40)),(X(0.88),Y(0.40)),(X(0.82),Y(0.30)),(X(0.18),Y(0.30))], fill=GLASS)
    rrect(d,(X(0.14),Y(0.41),X(0.86),Y(0.80)), 3*s, fill=ROOF)
    d.polygon([(X(0.16),Y(0.81)),(X(0.84),Y(0.81)),(X(0.80),Y(0.90)),(X(0.20),Y(0.90))], fill=GLASS)
    # tail lamps
    for sx in (-1,1):
        cx=0.5+sx*0.38; d.rectangle((X(cx-0.07),Y(0.955),X(cx+0.07),Y(0.99)), fill=TAIL)
    return im

def frame(heading, size=(95,95), back=25, squash=1.0):
    """Car centre `back` px behind the image centre, pointing to `heading` (deg, 0 = up)."""
    car=leaf()
    big=Image.new('RGBA',(size[0]*SS,size[1]*SS*2),(0,0,0,0))
    r=car.rotate(-heading, resample=Image.BICUBIC, expand=True)
    a=math.radians(heading); cx=size[0]*SS/2 - math.sin(a)*back*SS; cy=size[1]*SS - (-math.cos(a))*back*SS*1
    big.alpha_composite(r,(int(cx-r.width/2),int(cy-r.height/2)))
    big=big.resize((size[0],size[1]*2), Image.LANCZOS)
    if squash!=1.0:
        pass
    return big.crop((0,size[1]//2,size[0],size[1]//2+size[1]))

