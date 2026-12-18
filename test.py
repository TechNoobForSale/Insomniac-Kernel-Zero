from execute import *
import sys,gzip,hashlib
assert __debug__
bak=Path(sys.argv[1] if len(sys.argv)>1 else '../upload/boot.emmc.win').read_bytes()
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(bak)=='918dbd1f33737688f5b4da209f39be7d1bb50901881fd289a03f5d609ac78574'
assert sha(img)==info['image'] and len(img)==len(bak)==29360128
assert img[:2048]==bak[:2048] and img[2048+len(raw):24588288]==bak[2048+len(raw):24588288] and img[25894912:]==bak[25894912:]
assert sha(raw)==info['kernel'] and sha(img[24588288:25894912])==info['dt']
assert sha(img[21059584:24588245])==info['ramdisk']
undo=bytearray(img)
assert len(info['dt_edits'])==12
for e in info['dt_edits']:
 i=e['file_offset']
 assert 24588288+1120256<=i<25894912-3
 assert struct.unpack_from('>I',img,i)[0]==e['new'] and struct.unpack_from('>I',bak,i)[0]==e['old']
 undo[i:i+4]=bak[i:i+4]
assert undo[24588288:]==bak[24588288:]
assert len(info['sections'])==info['parent_sections']+7
for e in info['sections'][info['parent_sections']:]:
 i=e['offset']+2048
 undo[i:i+e['bytes']]=bak[i:i+e['bytes']]
assert sha(undo)==info['parent']=={772:'a07da068b8e0c6fd3f19eb1047f54765ee32d789c5fb6823e86fe01f13260b1c',852:'3bb52f0670c5dba0608b2e42255f3f28118e33aa50b39bd5e7b0aeddba61df14'}[info['default_max']]
assert raw[17544958:17544958+65].rstrip(bytes(1))==b'3.10.61-Insomniac Kernel Zero'
assert raw[8925304:].startswith(b'Linux version 3.10.61-Insomniac Kernel Zero (luck@smk)')
print('PASS name and exact v0.2 parent recovered by reversing this revision alone')
rev=bytearray(raw)
for edit in info['sections']:
 i=edit['offset'];j=i+edit['bytes'];orig=bak[2048+i:2048+j]
 assert sha(orig)==edit['original'] and sha(rev[i:j])==edit['new']
 rev[i:j]=orig
assert rev==bak[2048:2048+len(raw)]
assert b'Magisk v13.3(1330)' in gzip.decompress(img[21059584:24588245])
assert img[24588288:24588292]==b'DTBH' and img[25894912:25894928]==b'SEANDROIDENFORCE'
print('PASS backup identity, 28 MiB raw Android image, identical header/ramdisk (Magisk 13.3)/trailer, 12 DT properties, bounded edits')
assert dec(17256492)==dec(17257504)=='mov w1, #0'
for pc,reg,n in [(17256904,22,36),(17256912,22,36),(17257936,20,44),(17257944,20,44)]:assert dec(pc)==f'ldr w0, [x{reg}, #{n}]'
cpu=[BASE+20109592,BASE+20109264]
assert [rd(cpu[0]+44,4),rd(cpu[1]+36,4)]==[1500000,2100000]
assert [rd(BASE+x,4) for x in (20165704,20165708)]==[1500000,2100000]
cap=BASE+20165704+300
assert not any(raw[20165712:20166004]) and not any(raw[20166016:20166136])
assert [rd(cap+x,4) for x in (0,4,8)]==[772,772,info['default_max']]
def dest(pc):
 ins=dec(pc);assert ins.startswith('bl #')
 return pc+int(ins.split('#')[1])
lab=info['labels']
for e in info['sections']:
 if e['description'] in lab:assert dest(e['offset'])==lab[e['description']]
