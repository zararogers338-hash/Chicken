"""Guarded native numerical regions for CHN3. GCC is an optional AOT
instruction selector and register allocator, never a runtime dependency."""
from pathlib import Path
from collections import Counter
import os, sys, re, subprocess as sp, tempfile, shutil, json
import kfc_abi as K
from b29_nest_decode import heads,decode
from b29_nest_ir import Analysis,Reject
from b29_nest_codegen import Kernel,PRELUDE

LINK="""SECTIONS {
 . = 0;
 .text : { *(.text .text.*) *(.rodata .rodata.*) }
 /DISCARD/ : { *(.eh_frame*) *(.note*) *(.comment*) }
}"""
ISA={'s':'no-avx','y':'avx2,prefer-vector-width=256',
     'z':'avx2,avx512f,avx512dq,avx512vl,avx512bw,prefer-vector-width=512'}

def run(d,*cmd):
    try:
        p=sp.run(cmd,cwd=d,timeout=30,capture_output=True,env=dict(os.environ,LC_ALL='C'))
    except (OSError,sp.TimeoutExpired) as e:
        raise Reject('numeric tool unavailable') from e
    if p.returncode:raise Reject(p.stderr[:600].decode(errors='replace'))
    return p.stdout.decode('ascii','replace')

def compile_regions(source):
    with tempfile.TemporaryDirectory(prefix='b29-numeric-') as td:
        d=Path(td)
        (d/'region.c').write_text(source,encoding='ascii')
        (d/'layout.ld').write_text(LINK)
        run(d,'gcc','-O3','-std=gnu11','-march=x86-64','-ffreestanding','-fPIC',
            '-fno-asynchronous-unwind-tables','-fno-stack-protector','-fno-unwind-tables',
            '-fno-tree-loop-distribute-patterns','-fno-jump-tables','-fno-strict-aliasing',
            '-fno-fast-math','-ffp-contract=off','-fno-math-errno','-fno-trapping-math',
            '-fno-omit-frame-pointer','-fvect-cost-model=unlimited','-c','region.c','-o','region.o')
        # The only allowed references are position-relative instructions
        # or constants in this object. No calling out to libc or libgcc.
        if run(d,'nm','-u','region.o').strip():raise Reject('external relocation')
        for kind in re.findall(r'\bR_X86_64_\w+',run(d,'readelf','-Wr','region.o')):
            if kind not in ('R_X86_64_PC32','R_X86_64_PC64'):raise Reject('non-local reference '+kind)
        run(d,'ld','-T','layout.ld','--build-id=none','region.o','-o','image')
        run(d,'objcopy','-j','.text','-O','binary','image','kernel')
        blob=(d/'kernel').read_bytes()
        if not blob or len(blob)>4*1024*1024:raise Reject('region size')
        syms={name:int(pos,16) for pos,name in re.findall(
            r'^([a-f0-9A-F]+) [Tt] (k\d+[syz])$',run(d,'nm','image'),re.M)}
        dis=run(d,'objdump','-d','-M','intel','--no-show-raw-insn','region.o')
        stats=Counter()
        for l in dis.splitlines():
            if re.search(r'\bv(?:add|mul|div|sub|min|max|sqrt|cmp\w*)pd\b',l):
                if 'zmm' in l:stats['zmm_fp']+=1
                elif 'ymm' in l:stats['ymm_fp']+=1
                elif 'xmm' in l:stats['xmm_fp']+=1
            if re.search(r'\bv?fm(?:add|sub)',l):raise Reject('unexpected FMA')
        return syms,blob,stats

