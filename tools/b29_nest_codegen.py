"""Lower typed loop SSA to restricted, freestanding arithmetic kernels.

No source identifier, literal spelling, compiler flag or user string is
interpolated. All identifiers are generated from validated slot numbers.
"""
from collections import Counter
import os
import kfc_abi as K
from b29_nest_ir import Reject,walk,exprs
import b29_schedule as schedule
from b29_nest_decode import LAND,LOR,CHECK_BYTE,CHECK_NONNEG

PRELUDE=r"""
typedef __UINT64_TYPE__ U;
typedef signed long long I;
typedef __int128 W;
typedef double F;
#define IMAX 9223372036854775807LL
#define IMIN (-IMAX-1LL)
#define INL static inline __attribute__((always_inline))
INL W minw(W a,W b){return a<b?a:b;}
INL W maxw(W a,W b){return a>b?a:b;}
INL F fp(U x){union {U u;F f;} a={.u=x};return a.f;}
INL U bits(F x){union {U u;F f;} a={.f=x};return a.u;}
INL int finite_bits(F x){return (bits(x)&0x7ff0000000000000ULL)!=0x7ff0000000000000ULL;}
INL F finite_op(F x,U *bad){
    *bad |= (U)((bits(x)&0x7ff0000000000000ULL)==0x7ff0000000000000ULL);
    return x;
}
INL F denominator(F x,U *bad){
    U magnitude=bits(x)<<1;
    if(magnitude-1>=0xffdfffffffffffffULL){ *bad=1; return 1.0; }
    return x;
}
/* The unsigned magnitude also works at INT64_MIN. The divisor here is
 * strictly larger than one, so the final negation is representable. */
INL I signed_shr(I x,unsigned k) {
    return x<0 ? -(I)((0-(U)x)>>k) : (I)((U)x>>k);
}
INL I signed_mod(I x,U mask) {
    return x<0 ? -(I)((0-(U)x)&mask) : (I)((U)x&mask);
}
INL void save_words(void *dst,const void *src,U count){
    __asm__ volatile("rep movsq":"+D"(dst),"+S"(src),"+c"(count)::"memory");
}
/* For unproved write ranges the undo slots are reserved up front, but
 * each 32-word block is copied once, just before its first modification.
 * No heap address survives the transaction. */
INL void clear_tags(U *tags,U *backup,const U *a,U n) {
    if(n<=1024){ save_words(backup,a,n); return; }
    U words=(n+2047)>>11;
    __asm__ volatile("rep stosq":"+D"(tags),"+c"(words):"a"((U)0):"memory");
}
INL void snapshot(U *tags,U *backup,const U *a,U n,U ix) {
    if(n<=1024)return;
    U *tag=tags+(ix>>11), mask=(U)1<<((ix>>5)&63);
    if (!(*tag&mask)) {
        U lo=ix&~(U)31;
        save_words(backup+lo,a+lo,n-lo<32?n-lo:32);
        *tag|=mask;
    }
}
/* Complete a partial checkpoint without overwriting the first saved
 * contents of a dirty block. The same restore procedure remains valid. */
INL void fill_log(U *tags,U *backup,const U *a,U n) {
    if(n<=1024)return;
    for(U ix=0;ix<n;ix+=32) snapshot(tags,backup,a,n,ix);
}
INL void restore(U *a,const U *backup,U *tags,U n) {
    if(n<=1024){ save_words(a,backup,n); return; }
    for (U i=0;i<n;i+=32) {
        if (tags[i>>11]&((U)1<<((i>>5)&63)))
            save_words(a+i,backup+i,n-i<32?n-i:32);
    }
}
#define CHECK(X) finite_op((X),&bad)
"""
CAST={ 'i':'I','f':'F' }
SYMBOL={21:'+',22:'-',23:'*',24:'/',25:'%',26:'==',27:'<',61:'^',
        62:'+',63:'-',64:'*',65:'/',66:'%',67:'<',69:'+',70:'-',71:'*',72:'/',73:'<',74:'=='}