# Run the actual kernel PLL rounding loop against both descriptors.
for c,(ptr,count,top) in enumerate([(20999920,19,2000000),(20999784,24,2496000)]):
 tbl=rd(BASE+ptr);wr(BASE+ptr+8,count,4)
 assert rd(tbl+count*24)==0
 last=3000000000
 for i in range(count):
  row=tbl+i*24
  hz=rd(row);p,m,s=(rd(row+j,4) for j in [8,12,16])
  assert 0<p<64 and 0<m<1024 and 0<=s<8
  assert hz*(p<<s)==24000000*m and hz==rd(cpu[c]+8*i+4,4)*1000 and hz<last
  assert run(6478408,x0=BASE+ptr-104,x1=hz)[0]==hz
  assert run(6478348,x0=BASE+ptr-104,x1=hz)[0]==row
  regs=SP+23000;wr(regs+48,regs+64);wr(regs+64,(m<<16)|(p<<8)|s,4)
  assert run(6478792,x0=regs,x1=24000000)[0]==hz
  last=hz
  pms=rd(BASE+[9771488,9770880][c]+16*i+12,4)
  assert pms==((m<<16)|(p<<8)|s),(i,pms,p,m,s)
 for old in range([17,20][c]):
  for new in range([17,20][c]):
   oldrow=tbl+24*old;newrow=tbl+24*new
   assert run([6110612,6109584][c],x0=old,x1=new)[0]==int(rd(oldrow+8)!=rd(newrow+8))
print('PASS exact kernel clock lookup and simulated read-back, 689 old/new CPU PMS comparisons')
print('PASS both PLL tables, 43 CPU frequencies, transition parameters and original rounding routine')
# Class and device registration using stubs at verified kernel function addresses.
data=SP+10000;df=data+512;obj=df+72;cls=df+1904;priv=cls+208
wr(obj+584,cls);wr(cls+120,priv)
gpu=SP+17000
def register():
 calls.clear();assert run(dest(6553140),x0=obj,x1=BASE+20179256,x19=data)[0]==0
 assert [a[0] for a in calls]==['sysfs_create_group','sysfs_create_file','sysfs_create_link']
 assert calls[2][1:3]==(priv+24,obj) and string(calls[2][3])=='17000010.devfreq_mif'
 assert calls[1][1]==obj and string(rd(calls[1][2]))=='volt_table'
 mif=calls[1][2]
 calls.clear();assert run(dest(3392236),x0=gpu,x1=BASE+19920256)[0]==0
 assert len(calls)==3 and calls[1][1]==gpu and string(rd(calls[1][2]))=='volt_table'
 assert calls[2][1]==gpu and string(rd(calls[2][2]))=='max_clock'
 return [calls[1][2],mif,calls[2][2]]
def unregister():
 calls.clear();run(dest(6551840),x0=df)
 assert [c[0] for c in calls]==['sysfs_remove_link','sysfs_remove_file','devfreq_remove_device']
 assert calls[0][1]==priv+24 and calls[1][1]==obj and calls[2][1]==df
 calls.clear();run(dest(3392380),x0=gpu,x1=BASE+19919264)
 assert [c[0] for c in calls]==['device_remove_file']*3 and all(c[1]==gpu for c in calls)
for pc,fun in [(6553140,'sysfs_create_group'),(3392236,'device_create_file')]:
 calls.clear();error[fun]=-12
 assert run(dest(pc),x0=obj,x19=data)[0]==MASK-11 and len(calls)==1
 error.clear()
gpuattr,mifattr,gmax=register()
group=rd(BASE+20108832)
assert all(rd(group+8*i)==rd(BASE+20108936+8*i) for i in range(7)) and rd(group+88)==0
attrs={string(rd(rd(group+8*i))):rd(group+8*i) for i in range(7,11)}
at=[attrs['cluster0_volt_table'],attrs['cluster1_volt_table'],gpuattr,mifattr,attrs['cluster0_oc_limit'],attrs['cluster1_oc_limit'],gmax]
assert all(rd(a+8)==0o600 for a in at)
print('PASS class alias, CPU/GPU/MIF registration and original failure returns (mocked kernel helpers)')
# Obtain regulator bounds independently from the rev009 DTBH payload.
dt=img[24588288:25894912]
trees=[struct.unpack_from('<8I',dt,12+32*i) for i in range(7)]
h,=[e for e in trees if e[0]==7420 and e[3]<=9<=e[4]]
flat=dt[h[5]:h[5]+h[6]]
magic,size,p,st=struct.unpack_from('>4I',flat)
assert magic==0xd00dfeed and size<=len(flat)
path=[];props={}
while True:
 tag=struct.unpack_from('>I',flat,p)[0];p+=4
 if tag==1:
  e=flat.index(0,p);path.append(flat[p:e].decode());p=(e+4)&~3
 elif tag==2:path.pop()
 elif tag==3:
  l,no=struct.unpack_from('>II',flat,p);p+=8
  key=flat[st+no:flat.index(0,st+no)].decode()
  props.setdefault('/'.join(path),{})[key]=flat[p:p+l]
  p=(p+l+3)&~3
 elif tag==9:break
 else:assert tag==4
