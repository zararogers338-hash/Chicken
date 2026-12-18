import sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from trial import execute,save
def validate(a):
    assert len({b.splitlines()[1] for b in a.values()})==1
    assert all(abs(float(b.splitlines()[0])-math.pi)<1.01e-9 for b in a.values())
save("speed",[execute("speed","leibniz","1,000,000,000",{"N":1000000000},check=validate,cpu=4,note="单线程顺序累加，三方核对双精度位模式。")])
