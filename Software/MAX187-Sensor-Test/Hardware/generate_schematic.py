#!/usr/bin/env python3
"""Generate native EasyEDA Standard project/single-sheet source and an SVG preview.
No external libraries or EasyEDA service needed. Schematic-only, not PCB-ready.
"""
import json
from pathlib import Path
from html import escape

OUT=Path(__file__).resolve().parent
shapes=[]; svg=[]; seq=0; pins={}; wirepaths=[]; labels={}
BODY='#8D2323'; WIRE='#008800'; NET='#0000CC'; BLACK='#202B3A'
def gid():
    global seq
    seq+=1
    return 'gge'+str(seq)
def pts(p):return ' '.join(f'{x} {y}' for x,y in p)
def text(x,y,s,size=9,color=BLACK,anchor='start',weight='',mark='L'):
    svg.append(f'<text x="{x}" y="{y}" font-size="{size*1.333:.1f}" fill="{color}" text-anchor="{anchor}" font-weight="{weight or "normal"}">{escape(s)}</text>')
    return '~'.join(['T',mark,str(x),str(y),'0',color,'Arial',f'{size}pt',weight,'normal','','comment',s,'1',anchor,gid(),'0',''])
def rect(x,y,w,h,stroke=BODY,fill='#FFFDF3',width=1):
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')
    return f'R~{x}~{y}~~~{w}~{h}~{stroke}~{width}~0~{fill}~{gid()}~0~'
def pl(p,color=BODY,width=1,kind='PL'):
    svg.append(f'<polyline points="{pts(p)}" fill="none" stroke="{color}" stroke-width="{width}"/>')
    return f'{kind}~{pts(p)}~{color}~{width}~0~none~{gid()}~0'
def wire(*p):
    assert len(p)>=2 and all(a[0]==b[0] or a[1]==b[1] for a,b in zip(p,p[1:]))
    wirepaths.append(p);shapes.append(pl(p,WIRE,1.5,'W'))
def label(x,y,name,anchor='start',offset=2):
    assert (x,y) not in labels or labels[x,y]==name
    labels[x,y]=name
    tx=x+offset if anchor=='start' else x-offset
    svg.append(f'<circle cx="{x}" cy="{y}" r="1.6" fill="{NET}"/><text x="{tx}" y="{y-5}" font-size="11" fill="{NET}" text-anchor="{anchor}">{escape(name)}</text>')
    shapes.append(f'N~{x}~{y}~0~{NET}~{name}~{gid()}~{anchor}~{tx}~{y-5}~Arial~8pt~0')
def junction(x,y):
    svg.append(f'<circle cx="{x}" cy="{y}" r="2.8" fill="{WIRE}"/>')
    shapes.append(f'J~{x}~{y}~2.5~{WIRE}~{gid()}~0')
def pin(ref,num,name,x,y,direction,elect=0,length=20,show=True):
    # Direction specifies where the symbol body is relative to the connection point.
    dx,dy,rot={'L':(1,0,180),'R':(-1,0,0),'T':(0,1,90),'B':(0,-1,270)}[direction]
    x2,y2=x+dx*length,y+dy*length
    path=f'M {x} {y} '+('h '+str(dx*length) if dx else 'v '+str(dy*length))
    svg.append(f'<path d="{path}" fill="none" stroke="{BODY}" stroke-width="1.2"/><circle cx="{x}" cy="{y}" r="1.8" fill="#999999"/>')
    if dx:
        nx,ny=x2+dx*3,y+4; na='start' if dx>0 else 'end'
        px,py=x+dx*(length/2),y-4; pa='middle'
    else:
        nx,ny=x+4,y2+dy*12;na='start';px,py=x+4,y+dy*(length/2);pa='start'
    if show:
        svg.append(f'<text x="{nx}" y="{ny}" font-size="11" fill="{BLACK}" text-anchor="{na}">{escape(name)}</text>')
        svg.append(f'<text x="{px}" y="{py}" font-size="9" fill="{BODY}" text-anchor="{pa}">{num}</text>')
    v=int(show); pins[(ref,str(num))]=(x,y)
    return (f'P~show~{elect}~{num}~{x}~{y}~{rot}~{gid()}~0^^{x}~{y}^^{path}~{BODY}'
            f'^^{v}~{nx}~{ny}~0~{name}~{na}~Arial~8pt~{BLACK}'
            f'^^{v}~{px}~{py}~0~{num}~{pa}~Arial~7pt~{BODY}'
            f'^^0~{x2}~{y2}^^0~M {x2-2} {y2-2} L {x2} {y2} L {x2-2} {y2+2}')
def lib(ref,value,x,y,parts,package=''):
    # Embedded local symbols; no library UUID/footprint dependency.
    attr=f'package`{package}`name`{value}`pre`{ref}`Contributor`EWJ'
    shapes.append(f'LIB~{x}~{y}~{attr}~~0~{gid()}~~~0~~no~yes#@$'+'#@$'.join(parts))