assert int.from_bytes(props['']['model_info-hw_rev'],'big')==9
assert props['']['compatible'].startswith(b'samsung,ZEN LTE EUR,rev0.4')
for j,name in enumerate(['apollo','atlas','g3d','mif']):
 dev,=[x for x in props.values() if x.get('regulator-name')==('vdd_'+name).encode()+b'\0']
 limits=[int.from_bytes(dev['regulator-'+kind+'-microvolt'],'big') for kind in ('min','max')]
 assert limits==[rd(at[j]+72,4),rd(at[j]+76,4)]==[500000,[1200000,1300000,1000000,1000000][j]]
print('PASS ZEN system rev 009, descriptor floors and ceilings match four S2MPS15 rail constraints')
def read(j):
 n=run(rd(at[j]+16)-BASE,x1=at[j],x2=BUF)[0]
 assert n<4096 and len(string(BUF))==n
 return string(BUF)
def write(j,t):
 z=t.encode();copy(BUF,z+b'\0')
 return run(rd(at[j]+24)-BASE,x1=at[j],x2=BUF,x3=len(z))[0]
def ok(j,t):assert write(j,t)==len(t),(j,t)
def reject(j,t):
 before=mem[20165704:20166136]
 assert write(j,t)==MASK-21 and before==mem[20165704:20166136],(j,t)
for c,(n,hw,stock) in enumerate([(17,2000000,1500000),(20,2496000,2100000)]):
 policy=SP+20000
 for i in range(n,[19,24][c]):wr(cpu[c]+8*i+4,0xffffffff,4)
 assert run(dest(6104944),x0=policy,x1=cpu[c],x22=c)[0]==0
 assert rd(policy+28,4)==hw and rd(policy+44,4)==stock and rd(policy+40,4)==[400000,600000][c]
 assert read(c+4)==str(stock)+'\n'
 def gate(i):
  r=run(dest(6106780),x27=cpu[c]+8*i,x22=c)
  return r[27]
 for i in range(n):assert gate(i)==min(stock,rd(cpu[c]+8*i+4,4))
 for z in ['0','-1','2495999','0x1234','999999999999','400000','1 2','']:
  reject(4+c,z)
 for i in range([6,5][c]):
  lim=rd(cpu[c]+8*i+4,4);ok(c+4,f'{lim}\n')
  for l in range(n):assert gate(l)==min(lim,rd(cpu[c]+8*l+4,4))
 assert read(c+4)==str(stock)+'\n'
print('PASS stock initialization using the original CPU table scanner, hard caps on all rows, all allowed ceilings, invalid inputs')
# Load a representative v10 ASV snapshot with Samsung fallback for zero entries.
baseline=[]
for j,(domain,grp,n) in enumerate([('lit',8,17),('big',6,20),('g3d',7,8),('mif',8,13)]):
 table=BASE+[9016296,9014592,9017656,9018408][j];pairs=[]
 for i in range(n):
  atrow=table+68*i
  f=rd(atrow,4)*(1 if j==2 else 1000)
  val=rd(atrow+4*(1+grp),4)
  if not val:val=rd(BASE+[9771792,9771344][j]+4*i,4)
  fq=BASE+[20109596,20109268,18073856,20178952][j]+i*[8,8,48,24][j]
  assert rd(fq,4)==f
  va=BASE+[25279064,25278840,18073860,20178960][j]+i*[4,4,48,24][j]
  wr(va,val,8 if j==3 else 4)
  if j==3 and i==8:continue
  pairs.append((f,val,va,i))
 baseline.append(pairs)
