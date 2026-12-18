"""Independent CLI, domain, boundary and metamorphic checks for kun equiv."""
from pathlib import Path
import itertools
import json
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from kun_equiv import MAX_INT, MIN_INT, concrete, exclusive_bound
from kun_equiv import normalize_compare, observed, parse, prove, symbolic

kun = ROOT/"bin/kun"


def check(x, y, /, status="PROVED", **limits):
    result = prove(x, y, limits)
    assert result["status"] == status, (x,y,result)
    if status == "COUNTEREXAMPLE":
        witness = result["witness"]
        assert result["left"] != result["right"]
        for name, v in witness.items():
            lo, hi = result["ranges"][name]
            assert lo <= v <= hi
        assert observed(parse(x)[0],witness) == result["left"]
        assert observed(parse(y)[0],witness) == result["right"]
    return result


assert exclusive_bound("<=",MAX_INT) is None
assert exclusive_bound(">=",MIN_INT,True) == MIN_INT+1
assert exclusive_bound("<",MAX_INT) == MAX_INT
assert exclusive_bound("!=",7) is None
assert normalize_compare("<",True,True) == "<="
for x in ["i<=1253", "1254>i", "!(i>=1254)", "!(1253<i)", "1253>=i"]:
    check(x,"i<1254")
check("i < len(a)","i <= len(a)-1")
check("x < y || x == y","x <= y")
check("!(x == y || z > 3)","x != y && z <= 3")
check("false && 1/0 < 3","false")
check("x*y + z","z+y*x",x=(-100,0),y=(-15,15),z=(0,100))
check("(x+y)*z","x*z+y*z",x=(-100,0),y=(-15,15),z=(0,100))
check("x-y+y","x",x=(-420,420),y=(-420,420))
check("x+1>x","true",x=(MIN_INT,MAX_INT-1))
check("x-(x/d)*d","x%d",d=(1,MAX_INT))
check("x/d*d+x%d","x",d=(1,MAX_INT))
check("x/2==0","x>=-1 && x<=1","UNKNOWN")
check("x/2==0","x>=-1 && x<=1",x=(-30,30))
assert check("x+1>x","true","COUNTEREXAMPLE")["witness"]["x"]==MAX_INT
assert check("x - (x/d)*d","x % d","COUNTEREXAMPLE")["witness"]["d"]==0
check("x-y+y","x","COUNTEREXAMPLE")
check("x!=0 && 9/x>0","9/x>0 && x!=0","COUNTEREXAMPLE")
check("x<1254","x<=1254","COUNTEREXAMPLE")
check("x%3","x-3*(x/3)")

def cli(rc,*args):
    p=subprocess.run([kun,"equiv",*args],capture_output=True,text=True,timeout=10)
    assert p.returncode==rc, (args,p.stdout,p.stderr)
    return p.stdout

assert "PROVED" in cli(0,"(i+1)*2","2*i+2","--range","i=0..17")
assert "UNKNOWN" in cli(2,"x/2==0","x>=-1 && x<=1")
r=json.loads(cli(1,"--json","x-(x/d)*d","x%d"))
assert (r["left"],r["right"])==("E0303","E0304")
for x in ("read()", "a[0]", "1.0", "1u", "0x01", "x = 3", "x < y < 3", "x && true",
          "1 /", "2147483648*true", "x; exit(1)", "1"*300, "("*300+"x"+")"*300):
    cli(64,x,"x")
cli(64,"x","x","--range","y=1..2")
cli(64,"x","x","--range","x=5..2")
cli(64,"x","x","--range","x=1..2","--range","x=3..4")
cli(64,"x","true")
print("PASS: expression proofs, checked reassociation, integer cuts, Boolean complements, witnesses and unknown results.")

# Prove symbolic identities, then independently require agreement on *every*
# input in small boxes. No sampled identity is used as a proof.
rng=random.Random(293)
box={"x":(-6,7),"y":(-3,6)}
domain=[dict(zip(box,v)) for v in itertools.product(range(-6,8),range(-3,7))]
def term():
    return rng.choice(["x", "y", "x-1", "x+2", "x*y", "x%3", "x/2", "7", "-1", "x/5", "y*y", "2*y"])
def cond():
    return f"({term()}){rng.choice(['<','<=','==','!=','>','>='])}({term()})"
proofs=0
for _ in range(240):
    a,b,c=cond(),cond(),cond()
    left=f"({a}) && ({b})"
    right=rng.choice([f"!(!({b}) || !({a}))",f"({b}) || ({a})",f"({a}) && ({c})"])
    u,v=parse(left)[0],parse(right)[0]
    if symbolic(u,v,box):
        proofs+=1
        for values in domain:
            assert concrete(u,values)==concrete(v,values),(left,right,values)
assert proofs>60

# Check actual VM handling of errors and reversed operands, including cases
# where arithmetic order matters. The checker is pure, so test programs are
# created only here, never by the equiv CLI.
with tempfile.TemporaryDirectory() as folder:
    f=Path(folder)/"control.kun"
    for source,expected in [("1/0 <= 1%0","E0304"),("1/0 > 1%0","E0304"),
                            ("1/0 >= 1%0","E0303"),("1/0 < 1%0","E0303"),
                            ("-9223372036854775808 % -1","E0313"),("false && 1/0>0",False),
                            ("-17 / 4",-4),("-17 % 4",-1)]:
        actual=observed(parse(source)[0],{})
        assert actual==expected
        f.write_text("fn main(){ println("+source+") }\n")
        p=subprocess.run([kun,"run",f],capture_output=True,text=True,timeout=12)
        if isinstance(expected,str):
            assert p.returncode==70 and expected in p.stderr,(source,p)
        else:
            assert p.returncode==0 and p.stdout.strip()==str(expected).lower(),(source,p)
print("PASS: Boolean symbolic checks vs exhaustive domains, VM fault order, short circuit, signed division and remainder.")