def box(ref,value,x,y,w,h,left=(),right=(),package=''):
    parts=[rect(x,y,w,h),text(x,y-18,ref,9,'#000080',mark='P',weight='bold'),text(x+30,y-18,value,9,'#000080',mark='N')]
    for n,name,yy,e in left:parts.append(pin(ref,n,name,x-20,yy,'L',e))
    for n,name,yy,e in right:parts.append(pin(ref,n,name,x+w+20,yy,'R',e))
    lib(ref,value,x,y,parts,package)
def resistor(ref,value,x,y,vertical=False):
    if not vertical:
        p=[rect(x-24,y-7,48,14,fill='none'),text(x,y-20,ref,9,'#000080','middle',mark='P'),text(x,y+24,value,9,'#000080','middle',mark='N'),
           pin(ref,1,'1',x-44,y,'L',length=20,show=False),pin(ref,2,'2',x+44,y,'R',length=20,show=False)]
    else:
        p=[rect(x-7,y-24,14,48,fill='none'),text(x+16,y-4,ref,9,'#000080',mark='P'),text(x+16,y+12,value,9,'#000080',mark='N'),
           pin(ref,1,'1',x,y-44,'T',length=20,show=False),pin(ref,2,'2',x,y+44,'B',length=20,show=False)]
    lib(ref,value,x,y,p,'AXIAL')
def capacitor(x,y):
    ref='C1'
    p=[pl([(x-14,y-4),(x+14,y-4)]),pl([(x-14,y+4),(x+14,y+4)]),
       text(x+19,y-8,'C1',9,'#000080',mark='P'),text(x+19,y+8,'4.7uF*',9,'#000080',mark='N'),
       pin(ref,1,'1',x,y-24,'T',length=20,show=False),pin(ref,2,'2',x,y+24,'B',length=20,show=False),
       text(x-20,y-11,'+',9,BODY)]
    lib(ref,'4.7uF',x,y,p)

shapes.append(text(40,37,'EWJ | MAX187 humidity sensor retrofit',17,BLACK,weight='bold'))
shapes.append(text(40,58,'Raspberry Pi 4B - existing sensor board and custom DB25 harness - 2026-12-31',10,BLACK))
shapes.append(pl([(40,72),(1040,72)],'#B5C1CB'))
# Existing three-wire sensor: actual model and supply routing not established.
box('S1','Unknown humidity sensor',120,125,145,100,
    left=[(1,'V+',150,4),(3,'GND',195,4)],right=[(2,'OUT',170,2)])
wire((100,150),(40,150));label(40,150,'SENS_VCC')
wire((100,195),(40,195));label(40,195,'GND')
# ADC with actual DIP-8 pin numbers.
box('U1','MAX187 (DIP-8)',410,100,150,190,
    left=[(1,'VDD',125,4),(2,'AIN',170,1),(3,'SHDN',215,1),(4,'REF',260,0)],
    right=[(8,'SCLK',125,1),(7,'CS',170,1),(6,'DOUT',215,2),(5,'GND',260,4)],package='DIP-8')
wire((285,170),(390,170));label(310,170,'SENSOR_AIN')
wire((390,125),(325,125));label(325,125,'+5V')
wire((390,215),(325,215));label(325,215,'+5V')
wire((390,260),(325,260));label(325,260,'VREF')
wire((580,125),(650,125));label(610,125,'SCLK')
wire((580,170),(650,170));label(610,170,'CS')
wire((580,260),(650,260));label(610,260,'GND')
# DOUT divider fitted ahead of DB25 signal; nominal values supplied during retrofit.
resistor('R1','10k*',730,215)
wire((580,215),(686,215));label(590,215,'DOUT_RAW')
wire((774,215),(860,215));wire((860,215),(1000,215));label(900,215,'DOUT_3V')
resistor('R2','15k*',860,290,True)
wire((860,215),(860,246));junction(860,215)
wire((860,334),(860,365));label(860,365,'GND')
shapes.append(text(900,240,'3.0 V nominal',9,BLACK))
# Reference capacitor shown as inferred datasheet configuration, not verified trace.
capacitor(460,360)
wire((460,336),(460,315));label(460,315,'VREF')
wire((460,384),(460,405));label(460,405,'GND')
shapes.append(text(40,255,'Sensor supply routing and',9,BLACK))
shapes.append(text(40,270,'element type not identified.',9,BLACK))
shapes.append(text(40,285,'S1 numbers are logical only.',9,BLACK))
shapes.append(text(40,310,'SHDN high and REF capacitor',9,BLACK))
shapes.append(text(40,325,'connections are inferred.*',9,BLACK))
shapes.append(pl([(40,430),(1040,430)],'#B5C1CB'))
shapes.append(text(40,453,'Custom DB25 harness (mated pair) to Pi 40-pin header',12,BLACK,weight='bold'))
ys=[520,550,580,610,640]
entries=[(2,24,'CS','GPIO8 / CS','Blue'),(3,23,'SCLK','GPIO11 / SCLK','White/Blue'),(12,21,'DOUT_3V','GPIO9 / DOUT','Brown'),(16,6,'GND','GND','White/Orange'),(17,2,'+5V','5V','Orange')]
box('J1','DB25 used pins',145,500,185,160,right=[(a,n,y,0) for (a,b,n,pi,col),y in zip(entries,ys)])
box('J2','Pi header used pins',770,500,215,160,left=[(b,pi,y,0) for (a,b,n,pi,col),y in zip(entries,ys)])
for (a,b,n,pi,col),y in zip(entries,ys):
    wire((350,y),(750,y));label(380,y,n)
    shapes.append(text(570,y-5,col,8,BLACK,'middle'))