# Use the full compiled GPU lookup with a stand-in device and platform context.
kb=SP+25000;platform=SP+34000
wr(BASE+21999616+3096,kb);wr(kb+7504,platform);wr(platform+96,BASE+18073856);wr(platform+104,8,4)
assert run(3365900,x0=800)[0]==0xffffffff and run(3365900,x0=999)[0]==0xffffffff
def delta(j,va,i):
 if j<2:return run(dest(6107080),x19=j,x0=i,x26=va-4*i)[0]
 if j==2:return run(3365900,x0=rd(va-4,4))[0]
 results=[run(p,stop=end,x20=i,x22=BASE+20176896,x26=i)[0] for p,end in [(6545804,6545824),(6546156,6546172),(6546544,6546560)]]
 assert len(set(results))==1
 return results[0]
# Check all hardware clocks, not only the display list.
g3d=BASE+18073856
gclk=[852,772,700,600,544,420,350,266]
gpll=rd(BASE+20999240)
wr(BASE+20999248,8,4)
assert rd(gpll+8*24)==0 and raw[gpll-BASE+24:gpll-BASE+216]==raw[20165080:20165080+192]
assert rd(BASE+18072800)==rd(BASE+18072816)==852
assert [rd(BASE+x) for x in [18072832,18072848,18072864]]==[266]*3
for i,f in enumerate(gclk):
 row=gpll+24*i
 hz,p,m,s=rd(row),rd(row+8,4),rd(row+12,4),rd(row+16,4)
 assert f*1000000==hz and hz*(p<<s)==24000000*m and 0<m<1024 and 0<p<64
 assert run(6478408,x0=BASE+20999240-104,x1=hz)[0]==hz
 assert run(6478348,x0=BASE+20999240-104,x1=hz)[0]==row
 wr(regs+64,(m<<16)|(p<<8)|s,4)
 assert run(6478792,x0=regs,x1=24000000)[0]==hz
 assert rd(BASE+9480256+4*i,4)==(3 if i<5 else 2)
 assert rd(g3d+48*i,4)==f
assert run(6478408,x0=BASE+20999240-104,x1=800000000)[0]==772000000
assert run(6478348,x0=BASE+20999240-104,x1=800000000)[0]==0
print('PASS GPU 852 MHz PLL lookup, mathematical rate and register readback, eight HPM divisors, no 800 MHz row')
# Drive the original ASV loop against a synthetic asv_info with table v10, group 7.
ext.update({106360:'asv_get',3346876:'debug',3347164:'trace',8854924:'printk',
            3352520:'get_clk',6489132:'cl_stop',3358548:'set_volt',3358984:'set_clk'})
error.update(debug=5,trace=0,asv_get=SP+40000,cal_get_table_ver=10)
av=SP+40000
wr(av+44,10,4);wr(av+52,1018750,4);wr(av+56,av+128)
for i in range(10):
 row=BASE+9017656+i*68
 wr(av+128+i*8,rd(row,4)*1000,4)
 wr(av+132+i*8,rd(row+32,4),4)
for i in range(8):wr(g3d+48*i+4,0,4)
wr(platform+280,852,4);wr(platform+284,852,4);wr(platform+288,266,4)
wr(platform+216,420,4);wr(platform+144,1,1);wr(platform+349,1,1)
run(3372560,stop=3372844,x20=platform)
assert [rd(g3d+48*i+4,4) for i in range(8)]==[p[1] for p in baseline[2]]
assert rd(g3d+4,4)==925000 and int(read(6))==info['default_max']
for ver,v,hw in [(0,0,772),(6,925000,772),(13,925000,772),(14,925000,772),(7,931250,852),(8,931250,852),
 (9,925000,852),(11,925000,852),(12,925000,700),(15,925000,852),(10,0,772),(10,1018750,772),(10,850000,772),(10,925000,852)]:
 error['cal_get_table_ver']=ver
 wr(platform+280,852,4);wr(platform+284,852,4);wr(g3d+4,v,4)
 result=run(dest(3372840),x0=platform)
 assert result[0]==0 and rd(platform+280,4)==rd(platform+284,4)==hw
 assert int(read(6))==min(info['default_max'],hw)
 assert [int(r.split()[0]) for r in read(2).splitlines()]==[f for f in gclk if f<=hw]
 if hw<852:reject(6,'852');reject(2,'852 925000')
