"""Validated single-unit Kun calls. Keep the original call at every site."""
import os, re, hashlib
from pathlib import Path
import kfc_abi as K
import b29_strings

BITS={'band':'and','bor':'or','bxor':'xor','bnot':'not','rol':'rol','ror':'ror',
      'shl':'shl','shr':'shr','popcount':'popcount','ctz':'ctz','clz':'clz'}
MODULES={
 'async':(16,'26a4433ef84b09cb67644f1b7255c0aa9bb4f6f738f1cf082a33522512ad34ae'),
 'os':(7,'17ae62a92bcea72a1da013d18bf444299e59cdf154c15abe00ae40e4fc4d98f8'),
 'http':(12,'ebe746d68311aa9baeec9166f8b7c5ceb3b9a8b349ca4f892641eba265a08ac9'),
 'string':(3,'6596f0ad129fc7afde4ed2fd12b025491e988dffd4f9f9c6ab1c11dba83c1fb2'),
 'json':(11,'0a79c429e0032caae01794c42af4f2966e186f70182d0f7ef83f275177f34932'),
 'bits':(21,'dd355f92afb67b6188a7ab6d40e665659326fb4bf6754d43db6abb54c22ba5a8'),
 'regex':(13,'a8e72c742536c2dc610b981561d7400306e5cf3c4bb4998561df2fb0c253cd2e'),
 'buffer':(22,'9cd6ae10c71d609b99c56d4639fe7f9f259ff3f251f64435e63bc35ac1abc23d')}
SPECIAL={'regex_write':(129,3,1),'buffer_get':(130,2,1),'buffer_set':(131,3,1),
         'buffer_copy':(132,4,1),'buffer_fill':(133,2,1)}
VALUES15={
 'string_valid':(140,1,1),'string_len':(141,1,1),'string_copy':(142,5,1),
 'string_slice':(143,3,1),'string_part':(144,3,1),'string_concat':(145,2,1),
 'string_try_float':(146,1,1),'string_float':(147,1,1),'json_float':(148,2,1),
 'regex_number':(149,3,1),'regex_string':(150,5,1),
 'string_int':(151,1,1),'string_try_int':(152,1,1),'json_stringify':(153,1,1)}
TYPES17={'async':'939be22070344dbd617a188d1af0f62803fd7431e3031c9ba9ccaf76b8d9772a',
         'http':'60a88d5841179d2e4b055a7dae05611210da1526fe78ebdadaacee37c19155de'}
SERVICES17={'async_next':(154,1,1),'http_copy':(155,3,1),'http_part':(156,4,1),
            'http_line':(157,1,1),'string_from_int':(158,1,1),'http_token':(159,3,1)}

def identify(e,feed,decl,runtime):
    if not e.gc_hints or e.linked_kun or os.getenv('KUN_B29_BUILTINS')=='off':
        return {}
    bulk=b'KUN2914_BULK_V2' in runtime
    values=b'KUN2915_VALUES_V1' in runtime and os.getenv('KUN_B29_VALUES')!='off'
    services=values and b'KUN2917_SERVICES_V1' in runtime and os.getenv('KUN_B29_SERVICES')!='off'
    hits={};approved={}
    for name,(module,digest) in MODULES.items():
        if name+'_' not in decl or (not bulk and name!='bits'):continue
        try:b=(Path(__file__).resolve().parents[1]/'stdlib/hcl'/(name+'.body')).read_bytes()
        except OSError:continue
        if name in TYPES17:
            try:types=(Path(__file__).resolve().parents[1]/'stdlib/hcl'/(name+'.types')).read_bytes()
            except OSError:continue
            if hashlib.sha256(types).hexdigest()!=TYPES17[name] or types.decode() not in decl:continue
        if hashlib.sha256(b).hexdigest()==digest and b.decode() in decl:approved[name]=module
    # Only function labels emitted by the compiler with standard-library
    # coordinates may select an intrinsic. A user-defined namesake cannot.
    entry=False;pc=0
    for line in feed.splitlines():
        if line.startswith('LABEL '):
            entry=bool(re.fullmatch(r'LABEL f[0-9]+',line))
            if bulk and line=='LABEL hcl_write_text' and b29_strings.printer(e.code,pc):
                hits[pc]='text'
        elif line.startswith('#'):
            if not entry:continue
            m=re.fullmatch(r'#@ (\d+) 1 ((\w+?)_(\w+))',line)
            if m and approved.get(m[3])==int(m[1])//1000000:
                service=(services and m[2] in SERVICES17 and (m[3]!='async' or 'os' in approved))
                if service or m[2] in SPECIAL or (m[3]=='bits' and m[4] in BITS) or (
                        values and m[2] in VALUES15 and (m[3]!='json' or 'string' in approved)):
                    if e.code[pc:pc+4]==[(17,0),(18,1),(17,0),(16,128)]:hits[pc]=m[2]
            entry=False
        elif line.strip():
            entry=False;pc+=1
    return hits if pc+1==len(e.code) else {}