class Kernel:
    def __init__(self,analysis):
        self.a=analysis
        self.stats=Counter()
        self.ty=analysis.types
        self.full_range=not analysis.vary
        self.leaf=analysis.leaf
        self.track=not self.leaf and bool(analysis.resumes or analysis.loops[id(analysis.tree)] is None)
        self.can_schedule=not self.track and self.full_range and os.getenv('KUN_B29_TILING')!='off'
        unknown={s[1] for s in walk(analysis.tree)
                 if s[0]=='store' and id(s) not in analysis.indices}
        # The size and non-overlap guards cap the combined tag buffers by
        # the heap's total payload plus at most two words per output.
        self.sparse=unknown
        self.pinned={}
        self.ordered=False
        self.in_burst=False
        self.solid=False
        self.count_stores=bool(
            self.sparse and not self.ty.fp and not self.leaf and not analysis.resumes
            and analysis.loops[id(analysis.tree)] is None and len(self.sparse)<=2
            and analysis.stats['loops']==1
            and os.getenv('KUN_B29_LOGS')!='off')
        self.body=self.stmts(analysis.tree[2]) if self.leaf else self.statement(analysis.tree)
        if self.count_stores:
            self.adapt_log()

    def adapt_log(self):
        # A separate scalar kernel keeps sparse guards and write counters
        # entirely off the dense instruction path. The transaction can
        # change kernels only at a committed outer header.
        self.count_stores=False
        sparse,stats=self.sparse,self.stats
        self.sparse=set()
        self.stats=Counter()
        self.dense_body=self.statement(self.a.tree)
        self.sparse,self.stats=sparse,stats
        self.total='+'.join(f'(U)n{i}' for i in sorted(sparse))
        small=' && '.join(f'n{i}<=1024' for i in sorted(sparse))
        if self.body[0]!='for(;;){':raise Reject('unsupported sampling loop')
        intro=['U pressure=0;',f'const U total={self.total};',
               f'const U limit=total<=131072 && !({small}) ? (total+7)/8 : ~(U)0;']
        self.body=[*intro,self.body[0],
                   'if(pressure>=limit){ status=1025; goto commit; }',*self.body[1:]]
        self.stats['adaptive_logs']+=1

    def dense_source(self,pc):
        body,sparse,stats=self.body,self.sparse,self.stats
        self.sparse=set()
        self.stats=Counter()
        self.body=[x for x in self.dense_body if x!='/*TIER_POLL*/']
        self.solid=True
        try:return self.source(pc)
        finally:self.body,self.sparse,self.stats,self.solid=body,sparse,stats,False

    def index(self,x):
        s=x[1]
        idx=self.expr(x[2])
        if id(x) in self.a.indices:
            return idx
        return f'({{ I ix=({idx}); if ((U)ix>=(U)n{s}) goto replay; ix; }})'
    def expr(self,x,want='i',observe=True):
        op,k=x[:2]
        if op=='lit':
            bits=f'{k}ULL'
            return f'fp({bits})' if want=='f' else f'((I){bits})'
        if op=='var':return f'v{k}'
        if op=='len':return f'n{k}'
        if op=='at':
            if k in self.pinned:return self.pinned[k]
            return f'a{k}[{self.index(x)}]'
        if op!='op':raise Reject('unknown operator')
        if k in (LAND,LOR):
            sign=' && ' if k==LAND else ' || '
            return '((I)('+sign.join('('+self.expr(y)+')' for y in x[2:])+'))'
        if k in (CHECK_NONNEG,CHECK_BYTE):
            guard='chk<0' if k==CHECK_NONNEG else '(U)chk>255'
            return f'({{ I chk=({self.expr(x[2])}); if({guard}) goto replay; chk; }})'
        if k in (76,78):
            if self.ordered and self.small_lanes:
                return f'((F)({self.small_int(x[2])}))'
            t='I' if k==76 else 'U'
            return f'((F)({t})({self.expr(x[2])}))'
        if k in (77,79):
            # These are the half-open ranges checked by seed/numeric.inc.
            # Never cast a NaN, infinity, negative uint or out-of-range value.
            ok='val>=-0x1p63 && val<0x1p63' if k==77 else 'val>=0.0 && val<0x1p64'
            t='I' if k==77 else 'U'
            return f'({{ F val=({self.expr(x[2],"f")}); if(!({ok})) goto replay; (I)({t})val; }})'
        if k not in SYMBOL:raise Reject('unsupported operation')
        sign=SYMBOL[k]
        if 69<=k<=74:
            # A nonfinite value cannot become finite through +, - or *.
            # Check the root of each such chain, and both operands when
            # division or a comparison can hide a nonfinite operand.
            a,b=[self.expr(y,'f',False) for y in x[2:]]
            # A non-finite input to a division or comparison may produce
            # a finite result; validate it before losing that evidence.
            if k>=73 and not self.ordered:a,b=f'CHECK({a})',f'CHECK({b})'
            if k==72 and not self.ordered:b=f'denominator({b},&bad)'
            value=f'(({a}) {sign} ({b}))' 
            if k in (73,74):return f'((I){value})'
            self.stats['fp_ops']+=1
            return 'CHECK('+value+')' if observe and not self.in_burst else value
        a,b=[self.expr(y) for y in x[2:]]
        if k in (24,25,65,66):
            if x[3][0]=='lit':
                d=x[3][1]
                if d>1 and not (d&(d-1)) and (k<65 or d<(1<<63)):
                    self.stats['bit_ops']+=1
                    shift=d.bit_length()-1
                    if self.ordered and k==65:
                        return f'((I)((U)({a})>>{shift}))'
                    if k==65:return f'signed_shr(({a}),{shift})'
                    if k==66:return f'signed_mod(({a}),{d-1}ULL)'
                    if k==24:return f'((I)((U)({a})>>{shift}))'
                    return f'((I)((U)({a})&{d-1}ULL))'
            t='I' if k>=65 else 'U'
            cond=' || (aa==IMIN && bb==-1)' if t=='I' else ''
            return f'({{ {t} aa=({a}),bb=({b}); if (!bb{cond}) goto replay; (I)(aa {sign} bb); }})'
        if k in (62,63,64):
            if id(x) not in self.a.safe:
                fn={62:'add',63:'sub',64:'mul'}[k]
                return f'({{ I z; if (__builtin_{fn}_overflow((I)({a}),(I)({b}),&z)) goto replay; z; }})'
            return f'(({a}) {sign} ({b}))'
        t='I' if k==67 else 'U'
        return f'((I)(({t})({a}) {sign} ({t})({b})))'
    def store(self,s):
        dst=s[1]
        if self.leaf:
            # Acyclic body: every static store executes at most once.
            # Keep a reverse log of overwritten words, including repeats.
            address=self.index(s)
            value=self.expr(s[3],self.ty.cls[dst])
            return (f'{{ I at=({address}); I val_out={value}; '
                    f'where[logged]=a{dst}+at; prior[logged++]=a{dst}[at]; '
                    f'a{dst}[at]=val_out; }}')
        if dst in self.sparse:
            address=self.index(s)
            value=self.expr(s[3],self.ty.cls[dst])
            count='++pressure; ' if self.count_stores else ''
            return (f'{{ I at=({address}); {count}'
                    f'snapshot(tags{dst},u{dst},(const U*)a{dst},n{dst},(U)at); '
                    f'a{dst}[at]={value}; }}')
        place=self.pinned.get(dst) or f'a{dst}[{self.index(s)}]'
        return f'{place}={self.expr(s[3],self.ty.cls[dst])};'
    def promote(self,body,iv):
        """A single, loop-invariant location can live in one register.
        All uses of that array must address it, and every store must
        execute unconditionally. Alias and whole-region bounds guards
        precede the load. A zero-trip loop performs neither load nor store.
        """
        if not self.full_range or not body or any(s[0]!='store' for s in body):
            return {},False
        outputs={s[1]:s[2] for s in body}
        if any(outputs[s[1]]!=s[2] for s in body):return {},False
        for s in body:
            for e in s[2:]:
                for t in exprs(e):
                    if t[0]=='at' and t[1] in outputs and t[2]!=outputs[t[1]]:return {},False
        regs={slot:idx for slot,idx in outputs.items() if self.ty.cls[slot]=='f' and schedule.invariant(idx,{iv})}
        independent=all(schedule.column_index(idx,iv,iv) for idx in outputs.values())
        return regs,independent
    def stmts(self,body):
        return [l for s in body for l in self.statement(s)]
    def small_int(self,x):
        # Every node in this expression is covered by an int32 interval
        # test on the packed path. The tail keeps full int64 arithmetic.
        op,k=x[:2]
        if op=='var':return f'((int)v{k})'
        if op=='lit':return f'((int){k}ULL)'
        if op=='len':return f'((int)n{k})'
        return f'({self.small_int(x[2])} {SYMBOL[k]} {self.small_int(x[3])})'

    def reduction(self,s,axis):
        # Evaluate a short panel of independent terms and fold its values
        # in source order. No reassociation, horizontal add or FMA.
        idx,step,limit,inclusive=axis
        if (step!=1 or inclusive or self.track or len(s[2])!=2 or
                not self.ty.arrays or not self.full_range or
                os.getenv('KUN_B29_ORDERED')=='off'):return
        stmt=s[2][0]
        if stmt[0]!='set' or self.ty.cls[stmt[1]]!='f':return
        target=stmt[1]
        rhs=stmt[2]
        if rhs[:2] not in (('op',69),('op',70)) or rhs[2]!=('var',target):return
        value=rhs[3]
        guards=[]
        small={}
        hasdiv=False
        for x in exprs(value):
            kind,k=x[:2]
            if kind=='var' and k==target:return
            if kind!='op':continue
            if k in (69,70,71):continue
            if k==72:
                # Keep the numerator observable. A NaN or infinity in a
                # denominator could otherwise collapse to a finite result.
                denom=x[3]
                if denom[:2]!=('op',76):return
                bounds=self.a.spans.get(id(denom[2]))
                if not bounds:return
                guards.append(f'if (({bounds[0]})<=0) return 0;')
                hasdiv=True
            elif k in (62,63,64):
                if id(x) not in self.a.safe:return
            elif k==76:
                for node in exprs(x[2]):
                    bounds=self.a.spans.get(id(node))
                    if not bounds:return
                    if node[0]=='op' and node[1] not in (62,63,64,65):return
                    small[bounds]=True
            elif k==65 and x[3][0]=='lit':
                d=x[3][1]
                if d<=1 or d>=(1<<63) or (d&(d-1)):return
                span=self.a.spans.get(id(x[2]))
                if not span:return
                guards.append(f'if (({span[0]})<0) return 0;')
            else:return
        if not hasdiv:return
        self.ordered=True
        self.small_lanes=False
        term=self.expr(value,'f',False)
        self.small_lanes=True
        lane_term=self.expr(value,'f',False)
        self.small_lanes=self.ordered=False
        fit=' && '.join(f'(({l})>=-2147483648LL && ({h})<=2147483647LL)' for l,h in small) or '1'
        if 'goto ' in term:return
        self.a.lines.extend(guards)
        self.stats['ordered_reductions']+=1
        iv=f'v{idx}'
        acc=f'v{target}'
        op=SYMBOL[rhs[1]]
        # A distinct induction alias avoids replacing names inside other
        # identifiers or emitting a user-controlled C fragment.
        import re
        lane=re.sub(rf'\b{iv}\b','lane',lane_term)
        return ['{',f'const I end=({self.expr(limit)});',f'if({fit})'+'{',
                f'for(;(W)end-{iv}>=32;{iv}+=32)'+'{',
                'F lanes[32];','#pragma GCC unroll 1','#pragma GCC ivdep',
                f'for(I t=0;t<32;t++){{ I lane={iv}+t; lanes[t]={lane}; }}',
                '__asm__ volatile(""::"m"(lanes));','#pragma GCC unroll 32',
                f'for(int q=0;q<32;q++) {acc}={acc}{op}lanes[q];',
                '}}',
                f'for(;{iv}<end;{iv}++) {acc}={acc}{op}({term});',
                f'if(bad || !finite_bits({acc}))goto replay;','}']
    def bounded_fp(self,s):
        # Delaying a finite check is valid only for a bounded inner loop.
        # For +, -, * a nonfinite input cannot become finite. Establish
        # that every produced value reaches a persistent sink and that
        # those sinks feed another sink on every subsequent iteration.
        test,body=s[1:]
        if s is self.a.tree or self.track or len(body)<3 or test[:2]!=('op',LAND):return
        limit=test[2]
        if (limit[:2]!=('op',67) or limit[2][0]!='var' or
                limit[3][0]!='lit' or not 0<limit[3][1]<=1048576):return
        iv=limit[2][1]
        if body[-1]!=('set',iv,('op',62,('var',iv),('lit',1))):return
        # There are no early exits, unbounded checks, writes or effects.
        # Comparisons retain their operand checks even inside the burst.
        floating={v for v in self.ty.local if self.ty.cls[v]=='f'}
        flows={v:{('entry',v)} for v in floating}
        written=set()
        created=set()
        for i,st in enumerate(body[:-1]):
            if st[0]=='if':
                if any(x[0]!='set' or x[1]==iv or x[1] in floating or x[2][0]!='lit'
                       for arm in st[2:] for x in arm):return
                # Comparisons may not conceal another arithmetic operation.
                if any(x[0]=='op' and x[1] not in (26,67,69,70,71,73,74)
                       for x in exprs(st[1])):return
                continue
            if st[0]!='set' or st[1] not in floating or st[2][0]!='op':return
            sources={('def',i)}
            created.add(('def',i))
            for x in exprs(st[2]):
                if x[0]=='var':
                    if x[1] not in flows:return
                    sources.update(flows[x[1]])
                elif x[0]=='op' and x[1] not in (69,70,71):return
                elif x[0] not in ('op','lit'):return
            flows[st[1]]=sources
            written.add(st[1])
        if not created:return
        # Greatest fixed point of sink variables that cannot lose a fault.
        sinks=written
        while sinks:
            live=set().union(*(flows[v] for v in sinks))
            keep={v for v in sinks if ('entry',v) in live}
            if keep==sinks:break
            sinks=keep
        if not sinks or not created<=live:return
        self.stats['bursts']+=1
        self.in_burst=True
        inner=self.stmts(body[:-1])
        self.in_burst=False
        fault=' || '.join(f'!finite_bits(v{x})' for x in sorted(sinks))
        return [f'if(v{iv}<0)goto replay;',f'while({self.expr(test)}){{',*inner,
                f'++v{iv};','}',f'if(bad || {fault})goto replay;']

    def chain(self,s):
        # Dense equality tests on a single scalar. Dispatch does not
        # speculate conditions, change arm order, or execute fallthroughs.
        tests=[]
        tail=(s,)
        var=None
        while len(tail)==1 and tail[0][0]=='if':
            _,test,yes,no=tail[0]
            if test[:2]!=('op',26):break
            x,y=test[2:]
            if x[0]=='lit':x,y=y,x
            if x[0]!='var' or y[0]!='lit' or y[1]>0x7fffffff:break
            if var is not None and x[1]!=var:break
            var=x[1]
            tests.append((y[1],yes))
            tail=no
        if len(tests)<4:return
        values={n for n,_ in tests}
        if len(values)!=len(tests) or max(values)-min(values)>3*len(tests):return
        lines=[f'switch(v{var}){{']
        for case,body in tests:
            lines.extend([f'case {case}: {{',*self.stmts(body),'break; }'])
        self.stats['fast_dispatches']+=1
        return [*lines,'default: {',*self.stmts(tail),'break; }','}']

    def window(self,s):
        # Only transform complete nested integer loops. A failed range
        # precondition always exits before the first write in this window.
        _,test,body=s
        if s is self.a.tree or self.pinned or test[:2]!=('op',67):return
        x,y=test[2:]
        if x[0]!='var' or y[0]!='var' or x==y:return
        left,right=x[1],y[1]
        i,j=f'v{left}',f'v{right}'
        inc=('set',left,('op',62,x,('lit',1)))
        dec=('set',right,('op',63,y,('lit',1)))
        def save(slot,stop):
            if slot not in self.sparse:return []
            return [f'if(n{slot}>1024) for(U mark=(U){i}&~(U)31; mark<(U)({stop}); mark+=32) '
                    f'snapshot(tags{slot},u{slot},(const U*)a{slot},n{slot},mark);']
        if (len(body)==2 and body[0][0]=='store' and body[0][2]==x and
                body[0][3][0]=='at' and body[1]==inc):
            dst=body[0][1]
            _,src,at=body[0][3]
            if self.ty.cls[dst]!='i':return
            if at==x:offset=0
            elif (at[:2]==('op',62) and at[2]==x and at[3][0]=='lit'
                    and at[3][1]<1<<31):offset=at[3][1]
            else:return
            self.stats['copy_windows']+=1
            return [f'if({i}<{j}){{',
                    f'if({i}<0 || {j}>n{dst} || {offset}>n{src}-{j})goto replay;',
                    *save(dst,j),
                    f'for(;{i}<{j};++{i}) a{dst}[{i}]=a{src}[{i}+{offset}];',
                    *([f'scratch=(U){i};'] if self.track else []),'}']
        if len(body)==5 and body[0][0]=='set' and body[0][2][0]=='at':
            tmp=body[0][1]
            arr=body[0][2][1]
            if tmp in (left,right) or self.ty.cls[arr]!='i':return
            if body!=(('set',tmp,('at',arr,x)),
                      ('store',arr,x,('at',arr,y)),
                      ('store',arr,y,('var',tmp)),inc,dec):return
            self.stats['copy_windows']+=1
            return [f'if({i}<{j}){{',f'if({i}<0 || {j}>=n{arr})goto replay;',
                    *save(arr,j+'+1'),
                    f'while({i}<{j}){{v{tmp}=a{arr}[{i}]; a{arr}[{i}]=a{arr}[{j}]; '
                    f'a{arr}[{j}]=v{tmp}; ++{i}; --{j};}}',
                    *([f'scratch=(U){j};'] if self.track else []),'}']

    def strip_twos(self,s):
        # For nonzero signed values, repeated exact division by two is a
        # trailing-zero scan. Zero and counter overflow must use CHV1.
        _,test,body=s
        if (len(body)!=2 or test[:2]!=('op',26) or test[3]!=('lit',0)
                or test[2][:2]!=('op',66) or test[2][3]!=('lit',2)
                or test[2][2][0]!='var' or body[0][0]!='set'):return
        n=test[2][2][1]
        count=body[0][1]
        if n==count:return
        if body!=(('set',count,('op',62,('var',count),('lit',1))),
                  ('set',n,('op',65,('var',n),('lit',2)))):return
        self.stats['bit_scans']+=1
        return [f'if(!v{n})goto replay;',f'if(!((U)v{n}&1)){{',
                f'unsigned tz=__builtin_ctzll((U)v{n});',
                f'if(__builtin_add_overflow(v{count},(I)tz,&v{count}))goto replay;',
                f'v{n}=signed_shr(v{n},tz);',
                *([f'scratch=(U)v{n};'] if self.track else []),'}']

    def statement(self,s):
        code,k=s[:2]
        if code=='reject':return ['goto replay;']
        if code=='resume':
            return [f'status={2+self.a.resumes.index(k)}; goto commit;']
        if code=='set':
            line=f'v{k}={self.expr(s[2],self.ty.cls[k])};'
            if self.track:
                value=f'bits(v{k})' if self.ty.cls[k]=='f' else f'(U)v{k}'
                line+=f' scratch={value};'
            return [line]
        if code=='store':return [self.store(s)]
        if code=='if':
            chain=self.chain(s)
            if chain:return chain
            return ['if ('+self.expr(k)+'){',*self.stmts(s[2]),'}else{',*self.stmts(s[3]),'}']
        if code!='loop':raise Reject('invalid structural node')
        special=self.strip_twos(s) or self.window(s) or self.bounded_fp(s)
        if special:return special
        axis=self.a.loops[id(s)]
        if axis is None:
            # Evaluate the real test, with all of its short-circuit edges.
            # A failed speculative operation must not control another trip.
            fault=['if(bad) goto replay;'] if self.ty.fp else []
            poll=['/*TIER_POLL*/'] if s is self.a.tree else []
            return ['for(;;){',*fault,'if(!('+self.expr(s[1])+')) break;',
                    *fault,*poll,*self.stmts(s[2]),'}',*fault]
        idx,step,limit,inclusive=axis
        ordered=self.reduction(s,axis)
        if ordered:return ordered
        if self.can_schedule:
            plan=schedule.match(s)
            if plan:
                self.stats['tiled']+=1
                self.stats['interchanged']+=int(plan.interchanged)
                return schedule.emit(plan,self.expr,self.store,simd='#pragma GCC ivdep',check='if(bad)goto replay;')
        cmp=('<' if step>0 else '>')+('=' if inclusive else '')
        # The interval check also proves the last induction update.
        active=f'v{idx}{cmp}({self.expr(limit)})'
        before=[];after=[]
        regs,independent=self.promote(s[2][:-1],idx)
        if regs:
            self.stats['pinned_fp']+=len(regs)
            before=['if ('+active+'){']
            for slot,index in regs.items():
                address=f'a{slot}[{self.expr(index)}]'
                reg=f'carry{slot}'
                self.pinned[slot]=reg
                before.append(f'F {reg}={address};')
                after.append(f'{address}={reg};')
            after.append('}')
        if independent:before.append('#pragma GCC ivdep')
        parts=s[2][:-1]
        if regs:
            # Split independent pointwise updates away from carries. Two
            # streams may read the same inputs, never each other's outputs.
            point=[t for t in parts if t[1] not in regs]
            outputs={t[1] for t in parts}
            if (point and all(schedule.column_index(t[2],idx,idx) for t in point)
                    and not any(e[0]=='at' and e[1] in outputs and
                                (e[1] in regs)!=(t[1] in regs)
                                for t in parts for x in t[2:] for e in exprs(x))):
                self.stats['fission']+=1
                before += [f'const I first{idx}=v{idx};','#pragma GCC ivdep',
                           f'for(;{active};v{idx}+={step})'+'{',*self.stmts(point),'}',
                           'if(bad)goto replay;',f'v{idx}=first{idx};']
                parts=[t for t in parts if t[1] in regs]
        body=self.stmts(parts)
        if s is self.a.tree and not regs and not independent:
            body.insert(0,'/*TIER_POLL*/')
        self.pinned.clear()
        if (not self.ty.arrays or any(x[0]=='loop' and x is not s for x in walk(s))) and self.ty.fp:
            body.append('if(bad)goto replay;')
        update=f'v{idx}+={step}'
        if self.track:update+=f',scratch=(U)v{idx}'
        return [*before,f'for(;{active};{update})'+'{',*body,'}',*after]
    def source(self,pc):
        a=self.a
        arrays=sorted(self.ty.arrays)
        out=sorted(self.ty.out)
        resume=bool(a.resumes or '/*TIER_POLL*/' in self.body)
        if self.leaf:
            if self.ty.fp or a.resumes:raise Reject('non-integer leaf')
            lines=[f'if(m[0]<{K.FIRST_FRAME} || m[0]>={K.CALL_LIMIT} || '
                   f'm[{K.ROOTS}]>{K.ROOT_LIMIT-256} || m[{K.FRONTIER}]<{K.FIRST_BLOCK} || '
                   f'm[{K.FRONTIER}]>={K.HEAP_END}) return 0;']
        else:
            lines=['U bad=0; U *f=m+m[0];']
            if self.track:lines.append('U scratch=m[1];')
            if resume:lines.append('int status=1;')
            if any(i>=64 for i in a.written):
                lines.append(f'if(m[{K.ROOTS}]>{K.ROOT_LIMIT-256}) return 0;')
            mask=sum(1<<(x-1) for x in a.written if x<64)
            lines.append(f'if((f[{K.LOCAL_MASK}]|f[{K.LOCAL_MASK-1}])&{mask}ULL) return 0;')
        for s in sorted(self.ty.local):
            t=self.ty.cls[s]
            if self.leaf:v=f'(I)argv[{s-1}]' if s<=self.leaf.arity else '0'
            elif s>=64:v='0'
            else:v=f'fp(f[{s}])' if t=='f' else f'(I)f[{s}]'
            lines.append(f'{CAST[t]} v{s}={v};')
        for i,s in enumerate(arrays):
            t=CAST[self.ty.cls[s]]
            base=f'argv[{s-1}]' if self.leaf else f'f[{s}]'
            lines+= [f'const U p{s}={base};',
                     f'if(p{s}<{K.FIRST_BLOCK+K.LENGTH_OFFSET_IN_CELLS} || p{s}>=m[{K.FRONTIER}])return 0;',
                     f'if(!((m[{K.BITMAP}+((p{s}-{K.EMPTY_STRING})>>6)]>>(p{s}&63))&1))return 0;',
                     f'if(m[p{s}-4]!=1 || m[p{s}-3] || m[p{s}-2] || m[p{s}]>=m[{K.FRONTIER}]-p{s})return 0;',
                     f'if(m[p{s}-5]<m[p{s}]+6 || m[p{s}-5]>m[{K.FRONTIER}]-(p{s}-5))return 0;',
                     f'const I n{s}=(I)m[p{s}];',
                     f'{t} *restrict a{s}=({t} *)(m+p{s}+1);']
            for other in arrays[:i]:
                if s in out or other in out:
                    lines.append(f'if(!(p{s}+n{s}<p{other} || p{other}+n{other}<p{s})) return 0;')
        lines+=a.lines
        if self.solid:lines.append(f'if(({self.total})>131072)return -2;')
        if self.leaf:
            stores=sum(1 for x in walk(a.tree) if x[0]=='store')
            if stores:
                lines.append(f'I *where[{stores}],prior[{stores}]; U logged=0;')
            lines+=self.body
            lines+=[f'argv[0]=(U)v{self.leaf.result}; return 1;', 'replay:']
            if stores:lines.append('while(logged){ --logged; *where[logged]=prior[logged]; }')
            return '\n'.join(lines+['return 0;'])
        # With no late checks and no FP operations, every possible failure
        # precedes the first write. Nothing needs restoring in that case.
        if out and not self.sparse and not self.ty.fp and not any('goto replay' in line for line in self.body):
            self.stats['elided_backups']+=len(out)
            out=[]
        spans={s:[] for s in out}
        for node in walk(a.tree):
            if node[0]=='store' and node[1] in spans:spans[node[1]].append(a.indices.get(id(node)))
        lines+=['U used=0;']
        for s in out:
            ranges=spans[s]
            if all(ranges):
                lo,hi=ranges[0]
                for l,h in ranges[1:]:
                    lo=f'minw({lo},{l})'
                    hi=f'maxw({hi},{h})'
                lines.append(f'const U lo{s}=({lo}),sz{s}=(U)({hi})-lo{s}+1;')
            else:lines.append(f'const U lo{s}=0,sz{s}=n{s};')
            lines.append(f'if(sz{s}>{K.HEAP_END-K.FIRST_BLOCK}-used) return 0;')
            lines.append(f'const U off{s}=used; used+=sz{s};')
        for s in sorted(self.sparse):
            lines.append(f'const U mark{s}=used; if(n{s}>1024) used+=((U)n{s}+2047)>>11;')
        if out:
            self.stats['workspace_regions']+=1
            lines.append('if(used>capacity){ *need=used; return -1; }')
        for s in out:
            lines.append(f'U *u{s}=undo+off{s};')
            if s in self.sparse:
                lines.append(f'U *tags{s}=undo+mark{s}; clear_tags(tags{s},u{s},(const U*)a{s},n{s});')
            else:
                lines.append(f'save_words(u{s},a{s}+lo{s},sz{s});')
        lines+=self.body
        if resume:lines.append('commit:')
        lines+=['if(bad)goto replay;']
        for s in sorted(a.written):
            if s>=64:continue
            v=f'bits(v{s})' if self.ty.cls[s]=='f' else f'(U)v{s}'
            lines.append(f'f[{s}]={v};')
        if self.track:lines.append('m[1]=scratch;')
        else:lines.append(f'm[1]=(U)v{a.loops[id(a.tree)][0]};')
        lines+=['return status;' if resume else 'return 1;','replay:']
        for s in out:
            if s in self.sparse:
                lines.append(f'restore((U*)a{s},u{s},tags{s},n{s});')
            else:
                lines.append(f'save_words(a{s}+lo{s},u{s},sz{s});')
        lines+=['return 0;']
        return '\n'.join(lines)
