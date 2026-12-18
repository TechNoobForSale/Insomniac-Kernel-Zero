"""Reproduce the G928F-specific experimental image. Run in this folder with the matching TWRP backup."""
from pathlib import Path
import struct,re,hashlib,gzip,json,sys
from asm import assemble
assert __debug__
path=Path(sys.argv[1] if len(sys.argv)>1 else '../upload/boot.emmc.win')
b=path.read_bytes()
sha=lambda t:hashlib.sha256(t).hexdigest()
assert sha(b)=='918dbd1f33737688f5b4da209f39be7d1bb50901881fd289a03f5d609ac78574'
assert b[:8]==b'ANDROID!' and len(b)==29360128
assert struct.unpack_from('<9I',b,8)==(21056828,0x10008000,3528661,0x11000000,0,0x10f00000,0x10000100,2048,1306624)
start=2048
k=b[start:start+21056828]
base=0xffffffc000205000
new=bytearray(k)
def u(i):return struct.pack('<I',i)
def ptr(i):return struct.pack('<Q',i+base)
def word(i):return struct.unpack_from('<I',k,i)[0]
manifest=[]
def put(o,val,desc,old=None):
 assert 0<o<o+len(val)<=len(k)
 assert k[o:o+len(val)]==(bytes(len(val)) if old is None else old),(o,desc)
 for r in manifest:assert o+len(val)<=r['offset'] or o>=r['offset']+r['bytes']
 new[o:o+len(val)]=val
 manifest.append(dict(offset=o,bytes=len(val),description=desc,original=sha(k[o:o+len(val)]),new=sha(val)))
