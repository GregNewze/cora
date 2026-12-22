rs=None; data=0; wr=1; ev=[]
for l in open('gpio.log'):
    p=l.split()
    if p[0]=='#':
        if p[1]=='sleep': ev.append(('sleep',p[2]))
        continue
    if p[0]!='W': continue
    reg,v=p[1],int(p[2],16)
    if reg=='SET0':
        if v&0x10: rs=1
        if v&0x8: ev.append(('rst','1'))
        data|=v&0xff000
        if v&0x4 and wr==0: ev.append(('b',rs,(data>>12)&0xff))
        if v&0x4: wr=1
    elif reg=='CLR0':
        if v&0x10: rs=0
        if v&0x8: ev.append(('rst','0'))
        data&=~(v&0xff000)
        if v&0x4: wr=0
# group
items=[]; cmdb=[]; datab=[]
def fl():
    global cmdb,datab
    if cmdb or datab:
        items.append(('W', bytes(cmdb).hex(), bytes(datab)))
    cmdb=[];datab=[]
for e in ev:
    if e[0]!='b': fl(); items.append(e); continue
    _,r,b=e
    if r==0:
        if datab: fl()
        cmdb.append(b)
    else: datab.append(b)
fl()
lines=[]
for it in items:
    if it[0]=='W':
        d=it[2]
        lines.append(f"R{it[1]} = {d.hex() if len(d)<=8 else f'[{len(d)} bytes] '+d[:12].hex()+'...'}")
    else: lines.append(f'{it[0]} {it[1]}')
open('seq2.txt','w').write('\n'.join(lines))
print(len(lines))
