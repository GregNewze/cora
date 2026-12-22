import numpy as np, sys
from PIL import Image
rs=None; data=0; wr=1; bytes_=[]
for l in open('gpio.log'):
    p=l.split()
    if p[0]!='W': continue
    reg,v=p[1],int(p[2],16)
    if reg=='SET0':
        if v&0x10: rs=1
        data|=v&0xff000
        if v&0x4 and wr==0: bytes_.append((rs,(data>>12)&0xff))
        if v&0x4: wr=1
    elif reg=='CLR0':
        if v&0x10: rs=0
        data&=~(v&0xff000)
        if v&0x4: wr=0
# replay
G=np.zeros((400,240),np.uint16)   # [V][H]
regs={}; cmd=[]; pend=[]; hs=he=vs=ve=h=vv=0; reg=None
def px(c):
    global h,vv
    G[vv%400,h%240]=c
    vv+=1
    if vv>ve: vv=vs; h+=1
    if h>he: h=hs
i=0
while i<len(bytes_):
    r,b=bytes_[i]
    if r==0:
        reg=(b<<8)|bytes_[i+1][1]; i+=2; continue
    val=(b<<8)|bytes_[i+1][1]; i+=2
    if reg==0x202: px(val); continue
    regs[reg]=val
    if reg==0x210: hs=val
    if reg==0x211: he=val
    if reg==0x212: vs=val
    if reg==0x213: ve=val
    if reg==0x200: h=val
    if reg==0x201: vv=val
rgb=np.zeros((400,240,3),np.uint8)
rgb[...,0]=((G>>11)&31)*255//31; rgb[...,1]=((G>>5)&63)*255//63; rgb[...,2]=(G&31)*255//31
Image.fromarray(rgb).resize((480,800),Image.NEAREST).save('frame.png')
print('ok')
