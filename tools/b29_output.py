"""Bundle adjacent, independent integer and byte output. Only compiler
literals may cross the allocation boundary; all output stays synchronous."""
import os
import kfc_abi as K
from kun_map25 import operand
import b29_strings as strings

MATH={21:'add',22:'sub',23:'imul',61:'xor',62:'add',63:'sub',64:'imul'}

def literal(e,p):
    c=e.code
    n=c[p][1]
    if not (1<=n<=24 and p+19+n*4<=len(c) and
        c[p+1:p+4]==[(16,1),(16,0),(16,0)] and
        c[p+4][0]==30 and e.gc_hints.get(c[p+4][1])=='gc_alloc' and
        c[p+5:p+9]==[(34,0),(16,0),(26,0),(29,p+16)] and
        tuple(x for x,_ in c[p+9:p+16])==(30,16,16,30,30,30,28)):return
    q=p+16
    chars=[]
    for i in range(n):
        if not (c[q:q+2]==[(34,0),(16,i)] and c[q+2][0]==16 and c[q+2][1]<=255 and
                c[q+3][0]==30 and strings.setter(c,c[q+3][1])):return
        chars.append((33,('literal',c[q+2][1])));q+=4
    if not (c[q][0]==34 and c[q+1][0]==30 and e.gc_hints.get(c[q+1][1])=='gc_hold_heap'
            and c[q+2][0]==30 and strings.printer(c,c[q+2][1])):return
    return q+3,chars

def scan(e,pc):
    c=e.code
    out=[(c[pc][0],('top',0))]
    p=pc+1;cells=0;objects=0
    while p<len(c)-2 and len(out)<32:
        if c[p][0]==30 and e.gc_hints.get(c[p][1])=='gc_reset':
            p+=1;continue
        if c[p][0]==16:
            lit=literal(e,p)
            if lit:
                q,chars=lit
                if len(out)+len(chars)>32:break
                out.extend(chars)
                cells+=len(chars)+K.HEADER_CELLS
                objects+=1;p=q
                continue
        q,x=operand(c,p)
        if x is None:break
        j,y=operand(c,q)
        if y and j<len(c) and c[j][0] in MATH:
            x=(c[j][0],x,y);q=j+1
        if q>=len(c) or c[q][0] not in (33,36,68):break
        out.append((c[q][0],x));p=q+1
    if len(out)>=2:return (p,out,cells,objects)

def prepare(e):
    if e.flow.tape or not e.alloc_fast or os.getenv('KUN_B29_PRINT')=='off':return {}
    positions=e.graph.sources()
    sites={};end=0
    for pc,(op,_) in enumerate(e.code):
        if pc<end or op not in (36,68) or pc>=len(positions) or not 0<positions[pc].row<1000000:continue
        try:plan=scan(e,pc)
        except IndexError:continue
        if plan:
            sites[pc]=plan
            end=plan[0]
            e.starts.update((pc,end))
    return sites

def emit(e,pc,site):
    end,vals,cells,objects=site
    put=e.emit
    slow=f'.Lprslow{pc}'
    fail=f'.Lprreject{pc}'
    n=(4+2*len(vals))*8
    put('cmp r13,1',f'jne {slow}',f'cmp DWORD PTR [r14],65500',f'ja {slow}',
        f'cmp QWORD PTR [rbp],{K.FIRST_FRAME}',f'jb {slow}',f'cmp QWORD PTR [rbp],{K.CALL_LIMIT}',f'jae {slow}',
        f'sub rsp,{n}',f'mov [rsp+{n-8}],r11',
        f'mov QWORD PTR [rsp],{len(vals)}',f'mov QWORD PTR [rsp+8],{cells}',
        f'mov QWORD PTR [rsp+16],{objects}','mov rdx,[rbp]')
    def read(arg,reg):
        k,x=arg
        if k=='local':put(f'mov {reg},[rbp+rdx*8+{x*8}]')
        elif k=='top':put(f'mov {reg},[rbx]')
        else:put(f'mov {reg},{x}')
    for i,(op,expr) in enumerate(vals):
        if len(expr)==2:read(expr,'rax')
        else:
            k,left,right=expr
            read(left,'rax');read(right,'rcx')
            put(MATH[k]+' rax,rcx')
            if k>=62:put(f'jo {fail}')
        put(f'mov QWORD PTR [rsp+{24+16*i}],{op}',f'mov [rsp+{32+16*i}],rax')
    put('mov rdi,rbp','mov rsi,rsp','mov edx,170',
        f'movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]','add rax,r11','call rax',
        f'mov r11,[rsp+{n-8}]','test eax,eax',f'jz {fail}',f'add rsp,{n}',
        'cmp eax,3','je .Lvm46','dec r13',f'jmp .Lp{end}',
        fail+':',f'add rsp,{n}',slow+':')
    e.stats['print_groups']+=1
    e.stats['print_fragments']+=len(vals)
