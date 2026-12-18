from pathlib import Path
import ctypes as c,json,struct
lib=c.CDLL('libLLVM-17.so')
for f in ['TargetInfo','Target','TargetMC','Disassembler']:getattr(lib,'LLVMInitializeAArch64'+f)()
lib.LLVMCreateDisasm.restype=c.c_void_p
ctx=c.c_void_p(lib.LLVMCreateDisasm(b'aarch64-linux-gnu',None,0,None,None))
buf=c.create_string_buffer(512)
info=json.loads(Path('layout.json').read_text())
img=Path(info['filename']).read_bytes()
raw=img[2048:2048+21056828]
def dec(pc):
 n=lib.LLVMDisasmInstruction(ctx,raw[pc:pc+4],4,pc,buf,512)
 assert n==4,pc
 return buf.value.decode().strip().replace('\t',' ')
if __name__=='__main__':
 for first,last in [(10496,info['labels']['$d.1']),(41056,info['labels']['$d.3'])]:
  for i in range(first,last,4):print(i,dec(i))
 for i in info['sections']:
  if i['bytes'] in (4,12) and (i['offset']<8900000 or 17062272<i['offset']<17362968):
   for pos in range(i['offset'],i['offset']+i['bytes'],4):print(pos,dec(pos))