print('PASS original ASV lookup loop, calibrated 852 MHz row, omitted invalid bins and CAL v12 restriction. Default max',read(6).strip())
for j,pairs in enumerate(baseline):
 assert len(pairs)==[17,20,8,12][j]
 stock=''.join(f'{f} {v}\n' for f,v,_,_ in pairs)
 assert read(j)==stock
 print('Test fixture',j,len(pairs),'rows, endpoints',stock.splitlines()[0],stock.splitlines()[-1])
 tested=blocked=0
 for step in [*range(-24,17),16,0]:
  expected=''
  for f,v,va,i in pairs:
   val=v+step*6250
   if not 500000<=val<=[1200000,1300000,1000000,1000000][j]:
    reject(j,f'{f} {val}');blocked+=1
    val=v
   calls.clear();ok(j,f'{f} {val}'+('\n' if step%2 else ''))
   if j==3:assert [(x[0],x[1]) for x in calls]==[('mutex_lock',data+40),('mutex_unlock',data+40)]
   assert delta(j,va,i)==val and rd(va,4)==v,(j,i,step,val,delta(j,va,i))
   if j==3:
    for site in [6545836,6546256,6546572]:
     assert run(dest(site),w0=val,w1=0,w2=837500,w20=i)[0]==val
     assert run(dest(site),w0=val,w1=37500,w2=837500,w20=i)[0]==min(val+37500,837500)
   expected+=f'{f} {val}\n';tested+=1
  assert read(j)==expected
 print('Read/write cases including resets',tested,'rail exclusions',blocked)
 for f,v,va,i in pairs:
  for bad in (v+106250,v-156250,v+1,v-1,0,99999999):reject(j,f'{f} {bad}')
 for bad in ['','\n','0 0','348000 600000','800 1018750','-1 625000','000000000 123456','123456 100000000','1 2 3','1\x00 1','invalid','0'*19,'772 837500z','772  837500','772 837500\n\n']:reject(j,bad)
 assert read(j)==stock
print('PASS 57 rows, signed -150 to +100 mV in 6.25 mV steps within DT bounds, all MIF target loads, cold/switching cases')
# Normal and deferred selections, clock change order, cold limit and failure exits.
def apply_gpu(request,previous=772,pending=False,margin=0,errv=0,errc=0):
 wr(platform+268,previous,4);wr(platform+276,margin,4)
 error.update(get_clk=previous,set_volt=errv,set_clk=errc)
 calls.clear()
 if pending:
  run(3369032,stop=3369272,x19=platform,x22=kb,w23=request)
 else:
  run(3366488,stop=3366776,x19=platform,x23=kb,w22=request)
 return [(c[0],c[2]) for c in calls if c[0] in ('cl_stop','set_clk','set_volt','exynos_set_ema')]
assert apply_gpu(852)[0][1]==gclk.index(info['default_max'])
for name in ['800','0','-1','853','1000000','600000','700 0','']:
 reject(6,name)
for ceiling in gclk:
 ok(6,str(ceiling)+'\n')
 assert int(read(6))==ceiling
 for dvfs in (0,1):
  wr(platform+144,dvfs,1)
  for lock in (0,420,700):
   wr(platform+152,lock,4)
   for freq in gclk:
    actual=min(freq,ceiling,lock if lock and dvfs else 852)
    assert run(3364764,x0=platform,w1=freq)[0]==actual
    assert rd(platform+108,4)==gclk.index(actual)
    assert int(read(6))==ceiling
 wr(platform+152,0,4)
 assert run(3364764,x0=platform,w1=800)[0]==0xffffffff