def branch(i,d,link=True):
 assert (d-i)%4==0 and -2**27<=d-i<2**27
 return u((0x94000000 if link else 0x14000000)|(((d-i)//4)&0x3ffffff))
assert b'Magisk v13.3(1330)' in gzip.decompress(b[21059584:21059584+3528661])
# Original compressed kallsyms. Only resolve known, unique functions.
count=66077
o=12724224
assert word(o)==count
addresses=struct.unpack_from('<%dQ'%count,k,o-count*8-24)
assert addresses[0]==base+4096
tokens=k[0xcea000:].split(b'\0',256)[:256]
p=o+256
func={}
for va in addresses:
 n=k[p];s=b''.join(tokens[z] for z in k[p+1:p+1+n]).decode('latin1')
 p+=1+n
 func.setdefault(s[1:],[]).append(va-base)
assert func['linux_banner']==[k.index(b'Linux version 3.10.61SmokkieKERNEL_v2')]
assert func['__stop___modver']==[15093928] and func['__end_rodata']==[15097856]
# Read-only additions are in linker alignment after the module version list.
pll=15093952
attrs=pll+512
group=attrs+7*80
strings=group+128
gpll=pll+2048
limit=int(sys.argv[2]) if len(sys.argv)>2 else 772
assert limit in (772,852)
state=20165704
assert k.count(ptr(state))==1 and k.count(ptr(20108936))==1
const=dict(CAPS=state,STOCK=strings,LIT_DROP=state+8,GPU_DROP_MINUS4=state+196,MIF_DROP=state+232,
 MIF_LOCK=state+288,LINKED=state+296,GPU_ATTR=attrs+160,MIF_ATTR=attrs+240,GPU_MAX_ATTR=attrs+480,GPU_CAP=state+300,GPU_HW=state+304,
 G3D=18073856,MIF_V=20178960)
names=['cluster0_volt_table','cluster1_volt_table','volt_table','volt_table','cluster0_oc_limit','cluster1_oc_limit','max_clock']
data=bytearray(struct.pack('<II',1500000,2100000))
def string(s):
 pos=strings+len(data);data.extend(s.encode()+b'\0');return pos
ns=[string(s) for s in names]
const.update(FMT=string('%u %u\n'),ONE=string('%u\n'),MIF_ALIAS=string('17000010.devfreq_mif'))
put(strings,data,'Stock ceilings and sysfs strings')
assert strings+len(data)<=gpll and gpll+9*24<=15097856
code=Path('zen.S').read_text()
for key,v in const.items():code=code.replace('='+key,'='+hex(base+v))
binary,labels,rel=assemble(code)
entry=10496
def label(s):return labels[s]+entry
ext={}
assert func["get_limit_voltage"]==[6102992,6541568]
func["mif_get_limit_voltage"]=[6541568]
for i,t,s,a in rel:
 assert t in (282,283) and a==0 and len(func[s])==1,(s,t,a,func[s])
 dest=func[s][0]
 ext[s]=dest
 binary[i:i+4]=branch(entry+i,dest,t==283)
assert label('part1_end')<=12288 and label('part2_end')<=43008 and label('show_volt')==41056
assert k[10492:10496]==k[41048:41052]==bytes.fromhex('c0035fd6')
put(entry,binary[:labels['part1_end']],'AArch64 DVFS and device callbacks')
put(41056,binary[30560:],'AArch64 sysfs show/store code')
# Move the original 17 rates and terminator to immutable memory. Add two real rates.
old=k[state:state+432]
assert old[-24:]==bytes(24) and struct.unpack_from('<Q',old)[0]==1800000000
added=b''.join(struct.pack('<QIIII',mhz*1000000,p,m,0,0) for mhz,p,m in [(2000,3,250),(1900,6,475)])
put(pll,added+old,'Extended APOLLO PLL rates')
put(20999920,ptr(pll),'APOLLO PLL descriptor rate_table',ptr(state))
put(state,u(1500000)+u(2100000)+bytes(292)+u(772)+u(772)+u(limit)+bytes(120),'Boot limits and volatile shadow state in vacated PLL storage',old)
for i,(m,p) in enumerate([(250,3),(475,6)]):
 put(9771488+16*i+12,u((m<<16)|(p<<8)),'APOLLO transition PMS '+str(2000-i*100))
# Only the default ASV switch case is widened, retaining early silicon restrictions.
for pos,oldidx,name in [(17256492,2,'ATLAS'),(17257504,3,'APOLLO')]:
 put(pos,u(0x52800001),name+' default max_support_idx = L0',u(0x52800001+32*oldidx))
# Boot timers use stock frequencies. Do not change the bootloader clock measurement.
for pos,was,to in [(17256904,0xb94046c0,0xb94026c0),(17256912,0xb94046c0,0xb94026c0),(17257936,0xb9403680,0xb9402e80),(17257944,0xb9403680,0xb9402e80)]:
 put(pos,u(to),'Boot QoS stock frequency',u(was))
# Replace the unsupported GPU step, its limits, transition threshold and clock metadata.
assert func['gpu_dvfs_decide_max_clock']==[3352176]
assert func['gpu_dvfs_get_level']==[3364584]
assert k.count(ptr(20165080))==1 and k.count(ptr(18073856))==4
assert [word(18073856+48*j) for j in range(8)]==[800,772,700,600,544,420,350,266]
for i in range(4):
 assert k[18072960+16*i:18072968+16*i]==ptr(18073856) and word(18073024+16*i)==8
for i in (18072800,18072816,18073856): put(i,u(852),'Mali 852 MHz maximum / limit / top DVFS row',u(800))
put(18073860,u(0),'852 requires a valid ASV result during GPU initialization',u(900000))
put(18073920,u(99),'Permit promotion from 772 MHz at 100 percent load',u(100))
# Seven divisors plus alignment in the input. Restore index mapping after inserting top.
put(9480256,struct.pack('<8I',3,3,3,3,3,2,2,2),'HPM dividers for 852 through 266',struct.pack('<8I',3,3,3,3,2,2,2,0))
assert word(3353036)==0x91010301 and word(3353040)==0xb8b9d821
oldg=k[20165080:20165080+8*24]
assert oldg[-24:]==bytes(24)
put(gpll,struct.pack('<Q4I',852000000,6,213,0,0)+oldg,'G3D PLL rates with 852 MHz')
put(20999240,ptr(gpll),'G3D PLL descriptor rate_table',ptr(20165080))
# Use one final ceiling for the normal and deferred paths, also for manual clocks.
put(3364868,u(0x34000000|((3365036-3364868)//4<<5)),'Disabled governor also passes through cap',u(0x340005a0))
for i,orig in [(3366676,0x2a1603e0),(3369168,0x2a1703e0)]:
 put(i,u(0x2a1503e0),'Give closed-loop firmware the selected clock index',u(orig))
# Check return codes before raising the clock or lowering the voltage.
for site,finish in [(3366716,3366776),(3366752,3366776),(3369212,3369272),(3369248,3369272)]:
 dst=func['exynos_set_ema'][0]
 a=u(0x2a1403e1); c=u(0x52800080)
 original=(a+c if site in (3366716,3369212) else c+a)+branch(site+8,dst)
 put(site,u(0x35000000|((finish-site)//4<<5))+a+branch(site+8,label('gpu_ema')),'G3D paired transition error guard',original)
# Descriptor data: frequency/voltage/delta, strides, number, excluded index, minimum.
rows=[(20109596,25279064,state+8,8,4,17,-1,500000),
 (20109268,25278840,state+104,8,4,20,-1,500000),
 (18073856,18073860,state+200,48,48,8,-1,500000),
 (20178952,20178960,state+232,24,24,13,8,500000),
 (20109596,0,state,8,0,6,-1,1500000),
 (20109268,0,state+4,8,0,5,-1,2100000),
 (18073856,0,state+300,48,0,8,-1,266)]
for j,(f,v,drop,df,dv,n,skip,low) in enumerate(rows):
 typ='volt' if j<4 else 'cap'
 desc=ptr(ns[j])+struct.pack('<Q',0o600)+ptr(label('show_'+typ))+ptr(label('store_'+typ))
 desc+=ptr(f)+(ptr(v) if v else bytes(8))+ptr(drop)+struct.pack('<IIIiII',df,dv,n,skip,low,[1200000,1300000,1000000,1000000,0,0,0][j])
 assert len(desc)==80
 put(attrs+80*j,desc,names[j]+' descriptor '+str(j))
# Retain seven original attributes, insert four CPU controls before the NULL.
assert k[20108992:20109000]==bytes(8)
put(group,k[20108936:20108992]+b''.join(ptr(attrs+80*j) for j in (0,1,4,5))+bytes(8),'mp-cpufreq attribute list')
put(20108832,ptr(group),'mp-cpufreq group pointer',ptr(20108936))
sites={3372840:('gpu_configure',0x97ffebd2),3365040:('gpu_limit',0x97ffff8e),
3366660:('gpu_margin',0x0b140014),3369152:('gpu_margin',0x0b140014),
6545836:('mif_bound',0x97fffbd5),6546256:('mif_bound',0x97fffb6c),6546572:('mif_bound',0x97fffb1d),
6104944:('policy_init',0x97fff9af),6106780:('cap_target',0xb940077b),6107080:('cpu_uv',0xb8607b40),
3366028:('gpu_uv',0xb94004a0),6545820:('mif_uv_a',0xb9459000),6546168:('mif_uv_a',0xb9459000),
6546556:('mif_uv_b',0xf942cac0),3392236:('gpu_add',0x9400cb0a),3392380:('gpu_del',0x9400cb0f),
6553140:('mif_add',0x97ec3dc6),6551840:('mif_del',0x97ffeb04)}
for i,(s,w) in sites.items():put(i,branch(i,label(s)),s,u(w))
# Preserve every nonkernel byte including Magisk 13.3's existing header and tail.
image=b[:start]+new+b[start+len(k):]
name=f'ZEN-G928F-v02-GPU{limit}-experimental.img'
Path(name).write_bytes(image)
out=dict(filename=name,default_max=limit,original=sha(b),image=sha(image),kernel=sha(new),ramdisk=sha(b[21059584:21059584+3528661]),dt=sha(b[24588288:25894912]),sections=manifest,
 labels={s:label(s) for s in labels if s and s not in ext},external=ext,constants=const)
Path('layout.json').write_text(json.dumps(out,indent=2))
print('Image',name,sha(image),len(image),'code lengths',labels['part1_end'],labels['part2_end']-30560, 'edits',len(manifest))