def prepare(e,plans=None):
    trace=os.getenv('KUN_B29_EXPLAIN')=='1'
    def explain(**row):
        if trace:print('B-29 NEST '+json.dumps(row,sort_keys=True),file=sys.stderr)
    if (not e.b29 or not e.kun_unit or not getattr(e,'numeric_ready',False) or
            not e.gc_hints or e.linked_kun or e.flow.tape or
            os.getenv('KUN_B29_NUMERIC')=='off'):return {},[]
    cap=os.getenv('KUN_B29_ISA','auto')
    if cap not in ('scalar','avx2','avx512','auto'):return {},[]
    variants='s' if cap=='scalar' else 'sy' if cap=='avx2' else 'syz'
    if not all(shutil.which(x) for x in ('gcc','ld','nm','objdump','readelf','objcopy')):
        explain(fallback='missing optional GCC or binutils')
        return {},[]
    # Do not shadow a checked reciprocal stream with generic dynamic
    # indexing and hardware division. Both candidates are kept in the
    # legacy flow graph; skip the wider replacement before lowering it.
    protected=set()
    if os.getenv('KUN_B29_RECIPROCAL')!='off':
        for start,plan in (plans or {}).items():
            if plan.kind!='stream':continue
            data=plan.payload
            eligible={d for d in data.divisors[:2] if d[0]=='var'}
            if any(expr[0] in ('div','rem') and expr[1][0]=='var' and expr[2] in eligible
                   for _,_,expr in data.sequence):
                protected.add(start)
    positions=e.graph.sources() if getattr(e,'graph',None) else ()
    e.nest_leaves={}
    e.nest_calls={}
    e.nest_effects={}
    e.nest_restart=set()
    e.direct_leaves={}
    if os.getenv('KUN_B29_ACCESSORS')!='off' and positions:
        from b29_nest_leaf import discover
        discover(e,positions)
    entries={}
    profiles={}
    dense_sites={}
    resumes={}
    plan_stats=Counter()
    bodies=[PRELUDE]
    end=0
    for head in heads(e):
        if head<end:continue
        if not (head<len(positions) and 0<positions[head].row<1000000):continue
        if len(entries)>=32:break
        try:
            part=decode(e,head)
            if not part:continue
            tree,stop=part
            a=Analysis(tree)
            if any(head<=start<stop for start in protected):
                e.stats['kept_reciprocal']+=1
                raise Reject('keep invariant reciprocal stream')
            k=Kernel(a)
            body=k.source(head)
            if len(body)>220000:raise Reject('lowering budget')
        except (ValueError,TypeError,IndexError,KeyError,RecursionError) as exc:
            explain(pc=head,fallback=str(exc))
            continue
        for tag in variants:
            opt=',optimize("no-tree-vectorize")' if tag=='s' else ''
            if k.stats['fast_dispatches']:opt+=',optimize("jump-tables")'
            check='if(fuel && !--fuel){status=1024; goto commit;}' if tag=='s' else ''
            code=body.replace('/*TIER_POLL*/',check)
            bodies.append(f'__attribute__((noinline,target("{ISA[tag]}"){opt})) int k{head}{tag}(U *m,U *undo,U capacity,U *need,U fuel){{\n{code}\n}}')
        if k.stats['adaptive_logs']:
            token=2*len(e.code)+head
            dense=k.dense_source(head)
            bodies.append(f'__attribute__((noinline)) int k{token}s(U*m,U*undo,U capacity,U*need,U fuel){{\n{dense}\n}}')
            dense_sites[head]=token
        # Hints affect dispatch only. The selected body always repeats
        # its own complete layout, alias and arithmetic preflight.
        warm=bool(k.stats['tiled'] or k.stats['ordered_reductions'] or
                  (a.stats['loops']>=3 and not a.stats['dynamic_loops']))
        sample='/*TIER_POLL*/' in body
        roots=(sorted(a.types.arrays)+[0,0])[:2]
        iv,slot,imm=0,-1,0
        axis=a.loops[id(tree)]
        if axis and axis[0]<64:
            iv=axis[0]
            bound=axis[2]
            if bound[0]=='var' and bound[1]<64:slot=bound[1]
            if bound[0]=='lit' and bound[1]<=0x7fffffff:slot,imm=0,bound[1]
        k.stats['integer_regions']+=int(not a.types.fp)
        k.stats['layout_sites']+=int(bool(a.types.arrays))
        properties=(int(warm)+2*int(sample)+4*int(not a.types.fp)
                    +8*int(bool(k.stats['adaptive_logs'])))
        profiles[head]=(len(entries),head,properties,*roots,iv,slot,imm)
        k.stats['tiered_regions']+=1
        if e.nest_effects.get(head):
            e.nest_restart.add(head)
            k.stats['effect_exits']+=len(e.nest_effects[head])
        entries[head]=stop;end=stop
        resumes[head]=a.resumes
        for metric in ('scalar_regions','dynamic_loops','strided_loops','short_circuits','bit_ops'):
            k.stats[metric]+=a.stats[metric]
        k.stats['inlined_accessors']+=e.nest_calls.get(head,(0,0))[0]
        plan_stats['num_regions']+=1
        plan_stats['nest_loops']+=a.stats['loops']
        plan_stats['nest_depth']=max(plan_stats['nest_depth'],a.stats['depth'])
        plan_stats['nest_phi']+=len(a.phi)
        plan_stats['nest_defs']+=len(a.defs)
        plan_stats['range_hoists']+=a.stats['hoisted']
        plan_stats['checked_indices']+=len(a.vary)
        plan_stats['fp_locals']+=sum(a.types.cls[s]=='f' for s in a.types.local)
        plan_stats.update(k.stats)
        explain(pc=head,line=positions[head].row,exit=stop,loops=a.stats['loops'],
                depth=a.stats['depth'],ssa_definitions=len(a.defs),phi=a.phi,
                arrays=sorted(a.types.arrays),writes=sorted(a.types.out),resumes=a.resumes,
                accesses=a.stats['access'],hoisted=a.stats['hoisted'],**k.stats)
    # Individual calls outside recovered regions share one scalar leaf
    # body per target. They do not need an ISA dispatcher or an FP mode.
    sites={}
    for pc,(op,target) in enumerate(e.code):
        if op!=30 or target not in e.nest_leaves:continue
        if pc>=len(positions) or not 0<positions[pc].row<1000000:continue
        if any(h<=pc<end for h,end in entries.items()):continue
        sites.setdefault(target,[]).append(pc)
    direct={}
    for target,calls in sorted(sites.items())[:32]:
        fn=e.nest_leaves[target]
        if fn.nested_loop:continue
        try:
            k=Kernel(Analysis(fn.tree,fn))
            body=k.source(target)
            if len(body)>120000:continue
        except (ValueError,TypeError,IndexError,KeyError,RecursionError):
            continue
        token=len(e.code)+target
        bodies.append(f'__attribute__((noinline,optimize("no-tree-vectorize"))) int k{token}s(U*m,U*argv){{\n{body}\n}}')
        direct[token]=(calls,fn.arity)
        plan_stats['guarded_calls']+=len(calls)
        explain(accessor=target,arity=fn.arity,sites=len(calls),modifies=fn.modifies)
    if not (entries or direct):return {},[]
    source='\n'.join(bodies)
    try:
        syms,blob,extra=compile_regions(source)
        if not all(0<=syms.get(f'k{pc}{t}',-1)<len(blob) for pc in entries for t in variants):
            raise Reject('missing region entry')
        if not all(0<=syms.get(f'k{token}s',-1)<len(blob) for token in (*direct,*dense_sites.values())):
            raise Reject('missing accessor')
    except Reject as exc:
        explain(fallback=str(exc))
        return {},[]
    plan_stats['direct_accessors']=sum(len(s[0]) for s in direct.values())
    e.stats.update(plan_stats);e.stats.update(extra)
    e.stats['num_bytes']=len(blob)
    e.stats['num_versions']=len(variants)
    e.nest_resumes=resumes
    static=['.balign 4']
    for pc,stop in entries.items():
        e.starts.update((pc,stop))
        e.starts.update(resumes[pc])
        label=f'.Lnumtab{pc}'
        static.append(label+':')
        for t in 'syz':
            if t in variants:static.append(f'.long .Lnumbase+{syms[f"k{pc}{t}"]}-{label}')
            else:static.append('.long 0')
        trace_pc=pc+1 if os.getenv('KUN_B29_NUM_TRACE')=='1' else 0
        static.append('.long '+str((1<<30)|(1<<29)|trace_pc))
        static.append('.long '+','.join(map(str,profiles[pc])))
        if pc in dense_sites:
            offset=syms[f'k{dense_sites[pc]}s']
            static.append(f'.long .Lnumbase+{offset}-{label}')
    for token,(calls,n) in direct.items():
        for pc in calls:
            e.direct_leaves[pc]=(n,syms[f'k{token}s'])
            entries[pc]=pc+1
            e.starts.update((pc,pc+1))
    static+=['.balign 64','.Lnumbase:']
    static+=['.byte '+','.join(map(str,blob[i:i+48])) for i in range(0,len(blob),48)]
    return entries,static