ok(6,'600')
for pending in (False,True):
 for previous in [266,600,772]:
  for guard in (0,420):
   wr(platform+152,guard,4);wr(platform+156,700,4)
   target=guard or 600
   v=run(3365900,w0=target)[0]
   expect=[('cl_stop',gclk.index(target)),('set_volt',v),('exynos_set_ema',v),('set_clk',target)]
   if previous>=target:expect=expect[:1]+expect[1:][::-1]
   got=apply_gpu(852,previous,pending)
   assert got==expect,(got,expect)
   assert int(read(6))==600
   got=apply_gpu(852,previous,pending,errv=-22,errc=-22)
   assert got==expect[:2],got
wr(platform+152,0,4);wr(platform+156,0,4)
print('PASS all cap combinations, 600 MHz readback, concurrent stricter system limits, normal/deferred transition ordering and failure exits')
ok(6,'852')
for gov in [3369824,3370312,3370700]:
 for load in (99,100):
  wr(platform+108,1,4);wr(platform+268,772,4);wr(platform+200,1,4)
  run(gov,x0=platform,w1=load)
  assert rd(platform+108,4)==(0 if load==100 else 1),(gov,load,rd(platform+108,4))
for pending in (False,True):
 for steps in [-24,-1,0,1,12,0]:
  v=925000+6250*steps
  ok(2,f'852 {v}')
  for margin in (0,37500):
   selected=min(1000000,v+margin)
   got=apply_gpu(852,772,pending,margin)
   assert got==[('cl_stop',0),('set_volt',selected),('exynos_set_ema',selected),('set_clk',852)],got
print('PASS interactive/default/booster 772-to-852 promotion at 100%, 852 request, paired EMA voltage and regulator boundary')
# No other target may bypass a manufacturer's switching-only MIF bound.
ok(3,'1552000 937500')
assert run(dest(6546256),w0=900000,w1=0,w2=837500,w20=0)[0]==837500
ok(3,'1552000 837500')
# Use the actual G3D set-clock routine until the hardware readback.
ext.update({3351624:'gpu_power',6470092:'clk_get_rate',6471356:'clk_set_parent',6469080:'clk_set_rate'})
error.update(gpu_power=1,clk_get_rate=24000000)
for off in (16,24,32,40,48):wr(BASE+22081536+3112+off,SP+45500+off)
for i,f in enumerate(gclk):
 calls.clear()
 run(3352696,stop=3353248,x0=platform,w1=f)
 assert [(n,a-SP-45500,b-SP-45500 if n=='clk_set_parent' else b) for n,a,b,c in calls if n in ('clk_set_parent','clk_set_rate')]==[
  ('clk_set_parent',24,32),('clk_set_rate',40,f*1000000),('clk_set_rate',48,24000000//(3 if i<5 else 2)),('clk_set_parent',24,40)],calls
# Simulated PLL registers start with the lock bit set. Hardware lock is untested.
for ptr,count in [(20999240,8),(20999920,19),(20999784,24)]:
 pll=BASE+ptr-104
 saved=mem[pll-BASE:pll-BASE+120]
 wr(pll+40,regs+72);wr(pll+48,regs+64)
 wr(regs+64,0xa0000000,4)
 for i in [*range(count),*range(count-1,-1,-1)]:
  row=rd(BASE+ptr)+i*24
  hz=rd(row)
  assert run(6480060,x0=pll,x1=hz,x2=24000000)[0]==0
  assert rd(regs+64,4)&0x80000000
  assert run(6478792,x0=pll,x1=24000000)[0]==hz
  assert rd(regs+72,4)==rd(row+8,4)*150
 copy(pll,saved)
print('PASS GPU clock calls, HPM rate selection and CPU/GPU PLL register programming with mocked registers and simulated lock')
unregister()
for a,z in [(10496,lab['$d.1']),(41056,lab['$d.3'])]:
 missing=[(i,dec(i)) for i in range(a,z,4) if i not in visited and dec(i)!='udf #0']
 assert not missing,missing
 print('All added instructions exercised from',a,'to',z,'exclusive')
exec(Path('thermal_tests.py').read_text())
print('PASS host tests only. No real kernel boot, driver probe, PLL lock, regulator or Android app execution.')
