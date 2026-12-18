"""Bounded equality saturation for pure, total, signed 64-bit expression islands.

One node ID is also its initial e-class ID. Nodes contain operator and child
classes; shared nodes are hash-consed. Rebuilding after merges restores
congruence. Final extraction is checked a second time by the polynomial
domain, independently of how the e-classes were joined.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
import argparse
import json
import os
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import kun_equiv as eq
from b29_types import MASK, SIGNED, signed_range
from kun_ir import induction

MATH = {"+":62, "-":63, "*":64}
SYMBOL = {v:k for k,v in MATH.items()}
PRICE = {"num":1, "var":1, "+":1, "-":1, "*":3}
MAX_NODES, MAX_ROUNDS, MAX_WORK, MAX_TREE = 128, 7, 4096, 48


class Limit(Exception):
    pass


def cost(tree):
    return PRICE[tree[0]] + (sum(map(cost, tree[1:])) if len(tree)==3 else 0)


def size(tree):
    return 1 + (sum(map(size, tree[1:])) if len(tree)==3 else 0)


def peak(tree):
    if len(tree)==2:
        return 1
    return max(peak(tree[1]),1+peak(tree[2]))


def show(tree):
    if tree[0]=="var":
        return str(tree[1])
    if tree[0]=="num":
        x=tree[1]
        return str(x) + ("i" if x > 4294967295 else "")
    return f"({show(tree[1])} {tree[0]} {show(tree[2])})"


class EGraph:
    def __init__(self, ranges, max_nodes=MAX_NODES):
        self.ranges = ranges
        self.cap = min(max_nodes, MAX_NODES)
        self.nodes = []
        self.parent = []
        self.box = []
        self.memo = {}
        self.rules = Counter()
        self.rounds = self.work = 0

    def find(self, x):
        while x != self.parent[x]:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def canonical(self, node):
        if len(node)==2:
            return node
        op,a,b = node
        a,b = self.find(a), self.find(b)
        if op in ("+", "*") and b<a:
            a,b=b,a
        return op,a,b

    def add(self, node):
        self.work += 1
        if self.work > MAX_WORK:
            raise Limit
        node = self.canonical(node)
        if node in self.memo:
            return self.find(self.memo[node])
        if len(node)==2:
            kind,v = node
            interval = (v,v) if kind=="num" else self.ranges[v]
        else:
            op,a,b = node
            interval = signed_range(MATH[op], self.box[a],self.box[b])
            if interval is None:
                return None   # No representation for a possibly trapping operation.
        if len(self.nodes)>=self.cap:
            raise Limit
        idx = len(self.nodes)
        self.nodes.append(node)
        self.box.append(interval)
        self.parent.append(idx)
        self.memo[node]=idx
        return idx

    def insert(self, tree):
        if len(tree)==2:
            return self.add(tree)
        a,b=self.insert(tree[1]),self.insert(tree[2])
        if a is None or b is None:
            return None
        return self.add((tree[0],a,b))

    def merge(self,a,b,rule):
        if a is None or b is None:
            return False
        a,b=sorted((self.find(a),self.find(b)))
        if a==b:
            return False
        x,y=self.box[a],self.box[b]
        lo,hi=max(x[0],y[0]),min(x[1],y[1])
        if lo>hi:
            raise Limit   # invalid range analysis; abandon the entire island
        self.parent[b]=a
        self.box[a]=(lo,hi)
        self.rules[rule]+=1
        return True

    def rebuild(self):
        # A child union can make any number of previously distinct parents
        # congruent. Iterate to closure, including through several levels.
        while True:
            changed=False
            memo={}
            for owner, node in enumerate(self.nodes):
                key=self.canonical(node)
                if key in memo:
                    changed |= self.merge(memo[key],owner,"congruence")
                else:
                    memo[key]=self.find(owner)
            if not changed:
                self.memo=memo
                return

    def describe(self):
        """Serialize live alternatives, including back references, as class IDs."""
        classes={}
        for idx,node in enumerate(self.nodes):
            owner=self.find(idx)
            bucket=classes.setdefault(owner,dict(id=owner,interval=self.box[owner],members=[]))
            item=self.canonical(node)
            if item not in bucket["members"]:
                bucket["members"].append(item)
        return list(classes.values())

    def constant(self, k):
        a,b=self.box[self.find(k)]
        return a if a==b else None

    def rewrite(self, out, node, members):
        op,a,b=node
        ca,cb = self.constant(a), self.constant(b)
        if ca is not None and cb is not None:
            v={"+":ca+cb,"-":ca-cb,"*":ca*cb}[op]
            if SIGNED[0]<=v<=SIGNED[1]:
                self.merge(out,self.add(("num",v)),"fold")
            return
        if op=="-" and a==b:
            self.merge(out,self.add(("num",0)),"cancel")
        if op=="-" and cb==0:
            self.merge(out,a,"identity")
        for x,y in ((a,b),(b,a)):
            c=self.constant(y)
            if (op=="+" and c==0) or (op=="*" and c==1):
                self.merge(out,x,"identity")
            if op=="*" and c==0:
                self.merge(out,y,"annihilate")
            if op=="+" and x==a and a==b:
                two=self.add(("num",2))
                self.merge(out,self.add(("*",x,two)),"double")
            # Generate an alternative tree without deleting the old one.
            for inner,u,v in members.get(x,()):
                self.work+=1
                if self.work>MAX_WORK:
                    raise Limit
                if x in (u,v):
                    continue
                if op=="+" and inner=="-" and y==v:
                    self.merge(out,u,"cancel")
                if op=="-" and x==a and inner=="+" and y in (u,v):
                    self.merge(out,v if u==y else u,"cancel")
                if op=="-" and x==b and inner=="-" and y==u:
                    self.merge(out,v,"cancel")
                if op==inner and op in ("+","*") and c is not None:
                    for item,other in ((u,v),(v,u)):
                        if self.constant(item) is not None:
                            group=self.add((op,item,y))
                            if group is not None:
                                self.merge(out,self.add((op,other,group)),"associate")
                if inner=="*" and op in ("+","-") and x==a:
                    for inner2,r,s in members.get(y,()):
                        self.work+=1
                        if self.work>MAX_WORK:
                            raise Limit
                        if inner2!="*" or y in (r,s):
                            continue
                        for common,left in ((u,v),(v,u)):
                            if common not in (r,s):
                                continue
                            right=s if r==common else r
                            summed=self.add((op,left,right))
                            if summed is not None:
                                self.merge(out,self.add(("*",common,summed)),"factor")

    def saturate(self):
        for _ in range(MAX_ROUNDS):
            self.rounds+=1
            before=len(self.nodes),sum(self.rules.values())
            snapshot=list(self.memo.items())
            members=defaultdict(list)
            for node,k in snapshot:
                if len(node)==3:
                    members[k].append(node)
            for node,k in snapshot:
                if len(node)==3:
                    self.rewrite(k,node,members)
            self.rebuild()
            if before==(len(self.nodes),sum(self.rules.values())):
                return
        raise Limit

    def extract(self, root):
        # Positive costs make a cycle strictly more expensive than its child.
        # Relax all hyperedges; prefer lower stack use on equal-cost trees.
        best={}
        for _ in range(len(self.nodes)+1):
            changed=False
            for node,k in self.memo.items():
                if len(node)==2:
                    candidate=(1,1,1,node)
                else:
                    op,a,b=node
                    if a not in best or b not in best:
                        continue
                    x,y=best[a],best[b]
                    if x[2]+y[2]+1>MAX_TREE:
                        continue
                    if op in ("+","*") and y[1]>x[1]:
                        x,y=y,x
                    candidate=(x[0]+y[0]+PRICE[op],max(x[1],1+y[1]),
                               x[2]+y[2]+1,(op,x[3],y[3]))
                if k not in best or candidate[:3]<best[k][:3]:
                    best[k]=candidate
                    changed=True
            if not changed:
                return best[self.find(root)][3]
        raise Limit


@dataclass
class Report:
    result: tuple
    status: str
    graph: EGraph

    def metadata(self, original):
        g=self.graph
        return dict(status=self.status, result=show(self.result),
                    before=cost(original), after=cost(self.result),
                    nodes=len(g.nodes), classes=len({g.find(i) for i in range(len(g.nodes))}),
                    unions=sum(g.rules.values()), rounds=g.rounds, rules=dict(g.rules))


def _reference(tree,ranges,max_nodes=MAX_NODES):
    """Return the input on a budget miss, unknown safety or failed validation."""
    g=EGraph(ranges,max_nodes)
    if size(tree)>MAX_TREE:
        return Report(tree,"BUDGET",g)
    try:
        root=g.insert(tree)
        if root is None:
            return Report(tree,"UNPROVEN",g)
        g.saturate()
        best=g.extract(root)
        if (cost(best) >= cost(tree) or size(best)>size(tree)
                or peak(best)>peak(tree)):
            return Report(tree,"UNCHANGED",g)
        # A separate normal form check excludes both inexact identities and
        # newly introduced intermediate overflow, regardless of graph policy.
        domain=eq.Domain(dict(ranges))
        a,b=domain.analyze(tree),domain.analyze(best)
        if a.safe and b.safe and a.key==b.key:
            return Report(best,"REDUCED",g)
        return Report(tree,"UNPROVEN",g)
    except (Limit,eq.Budget):
        return Report(tree,"BUDGET",g)


# The native pass owns all insertion, overflow guards, equality saturation,
# congruence rebuilding and extraction. Python handles syntax/diagnostics and
# checks each profitable rewrite in an independent polynomial domain.
_RULES=("congruence","fold","cancel","identity","annihilate","double","associate","factor")
_TAGS={"+":3,"-":4,"*":5}

def _request(tree,ranges,capacity):
    names=[]
    packet=[capacity,size(tree)]
    def postorder(t):
        op,x=t[:2]
        if op=="num":
            packet.extend((1,x))
        elif op=="var":
            if x not in names:names.append(x)
            packet.extend((2,names.index(x),*ranges[x]))
        else:
            postorder(x)
            postorder(t[2])
            packet.append(_TAGS[op])
    postorder(tree)
    return (" ".join(map(str,packet))+"\n").encode("ascii"),names


def _native_report(path,tree,ranges,capacity):
    from kun_pass_ipc import invoke
    payload,names=_request(tree,ranges,capacity)
    report,_,via=invoke(path,'eg',payload,
        lambda raw:_decode_report(raw,names,tree,ranges,capacity),15,65536)
    report.graph.transport=via
    return report


def _decode_report(raw,names,tree,ranges,capacity):
    header,rules,*data=raw.splitlines()
    tag,*fields=header.split()
    status,root,n,rounds,work=map(int,fields)
    counters=list(map(int,rules.split()))
    def valid(x):
        if not x:raise ValueError("invalid native e-graph response")
    valid(tag==b"EG300" and status in (0,1,2) and 0<=n==len(data)<=capacity)
    valid(0<=rounds<=MAX_ROUNDS and 0<=work<=MAX_WORK)
    valid(len(counters)==len(_RULES) and all(k>=0 for k in counters))
    g=EGraph(ranges,capacity)
    g.native=True
    g.rounds=rounds
    g.work=work
    g.rules=Counter({k:c for k,c in zip(_RULES,counters) if c})
    choices={}
    for j,row in enumerate(data):
        k,t,x,y,lo,hi,pick,swap=map(int,row.split())
        valid(0<=k<=j and 1<=t<=5 and SIGNED[0]<=lo<=hi<=SIGNED[1])
        valid(k==j or (g.parent[k]==k and g.box[k]==(lo,hi)))
        if t==1:
            valid(SIGNED[0]<=x<=SIGNED[1])
            node=("num",x)
        elif t==2:
            valid(0<=x<len(names))
            node=("var",names[x])
        else:
            valid(0<=x<j and 0<=y<j)
            node=("+-*"[t-3],x,y)
        if status==0:
            valid(0<=pick<n and swap in (0,1))
            valid(choices.setdefault(k,(pick,swap))==(pick,swap))
        g.nodes.append(node)
        g.parent.append(k)
        g.box.append((lo,hi))
    valid(sum(counters)==n-len(set(g.parent)))
    if status:return Report(tree,"BUDGET" if status==2 else "UNPROVEN",g)
    valid(root in choices)
    remaining=MAX_TREE
    def extract(k):
        nonlocal remaining
        remaining-=1
        valid(remaining>=0)
        index,swap=choices[k]
        valid(g.parent[index]==k)
        node=g.nodes[index]
        if len(node)==2:return node
        op,x,y=node
        if swap:
            valid(op!="-")
            x,y=y,x
        return op,extract(g.parent[x]),extract(g.parent[y])
    best=extract(root)
    if cost(best)>=cost(tree) or size(best)>size(tree) or peak(best)>peak(tree):
        return Report(tree,"UNCHANGED",g)
    try:
        domain=eq.Domain(dict(ranges))
        a,b=domain.analyze(tree),domain.analyze(best)
        if a.safe and b.safe and a.key==b.key:
            return Report(best,"REDUCED",g)
    except eq.Budget:
        return Report(tree,"BUDGET",g)
    return Report(tree,"UNPROVEN",g)


def optimize(tree,ranges,max_nodes=MAX_NODES):
    mode=os.environ.get("KUN_NATIVE_PASSES","auto")
    if mode not in ("auto","off","required"):
        raise ValueError("KUN_NATIVE_PASSES requires auto, off or required")
    path=Path(os.environ.get("KUN_BOOTSTRAP_ROOT") or Path(__file__).resolve().parents[1]/"bin")/"kun-egraph"
    cap=min(MAX_NODES,max_nodes)
    if size(tree)>MAX_TREE or cap<1:
        return Report(tree,"BUDGET",EGraph(ranges,cap))
    if mode!="off":
        import subprocess
        try:
            if not path.is_file():raise FileNotFoundError(str(path))
            report=_native_report(path,tree,ranges,cap)
            if os.environ.get("KUN_PASS_TRACE")=="1":
                print(f"Kun pass egraph engine=kun status={report.status} nodes={len(report.graph.nodes)} "
                      f"saved={cost(tree)-cost(report.result)} path={path} transport={report.graph.transport}",file=sys.stderr)
            return report
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            if mode=="required":
                raise RuntimeError(f"required Kun egraph pass unavailable: {exc}") from exc
            if os.environ.get("KUN_PASS_TRACE")=="1":
                print(f"Kun pass egraph engine=python reason={exc}",file=sys.stderr)
    return _reference(tree,ranges,cap)



def actions_for(tree):
    op,x=tree[:2]
    if op=="num":
        return [("imm",x & MASK)]
    if op=="var":
        return [("read",int(x[1:]))]
    return actions_for(x)+actions_for(tree[2])+[("math",MATH[op])]


def reduce(actions):
    """Isolate total subtrees between writes; never reassociate a trapping parent.

    A source variable is a snapshot of a frame slot within this expression.
    Don't carry any of those snapshots across a store, a DUP or a branch.
    """
    facts=induction(actions)
    if (not facts or len(actions)>160 or os.getenv("KUN_B29_EGRAPH")=="off"
            or os.getenv("KUN_B29_EQUIV")=="off"):
        return
    slot,limit=facts
    ranges={}
    out=list(actions[:4])
    stack=[]
    stats=Counter()
    budget=8

    def visit(tree):
        nonlocal budget
        if budget<=0 or len(tree)==2 or size(tree)<5:
            return tree
        budget-=1
        trial=optimize(tree,ranges)
        if trial.status=="REDUCED":
            stats["egraph_nodes"]+=len(trial.graph.nodes)
            stats["egraph_unions"]+=sum(trial.graph.rules.values())
            stats["egraph_saved"]+=cost(tree)-cost(trial.result)
            return trial.result
        if trial.status=="UNPROVEN":
            return (tree[0],visit(tree[1]),visit(tree[2]))
        return tree

    for kind,arg in actions[4:-4]:
        if kind=="read":
            name=f"s{arg}"
            ranges[name]=(0,limit-1) if arg==slot else SIGNED
            stack.append(("var",name))
        elif kind=="imm" and 0<=arg<=MASK:
            stack.append(("num",arg if arg<=SIGNED[1] else arg-MASK-1))
        elif kind=="math" and arg in SYMBOL and len(stack)>=2:
            rhs,lhs=stack.pop(),stack.pop()
            stack.append((SYMBOL[arg],lhs,rhs))
        elif kind=="write" and len(stack)==1:
            out.extend(actions_for(visit(stack.pop())))
            out.append((kind,arg))
        else:
            # Includes untyped copies, conversions, division and floating math.
            return
    out+=actions[-4:]
    if not stack and stats and induction(out)==facts:
        stats["egraph_loops"]=1
        return out,stats


def main():
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(64,f"kun egraph: {message}\n")
    parser=Parser(prog="kun egraph",allow_abbrev=False,
                  description="Explore checked signed +, -, * with a bounded e-graph.")
    parser.add_argument("expression",metavar="EXPR")
    parser.add_argument("--range",action="append",default=[],metavar="NAME=LO..HI")
    parser.add_argument("--max-nodes",type=int,default=MAX_NODES)
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    if not 1 <= args.max_nodes <= MAX_NODES:
        parser.error(f"--max-nodes must be between 1 and {MAX_NODES}")
    try:
        ranges={}
        for spec in args.range:
            m=re.fullmatch(rf"({eq._NAME}|len\({eq._NAME}\))=(-?[0-9]{{1,19}})\.\.(-?[0-9]{{1,19}})",spec)
            if not m or m[1] in ranges:
                raise eq.ParseError("无效或重复的 --range 参数")
            ranges[m[1]]=(int(m[2]),int(m[3]))
        tree,kind=eq.parse(args.expression)
        def supported(t):
            return t[0] in ("num","var") or (t[0] in MATH and supported(t[1]) and supported(t[2]))
        if kind!="int" or not supported(tree):
            raise eq.ParseError("仅支持有符号整数、变量、长度和加减乘")
        # Reuse exactly the expression checker's range validation.
        box=eq.prove(args.expression,args.expression,ranges)["ranges"]
        trial=optimize(tree,box,args.max_nodes)
    except eq.ParseError as err:
        parser.error(str(err))
    data=trial.metadata(tree)
    data.update(expression=args.expression,ranges=box,engine="kun" if getattr(trial.graph,"native",False) else "python")
    if args.json:
        data["eclasses"]=trial.graph.describe()
        print(json.dumps(data,ensure_ascii=False,sort_keys=True))
    else:
        print(f"{trial.status}  {data['result']}")
        print(f"cost {data['before']} -> {data['after']}   nodes={data['nodes']} "
              f"classes={data['classes']} unions={data['unions']} rounds={data['rounds']}")
        if data['rules']:
            print(" ".join(f"{k}={v}" for k,v in sorted(data["rules"].items())))
        if trial.status=="UNPROVEN":
            print("无法排除中间溢出或证明改写安全，保留原式")
        if trial.status=="BUDGET":
            print("达到搜索预算，保留原式")
    return 2 if trial.status in ("UNPROVEN","BUDGET") else 0


if __name__=="__main__":
    sys.exit(main())