shapes.append(text(40,689,'* R1/R2 nominal recommended values; measure installed resistors. C1 and SHDN topology inferred. VREF nominal 4.096 V.',9,BLACK))
shapes.append(text(40,707,'DB25 pins 16/17 are repurposed: NEVER connect this modified assembly to a legacy PC parallel port.',9,'#B91C1C',weight='bold'))
shapes.append(text(40,725,'Read-only bench test; no humidity calibration, no pressure rating or equipment control implied.',9,BLACK))

# Validate electrical connectivity using the actual encoded wires/pins/labels, not just a drawing.
# Sample every orthogonal wire segment at integer coordinates, union shared endpoints.
parent={}
def find(a):
    parent.setdefault(a,a)
    if parent[a]!=a:parent[a]=find(parent[a])
    return parent[a]
def join(a,b):
    a,b=find(a),find(b)
    if a!=b:parent[b]=a
for p in wirepaths:
    for a,b in zip(p,p[1:]):
        dx=(b[0]>a[0])-(b[0]<a[0]);dy=(b[1]>a[1])-(b[1]<a[1])
        length=abs(b[0]-a[0])+abs(b[1]-a[1])
        for k in range(length+1):join(a,(a[0]+dx*k,a[1]+dy*k))
root_labels={}
for pos,name in labels.items():
    assert pos in parent, f'label off wire: {name} {pos}'
    root_labels.setdefault(find(pos),set()).add(name)
assert all(len(s)==1 for s in root_labels.values()),root_labels
actual={}
for p,pos in pins.items():
    assert pos in parent,f'unwired pin {p}'
    ns=root_labels.get(find(pos),set())
    assert len(ns)==1,f'unnamed or shorted pin {p}: {ns}'
    actual['.'.join(p)]=next(iter(ns))
expected={'S1.1':'SENS_VCC','S1.2':'SENSOR_AIN','S1.3':'GND',
          'U1.1':'+5V','U1.2':'SENSOR_AIN','U1.3':'+5V','U1.4':'VREF','U1.5':'GND',
          'U1.6':'DOUT_RAW','U1.7':'CS','U1.8':'SCLK','R1.1':'DOUT_RAW','R1.2':'DOUT_3V',
          'R2.1':'DOUT_3V','R2.2':'GND','C1.1':'VREF','C1.2':'GND'}
for a,b,n,pi,col in entries:expected[f'J1.{a}']=n;expected[f'J2.{b}']=n
assert actual==expected,(actual,expected)
sheet={'head':{'docType':'1','editorVersion':'6.5.54','newgId':True,'hasIdFlag':True,'c_para':{'Prefix Start':'1'},'c_spiceCmd':None,'x':'0','y':'0','importFlag':0,'transformList':'','isSheet':True},
       'canvas':'CA~1100~780~#FFFFFF~yes~#CCCCCC~10~1100~780~line~10~pixel~5~0~0','shape':shapes,'BBox':{'x':35,'y':10,'width':1010,'height':730},'colors':{}}
project={'editorVersion':'6.5.54','docType':'5','title':'EWJ MAX187 Pi retrofit','description':'Read-only bench-test wiring; not PCB-ready','colors':{},
         'schematics':[{'docType':'1','title':'MAX187 sensor and Pi harness','description':'Verified GPIO mapping; inferred sensor supply and reference details','dataStr':sheet}]}
for name,obj in [('EWJ_MAX187_Pi_Schematic.json',project),('EWJ_MAX187_Pi_Sheet.json',sheet),('EWJ_MAX187_Pin_Nets.json',actual)]:
    (OUT/name).write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')
(OUT/'EWJ_MAX187_Pi_Preview.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="780" viewBox="0 0 1100 780" font-family="Arial,sans-serif"><rect width="1100" height="780" fill="white"/>\n'+'\n'.join(svg)+'\n</svg>\n')
print(f'PASS: {len(actual)} pins, {len(set(actual.values()))} named nets; {len(shapes)} editable EasyEDA primitives')