def emit(e,pc,stop):
    slow=f'.Lnumslow{pc}'
    if pc in e.direct_leaves:
        n,offset=e.direct_leaves[pc]
        e.emit(f'cmp r13,{n}',f'jb {slow}','cmp r13,65280',f'ja {slow}',
               'cmp DWORD PTR [r14],65528',f'ja {slow}',
               'mov rdi,rbp',f'lea rsi,[rbx+r13*8-{8*n}]',
               'sub rsp,16','mov [rsp],r11',f'call .Lnumbase+{offset}',
               'mov r11,[rsp]','add rsp,16','test eax,eax',f'jz {slow}',
               f'sub r13,{n-1}',f'jmp .Lp{stop}',slow+':')
        return
    # The second DWORD of native_state is padding, outside the guest.
    # A side exit can request re-entry only for its own active frame.
    if pc in e.nest_restart:
        e.emit(f'jmp .Lnumfirst{pc}',f'.Lnumretry{pc}:','mov rax,[rbp]',
               'cmp DWORD PTR [r14+4],eax',f'jne {slow}',f'.Lnumfirst{pc}:',
               'mov DWORD PTR [r14+4],0')
    limit=65280 if pc in e.nest_calls else 65472
    e.emit(f'cmp r13,{limit}',f'ja {slow}','cmp DWORD PTR [r14],65528',f'ja {slow}',
           'mov rdi,rbp',f'lea rsi,[rip+.Lnumtab{pc}]',
           f'movsxd rax,DWORD PTR [r11+{K.NUMERIC_OFFSET}]','add rax,r11',
           'sub rsp,16','mov [rsp],r11','call rax','mov r11,[rsp]','add rsp,16')
    for status,target in enumerate(e.nest_resumes.get(pc,()),2):
        if target in e.nest_effects.get(pc,()):
            e.emit(f'cmp eax,{status}','jne 7f','mov ecx,[rbp]',
                   'mov DWORD PTR [r14+4],ecx',f'jmp .Lp{target}','7:')
        else:e.emit(f'cmp eax,{status}',f'je .Lp{target}')
    e.emit('test eax,eax',f'jnz .Lp{stop}',slow+':')
