"""Apply the Insomniac Kernel Zero changes only to the exact two v0.2 parents.
Run after build.py in the same folder. All raw offsets in sections are kernel-relative.
"""
from pathlib import Path
import struct,hashlib,json
assert __debug__
sha=lambda buf:hashlib.sha256(buf).hexdigest()
info=json.loads(Path('layout.json').read_text())
mhz=info['default_max']
parent=Path(info['filename']).read_bytes()
assert sha(parent)==info['image']=={
772:'a07da068b8e0c6fd3f19eb1047f54765ee32d789c5fb6823e86fe01f13260b1c',
852:'3bb52f0670c5dba0608b2e42255f3f28118e33aa50b39bd5e7b0aeddba61df14'}[mhz]
K=2048
D=24588288
E=25894912
img=bytearray(parent)
info['parent']=sha(parent)
info['parent_sections']=len(info['sections'])
info['dt_edits']=[]
def write(pos,orig,new,label):
 assert len(orig)==len(new) and orig!=new and parent[pos:pos+len(orig)]==img[pos:pos+len(orig)]==orig
 img[pos:pos+len(orig)]=new
 if pos<D:
  assert K<=pos and pos+len(new)<=K+21056828
  for e in info['sections']:
   assert pos+len(new)<=K+e['offset'] or K+e['offset']+e['bytes']<=pos
  info['sections'].append(dict(offset=pos-K,bytes=len(new),description=label,original=sha(orig),new=sha(new)))
 else:
  assert pos+4<=E and len(new)==4
  info['dt_edits'].append(dict(file_offset=pos,path=label,old=orig[-1],new=new[-1]))
old=b'3.10.61SmokkieKERNEL_v2'
name=b'3.10.61-Insomniac Kernel Zero'
write(K+17544958,old.ljust(65,b'\0'),name.ljust(65,b'\0'),'UTS release')
i=parent.index(b'Linux version '+old)
assert i==K+8925304
line=parent[i:parent.index(0,i)]
# Compact only the compiler label, keeping build metadata and the trailing newline.
s=line.replace(old,name).replace(b'(gcc version ',b'(gcc ')
write(i,line,s.ljust(len(line),b'\0'),'Linux boot banner')
# Inlined GPU notifier ranges in exynos_tmu_read. Branches and other sensors untouched.
# unsigned (temp-98) <= 1, (temp-95) <= 2, (temp-20) <= 74
for pc,expected,a,z in [(5984620,'817e0151',95,98),(5984628,'3f100071',4,1),
                         (5984636,'816a0151',90,95),(5984644,'3f100071',4,2),
                         (5984656,'9f160171',69,74)]:
 x=bytes.fromhex(expected)
 word=int.from_bytes(x,'little')
 assert word>>10 & 4095 == a
 write(K+pc,x,struct.pack('<I',word^((a^z)<<10)),'Mali thermal range immediate '+str(pc))
assert struct.unpack_from('<4sII',parent,D)==(b'DTBH',2,7)
trees=[struct.unpack_from('<8I',parent,D+12+32*i) for i in range(7)]
h,=[e for e in trees if e[0]==7420 and e[3]<=9<=e[4]]
assert h[3:6]==(9,255,1120256)
base=D+h[5]
f=parent[base:base+h[6]]
magic,size,p,st=struct.unpack_from('>4I',f)
assert magic==0xd00dfeed and size<=len(f)
path=[]
props={}
while True:
 tag=struct.unpack_from('>I',f,p)[0];p+=4
 if tag==1:
  e=f.index(0,p);path.append(f[p:e].decode());p=(e+4)&~3
 elif tag==2:path.pop()
 elif tag==3:
  l,no=struct.unpack_from('>II',f,p);p+=8
  key=f[st+no:f.index(0,st+no)].decode()
  namekey='/'.join(path+[key])
  assert namekey not in props and p+l<=size
  props[namekey]=(base+p,f[p:p+l])
  p=(p+l+3)&~3
 elif tag==9:break
 else:assert tag==4
assert not path and int.from_bytes(props['/model_info-hw_rev'][1],'big')==9 and props['/compatible'][1].startswith(b'samsung,ZEN LTE EUR,rev0.4')
def tmu(key,a,z):
 label='/tmu@10060000/'+key
 pos,val=props[label]
 assert val==struct.pack('>I',a)
 write(pos,val,struct.pack('>I',z),label)
for j in range(5):
 for group in ('trigger_level_table/trigger_level_','throttle_table/throttle_tab_'):
  tmu(group+str(j)+'/temp',75+5*j,95+j)
# Keep hotplug on the fourth stage with the original 5 C gap.
tmu('hotplug_out_threshold',90,98)
tmu('hotplug_in_threshold',85,93)
assert len(img)==len(parent) and img[:K]==parent[:K] and img[K+21056828:D]==parent[K+21056828:D] and img[E:]==parent[E:]
info.update(filename=f'Insomniac-Kernel-Zero-G928F-GPU{mhz}.img',image=sha(img),kernel=sha(img[K:K+21056828]),dt=sha(img[D:E]))
Path(info['filename']).write_bytes(img)
Path('layout.json').write_text(json.dumps(info,indent=2)+'\n')
print(info['filename'],len(img),sha(img))
