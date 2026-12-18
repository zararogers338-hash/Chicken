"""Long-lived write barriers and old objects above an interior nursery."""
from pathlib import Path
import os
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KUN = ROOT / "bin/kun"
VM = ROOT / "seed/egg-system"
TICKETS = (1, 7, 18, 19, 27, 100, 55, 22, 198, 221, 224, 32)
HIGH = """
// Keep the old array above an otherwise unreferenced allocation. After
// a major sweep the only full-sized nursery fits in the lower hole.
fn make() -> strs {
    let gap = array(int, 475000)
    gap[474999] = 53
    let names = array(string, 512)
    if gap[474999] != 53 { exit(70) }
    return names
}

fn attach(names: strs, pos: int, value: int) {
    let b = array(byte, 2)
    b[0] = byte(value)
    b[1] = byte(value+1)
    names[pos] = freeze(b,2)
}

fn fill(names: strs, value: int) {
    attach(names,0,value)
    attach(names,128,value+2)
    attach(names,511,value+4)
}

fn churn() {
    let i = 0
    while i < 160 {
        let scratch = array(int, 5+i%7)
        if scratch[4] != 0 { exit(71) }
        scratch[4] = 9000 + i
        i = i+1
    }
}

fn inspect(names: strs) {
    println(names[0])
    println(names[128])
    println(names[511])
}

fn main() {
    let names = make()
    gcstep(16)
    kfc()
    churn() // Wait until a native periodic major can lend a gap.
    fill(names,65)
    churn()
    inspect(names)
    fill(names,81)
    churn()
    inspect(names)
    kfc()
    inspect(names)
}
"""


def oracle(t):
    # Model the last value in each of the 1,024 touched reference slots.
    slots = {}
    for value in range(t, 24576 + t, 16):
        j = (value - t) // 16
        slots[j*37 % 1024] = 256*(65 + value % 23) + 97 + value % 19
    assert len(slots) == 1024
    return sum(range(t, 24576+t)) + sum((i+1)*x for i,x in slots.items())


def run(*cmd, data=b"", flags=None):
    p = sp.run(cmd, input=data, cwd=tmp, env=dict(env, **(flags or {})),
               capture_output=True, timeout=60)
    assert p.returncode == 0, (cmd, p.returncode, p.stdout[:250], p.stderr[-650:])
    return p.stdout, p.stderr


def verify(name, source, data, expected):
    image = tmp / (name + ".cvm")
    run(KUN, "bytecode", source, image)
    assert run(VM, image, data=data) == (expected, b"")
    for traced in (False, True):
        app = tmp / (name + str(int(traced)))
        _, info = run(KUN, "build", "--b29", "--opt-stats", source, app,
                      flags={"KUN_KFC3": "1", "KUN_KFC3_TRACE": str(int(traced))})
        assert re.search(rb"\bkfc3_sites=[1-9]\d*\b", info), info
        out, trace = run(app, data=data)
        assert out == expected, (name, out[:250], expected[:250])
        if not traced:
            assert not trace, trace[:250]
    events = []
    for line in trace.decode("utf8").splitlines():
        assert line.startswith(("KFC3 major ", "KFC3 minor ")), line
        event = {k: int(n) for k,n in re.findall(r"(\w+)=(\d+)", line)}
        event["minor"] = line.startswith("KFC3 minor ")
        assert event["cycle"] == len(events)+1, line
        assert event["old"] + event["promoted"] == event["survivors"], line
        events.append(event)
    assert events, "no KFC3 trace"
    return events


def interior_edges(event):
    return (event["minor"] and event["interior"] == 1 and
            event["cross"] >= 3 and event["dirty"] >= 3 and
            event["fields"] >= event["cross"])


with tempfile.TemporaryDirectory(prefix="kun-cards-") as folder:
    tmp = Path(folder)
    env = {k:v for k,v in os.environ.items() if not k.startswith(("EGG_","CHICKEN_","KUN_"))}
    env.update(KUN_CACHE_DIR=str(tmp/"cache"), KUN_NATIVE_BACKEND="register")
    expected = "".join(f"{oracle(t)}\n" for t in TICKETS).encode()
    events = verify("long", ROOT/"benchmarks/preview8/mutations.kun",
                    bytes((*TICKETS, 255)), expected)
    # First cycle is a manual major. A periodic major must not force all
    # subsequent allocations onto the ordinary path. Exercise many restarts.
    restarts = [i for i in range(1,len(events)-1)
                if not events[i]["minor"] and events[i+1]["minor"]]
    assert len(restarts) >= 10, restarts
    assert any(interior_edges(e) for e in events), "no old-to-young edges in borrowed space"
    # Older builds would degrade to major-only collections after the first
    # 166 cycles under pressure. Verify sustained use in the last quarter.
    tail = events[len(events)*3//4:]
    assert sum(e["minor"] for e in tail) > len(tail)//2, "long-run minor collection lost"
    print(f"PASS: {len(TICKETS)} mutation batches, {len(restarts)} major-to-minor restarts, "
          "multi-card interior scans and VM/independent answer parity.")

    high = tmp/"upper.kun"
    high.write_text(HIGH, encoding="utf8")
    events = verify("upper", high, b"", b"AB\nCD\nEF\nQR\nST\nUV\nQR\nST\nUV\n")
    assert sum(interior_edges(e) for e in events) >= 2, events
    assert any(e["minor"] and e["interior"] and not e["dirty"]
               and not e["fields"] for e in events), events
    print("PASS: higher old array retains three younger strings across writes, "
          "minor and major cycles; clean cards skip pointer scanning.")


    # A full sweep triggered from the old allocator must leave the large
    # free run intact until its pending request has been satisfied.
    verify("pressure",ROOT/"tests/pressure298.kun",b"",b"1178\n")
    print("PASS: the pending 280,000-cell allocation has priority over a borrowed nursery.")
    for program in ("edge298","rollback298","small-card298"):
        out=tmp/program
        run("cc","-std=c11","-O2","-Wall","-Wextra","-Werror",
            ROOT/"tests"/(program+".c"),ROOT/"seed/kfc_heap.c",ROOT/"seed/json24.c","-o",out)
        result=run(out)[0].decode().strip()
        print(result if result.startswith("PASS:") else "PASS: "+result)

    # A high, live allocation coexists with a second large free run. Avoid
    # stranding young survivors in the middle of that one usable run.
    for name in ("large-gap298", "split-gap298"):
        path=ROOT/"tests"/(name+".kun")
        run(KUN,"bytecode",path,name+".cvm")
        run(KUN,"build","--b29",path,name,flags={"KUN_KFC3":"1"})
        for args in ((254,253,11,189),(20,122,21,220),(5,1,1,217),(12,7,6,255)):
            packet=bytes(args)
            ref=run(VM,name+".cvm",data=packet)
            assert run(tmp/name,data=packet)==ref
    print("PASS: large-object reservation under sustained nursery pressure and old-to-young replacements.")
