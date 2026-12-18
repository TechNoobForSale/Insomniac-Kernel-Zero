import ctypes as c,struct,subprocess,re,pathlib
L=c.CDLL('libLLVM-17.so')
P=c.c_void_p
def func(name,ret,*args):
 f=getattr(L,'LLVM'+name);f.restype=ret;f.argtypes=args;return f
for suffix in ['TargetInfo','Target','TargetMC','AsmParser','AsmPrinter','Disassembler']:func('InitializeAArch64'+suffix,None)()
triple=b'aarch64-unknown-linux-gnu'
err=P();target=P()
assert not func('GetTargetFromTriple',c.c_int,c.c_char_p,P,P)(triple,c.byref(target),c.byref(err))
tm=func('CreateTargetMachine',P,P,c.c_char_p,c.c_char_p,c.c_char_p,c.c_int,c.c_int,c.c_int)(target,triple,b'generic',b'',2,1,0)
def assemble(code):
 m=func('ModuleCreateWithName',P,c.c_char_p)(b'zen')
 func('SetTarget',None,P,c.c_char_p)(m,triple)
 b=code.encode()
 func('SetModuleInlineAsm2',None,P,c.c_char_p,c.c_size_t)(m,b,len(b))
 assert not func('TargetMachineEmitToFile',c.c_int,P,P,c.c_char_p,c.c_int,P)(tm,m,b'zen.o',1,c.byref(err)),c.string_at(err)
 obj=pathlib.Path('zen.o').read_bytes()
 off=struct.unpack_from('<Q',obj,40)[0]
 sec=[struct.unpack_from('<IIQQQQIIQQ',obj,off+64*i) for i in range(struct.unpack_from('<H',obj,60)[0])]
 def section(i):return obj[sec[i][4]:sec[i][4]+sec[i][5]]
 def name(i,s):return section(i)[s:].split(b'\0')[0].decode()
 si=struct.unpack_from('<H',obj,62)[0]
 ids={name(si,r[0]):i for i,r in enumerate(sec)}
 st=ids['.symtab']
 syms=[(name(sec[st][6],s),v) for s,info,vis,idx,v,size in struct.iter_unpack('<IBBHQQ',section(st))]
 rel=[(o,t&0xffffffff,syms[t>>32][0],a) for o,t,a in struct.iter_unpack('<QQq',section(ids['.rela.text']))]
 return bytearray(section(ids['.text'])),dict(syms),rel
if __name__=='__main__':print(assemble('.text\nabc:\n ldr x8, =0xffffffc000123abc\n bl mutex_lock\n ret\n.ltorg\n'))