def emit(e,pc,kind):
    if (kind in VALUES15 or (kind in SERVICES17 and kind!='async_next')) and not e.alloc_fast:
        # Exact heap observations, root tracking and unrecognized layouts
        # must see the original intermediate allocations, even for reads.
        return
    slow=f'.L2914_slow{pc}'
    done=f'.Lp{pc+1}'
    put=e.emit
    put('cmp r13,65472',f'ja {slow}','cmp DWORD PTR [r14],65524',f'ja {slow}',
        f'cmp QWORD PTR [rbp],{K.CALL_LIMIT-256}',f'jae {slow}',
        f'cmp QWORD PTR [rbp+{K.ROOTS*8}],{K.ROOT_LIMIT-64}',f'ja {slow}')
    if kind.startswith('bits_'):
        instr=BITS[kind[5:]]
        binary=instr in ('and','or','xor','shl','shr','rol','ror')
        arity=2 if binary else 1
        put(f'cmp r13,{arity}',f'jb {slow}',f'mov rax,[rbx+r13*8-{arity*8}]')
        if binary:
            put('mov rcx,[rbx+r13*8-8]','dec r13')
            put(instr+' rax,'+('rcx' if instr in ('and','or','xor') else 'cl'))
        elif instr=='not':put('not rax')
        elif instr=='popcount':
            # Portable across x86-64 processors without the POPCNT extension.
            put('xor edx,edx','test rax,rax','jz 2f','1:','lea rcx,[rax-1]',
                'inc edx','and rax,rcx','jnz 1b','2:','mov eax,edx')
        else:
            put('mov edx,64',('bsr' if instr=='clz' else 'bsf')+' rcx,rax','jz 1f')
            if instr=='clz':put('xor ecx,63')
            put('mov edx,ecx','1:','mov eax,edx')
        put('mov [rbx+r13*8-8],rax')
        e.stats['native_bits']+=1
    else:
        if kind in VALUES15 or kind in SERVICES17:
            op,argc,outputs=(SERVICES17 if kind in SERVICES17 else VALUES15)[kind]
            # A skipped library routine can itself call other functions.
            put(f'cmp QWORD PTR [rbp],{K.CALL_LIMIT-32*K.FRAME_CELLS}',f'jae {slow}')
        else:
            op,argc,outputs=(128,1,0) if kind=='text' else SPECIAL[kind]
        put(f'cmp r13,{argc}',f'jb {slow}','mov rdi,rbp',f'lea rsi,[rbx+r13*8-{8*argc}]',
            f'mov edx,{op}',f'movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]','add rax,r11',
            'sub rsp,16','mov [rsp],r11','call rax','mov r11,[rsp]','add rsp,16',
            'test eax,eax',f'jz {slow}')
        if op==128:put('cmp eax,3','je .Lvm46')
        if argc!=outputs:put(f'sub r13,{argc-outputs}')
        if op>=154 and op!=158:
            key='scheduler_sites' if op==154 else 'http_sites'
            e.stats[key]=e.stats.get(key,0)+1
        elif op>=140:
            e.stats['rx_values' if op in (149,150) else 'json_minify' if op==153 else 'decimal_values' if op>=146 else 'text_values']+=1
        else:
            e.stats['text_blocks' if op==128 else 'regex_copies' if op==129 else 'packed_buffers']+=1
    put(f'jmp {done}',slow+':')
