"""Small test interpreter for this image's LLVM-decoded A64 instruction subset.
Not a full device emulator. External functions are checked mocks; the original
cpufreq table scanner and clock rounding routines can run from the image too.
"""
from decode import *
import re,functools
BASE=0xffffffc000205000
MASK=(1<<64)-1
END=0xdeadfee0
SP=BASE+0x2000000
BUF=SP+4096
mem=bytearray(raw)+bytearray(0x2010000-len(raw))
def rd(a,n=8):
 assert BASE<=a<=BASE+len(mem)-n,(hex(a),n)
 return int.from_bytes(mem[a-BASE:a-BASE+n],'little')
def wr(a,v,n=8):
 assert BASE<=a<=BASE+len(mem)-n,(hex(a),n)
 mem[a-BASE:a-BASE+n]=(v%(1<<(8*n))).to_bytes(n,'little')
def string(a):
 return mem[a-BASE:mem.index(0,a-BASE)].decode()
def copy(a,b):
 mem[a-BASE:a-BASE+len(b)]=b
def regno(x):
 return 31 if x=='sp' else int(x[1:])
def bitmask(x):
 return 0xffffffff if x[0]=='w' else MASK
ext={v:s for s,v in info['external'].items() if s not in ('cpufreq_frequency_table_cpuinfo','gpu_dvfs_decide_max_clock','gpu_dvfs_get_level','mif_get_limit_voltage')}
calls=[]
error={}
visited=set()
@functools.lru_cache(None)
def decode(pc):
 ins=dec(pc)
 op,p=ins.split(' ',1) if ' ' in ins else (ins,'')
 return op,p.replace('[','').replace(']','').replace('!','').split(', '),'!' in ins,'],' in ins
def run(pc,stop=None,**inputs):
 r=[0xdc00000000000000+i for i in range(31)]+[SP]
 r[30]=END
 def v(x):
  if x.startswith('#'):return int(x[1:],0)
  if x in ['wzr','xzr']:return 0
  return r[regno(x)]&bitmask(x)
 def mov(x,val):r[regno(x)]=val&bitmask(x)
 for x,y in inputs.items():mov(x,y)
 before=r.copy()
 def cond(t):
  sign=(mask+1)//2
  a,b=((z^sign)-sign for z in [l,rv])
  return {'lo':l<rv,'hi':l>rv,'hs':l>=rv,'ls':l<=rv,'le':a<=b,'ge':a>=b,'gt':a>b,'lt':a<b,'eq':l==rv,'ne':l!=rv}[t]
 for steps in range(7000):
  if pc==stop:return r
  if pc==END:
   assert r[31]==SP and r[19:30]==before[19:30] or (start==10552 and r[19:27]==before[19:27] and r[28:]==before[28:]),(start,r[19:30],before[19:30])
   return r
  if steps==0:start=pc
  if pc in ext:
   name=ext[pc];calls.append((name,*r[:3]))
   assert r[31]%16==0
   if name=='sprintf':
    fmt=string(r[1]);assert fmt in ('%u %u\n','%u\n')
    output=(fmt%tuple(r[2:2+fmt.count('%')])).encode()
    assert BUF<=r[0]<BUF+4096-len(output)
    copy(r[0],output+b'\0');out=len(output)
   else:out=error.get(name,0)
   for j in range(18):r[j]=0xc000000000000000+j
   r[0]=out&MASK
   pc=r[30]
   continue
  visited.add(pc)
  op,a,pre,post=decode(pc)
  d=a[0];nxt=pc+4
  if op=='ret':nxt=r[30]
  elif op in ['tbz','tbnz']:
   if ((v(d)>>v(a[1]))&1)==(op=='tbnz'):nxt=pc+v(a[2])
  elif op=='nop':pass
  elif op=='movk':
   shift=int(a[2].split('#')[1]) if len(a)>2 else 0
   mov(d,(v(d)&~(65535<<shift))|(v(a[1])<<shift))
  elif op=='uxtb':mov(d,v(a[1])&255)
  elif op=='mov':mov(d,v(a[1]))
  elif op in ['add','sub','subs','cmp','cmn']:
   p=a if op in ['cmp','cmn'] else a[1:]
   left,right=v(p[0]),v(p[1])
   if len(p)>2 and '#' in p[2]:
    shift=int(p[2].split('#')[1]);right=right>>shift if p[2].startswith('lsr') else right<<shift
   if op in ['subs','cmp','cmn']:
    mask=bitmask(p[0]);l=left;rv=right if op!='cmn' else (-right)&bitmask(p[0])
   if op in ['add','sub','subs']:mov(d,left+right if op=='add' else left-right)
  elif op in ['madd','msub','smaddl']:
   prod=v(a[1])*v(a[2]);mov(d,v(a[3])+(-prod if op=='msub' else prod))
  elif op in ['mul','smull']:mov(d,v(a[1])*v(a[2]))
  elif op=='sdiv':
   def signed32(n):return (n^0x80000000)-0x80000000
   assert d.startswith('w') and v(a[2])
   mov(d,int(signed32(v(a[1]))/signed32(v(a[2]))))
  elif op=='udiv':mov(d,v(a[1])//v(a[2]))
  elif op=='adrp':mov(d,BASE+(pc&-4096)+v(a[1]))
  elif op=='dsb':pass
  elif op=='orr':
   amount=int(a[3].split('#')[1]) if len(a)>3 else 0
   mov(d,v(a[1])|(v(a[2])<<amount))
  elif op=='and':mov(d,v(a[1])&v(a[2]))
  elif op=='ubfx':mov(d,(v(a[1])>>v(a[2]))&((1<<v(a[3]))-1))
  elif op=='ubfiz':mov(d,(v(a[1])&((1<<v(a[3]))-1))<<v(a[2]))
  elif op=='lsr':mov(d,v(a[1])>>v(a[2]))
  elif op=='lsl':mov(d,v(a[1])<<v(a[2]))
  elif op=='sxtw':mov(d,(v(a[1])^0x80000000)-0x80000000)
  elif op=='cset':mov(d,int(cond(a[1])))
  elif op=='csel':mov(d,v(a[1] if cond(a[3]) else a[2]))
  elif op in ['cbz','cbnz']:
   if (v(d)==0)==(op=='cbz'):nxt=pc+v(a[1])
  elif op in ['b','bl'] or op.startswith('b.'):
   if op=='bl':r[30]=pc+4
   if op in ['b','bl'] or cond(op[2:]):nxt=pc+v(d)
  elif op in ['ldr','ldur','ldrb','ldurb','ldrsw','str','strb','ldp','stp']:
   n=2 if op.endswith('p') else 1
   unit=1 if op.endswith('b') else 4 if d[0]=='w' or op=='ldrsw' else 8
   b=a[n]
   if b.startswith('#'):addr=BASE+pc+v(b)
   else:
    off=v(a[n+1]) if len(a)>n+1 else 0
    if len(a)>n+2 and '#' in a[n+2]:off<<=int(a[n+2].split('#')[1])
    addr=v(b)+(0 if post else off)
    if pre or post:mov(b,v(b)+off)
   assert addr%unit==0,(pc,addr,unit)
   for j in range(n):
    if op=='ldrsw':mov(a[j],(rd(addr,4)^0x80000000)-0x80000000)
    elif op.startswith('ld'):mov(a[j],rd(addr+j*unit,unit))
    else:wr(addr+j*unit,v(a[j]),unit)
  else:raise Exception((pc,op,a))
  pc=nxt
 raise Exception('loop',start)
