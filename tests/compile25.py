"""Verify direct shorthand paths against the reference four-glyph toolchain."""
import os
import random
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
rng = random.Random(250025)
cache = dict(os.environ, KUN_NO_CACHE="1")
cache.pop("KUN_REFERENCE", None)
reference = dict(cache, KUN_REFERENCE="1")


def run(*command, data=None, env=cache, status=0, src=None):
    result = subprocess.run(command, stdin=src, input=data, capture_output=True, env=env, timeout=60)
    assert result.returncode == status, (command, result.returncode, result.stderr[:350])
    return result.stdout


def compare_feed(src):
    feed = src.encode("ascii")
    out = run("bin/kun-feed25",data=feed)
    pure = run("bin/chicken-feed",data=feed)
    expected = run("bin/chickenc",data=pure)
    assert out == expected, (len(out),len(expected))


compare_feed("INC\nINC\nBEGIN\nDEC\nRIGHT\nINC\nLEFT\nEND\nLIT 4294967295\nLABEL @8191\nJMP @8191\n")
compare_feed("JMP last\nLABEL head\nCALL @0\nLABEL @0\nRET\nLABEL last\n")
for bad in [b"LIT 4294967296\n",b"END\n",b"BEGIN\n",b"LOAD 4194304\n",b"HALT 256\n",
            b"FDREAD 1024\n",b"JZ nowhere\n",b"LABEL twice\nLABEL twice\n",b"LIT 12\0oops\n",
            b"LIT 1\nINVALID\n",b"LIT 1\nADD 5\n",b"JMP @8192\n",b"STORE -1\n"]:
    assert not run("bin/kun-feed25", data=bad, status=65)
labels=["target"+str(i) for i in range(150)]
rows=[]
for lab in labels:
    rows += ["LABEL "+lab, "LIT "+str(rng.getrandbits(32)), "JZ "+rng.choice(labels),
             "LOAD "+str(rng.randrange(4194304)), "LIT 1",rng.choice(["IADD","IMUL","LT","XOR","MOD","EQ"])]
compare_feed("\n".join(rows)+"\n")
print("PASS: direct CHV1 assembly matches pure Chicken for label relocation, loops, literals and errors.")
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    inputs=["benchmarks/hello.kun", "benchmarks/maps.kun", "examples/abstractions.kun",
            "examples/async.kun","examples/propagate.kun","benchmarks/records.kun"]
    for path in inputs:
        with open(path,'rb') as f:
            fast=run("bin/kun-front",src=f)
            f.seek(0)
            assert fast==run("bin/kun-front",src=f,env=reference),path
        for flags in ([],["-O","--checked"]):
            for target,env in [("fast",cache),("standard",reference)]:
                run('bin/kun','bytecode',*flags,'--force',path,tmp/target,env=env)
            assert (tmp/'fast').read_bytes()==(tmp/'standard').read_bytes(),(path,flags)
    for name in ["hello","maps","records"]:
        path=f"benchmarks/{name}.kun"
        for target,env in [("fast",cache),("standard",reference)]:
            run("bin/kun","build","--force","-O",path,tmp/target,env=env)
        assert (tmp/'fast').read_bytes()==(tmp/'standard').read_bytes(),name
    for source in ["fn main(){println(missing)}", "fn main(){let a:int=true}",
                   "fn main(){ let a = new Unknown(42) }", "fn main(){let x=[1,true]}",
                   "fn main(){ for x in 1..4 { println(x) }", 'fn main(){ println("鸡🐔"); println(oops) }']:
        file=tmp/'check.kun'
        file.write_text(source+'\n',encoding='utf8')
        errors=[]
        for env in (cache,reference):
            proc=subprocess.run(["bin/kun","check",file],capture_output=True,env=env,timeout=20)
            assert proc.returncode==65 and not proc.stdout and proc.stderr
            errors.append(proc.stderr)
        assert errors[0]==errors[1],errors
print("PASS: cold Kun frontend selection, advanced syntax, UTF-8 errors, checked and normal CVM, integrated and reference native builds.")

