"""Reproducible CHV1 vs CHN3 differential checks, with no permanent outputs."""
import math
import random
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from kun_native import Emitter, assemble, package, read_program

VM = ROOT / "seed/egg-system"
RUNTIME = (ROOT / "seed/egg-app").read_bytes()
SEED = 240341
U64 = (1 << 64) - 1


def literal(n):
    n &= U64
    if n < 1 << 32:
        return [(16, n)]
    return [(16, n >> 32), (16, 65536), 23, (16, 65536), 23, (16, n & 0xffffffff), 21]


def bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def record(code):
    rows = [x if isinstance(x, tuple) else (x, 0) for x in code]
    return b"CHV1" + b"".join(struct.pack("<BI", *x) for x in rows)


def execute(*command):
    run = subprocess.run(command, input=b"Z", capture_output=True, timeout=5)
    return run.returncode, run.stdout, run.stderr


def check(work, name, code, status=0, expected=None):
    data = record(code)
    cvm, app = work / "program.cvm", work / "program"
    cvm.write_bytes(data)
    emitter = Emitter(read_program(data), {})
    body = assemble(emitter.compile())
    app.write_bytes(package(RUNTIME, data, body))
    app.chmod(0o700)
    vm, native = execute(VM, cvm), execute(app)
    assert vm[0] == status, (name, vm[0], vm[2][:250])
    if expected is not None:
        assert vm[1] == expected, (name, vm[1][:250], expected[:250])
    if vm != native:
        for k in range(3):
            if vm[k] != native[k]:
                assert k != 0, (name, "exit", vm[0], native[0], native[2][:250])
                p = next((i for i, (a, b) in enumerate(zip(vm[k], native[k])) if a != b),
                         min(len(vm[k]), len(native[k])))
                raise AssertionError((name, k, p, vm[k][p:p+96], native[k][p:p+96]))
    return emitter.stats


def arithmetic():
    rng = random.Random(SEED)
    code = []
    cases = [(a, b) for a in [0, 1, U64, 1 << 63, (1 << 63)-1, 1 << 32, (1 << 32)-1]
             for b in [1, 2, (1 << 32)-1, 1 << 63, U64]]
    for _ in range(40):
        cases.append((rng.getrandbits(64), rng.randrange(1, 1 << 64)))
    for a, b in cases:
        for op in [21, 22, 23, 24, 25, 26, 27, 61, 67]:
            code += literal(a) + literal(b) + [op, 36, (16, 10), 33]
    for _ in range(90):
        a, b = rng.randint(-(1 << 30), 1 << 30), rng.randint(-999, 999) or -1
        for op in [62, 63, 64, 65, 66, 67]:
            code += literal(a) + literal(b) + [op, 68, (16, 10), 33]
    # Exercise all six register slots, spills and restores, saved scratch
    # after a runtime call, and multiple segments of length above 192.
    for _ in range(45):
        for _ in range(12):
            code += literal(rng.getrandbits(64))
        for _ in range(11):
            code.append(rng.choice([21, 22, 23, 26, 27, 61, 67]))
        code += [34, (18, 89), (17, 89), 21, 36, (16, 10), 33]
    code += [(16, 0)] + [(16, 73), 21]*512 + [36, (37, 0)]
    return code


def floating():
    code = []
    for a in [0., -0., 1., -7., 12.75, math.ldexp(1., -1074), math.ldexp(1., 128)]:
        for b in [1., -2., 0.125, 3.25, math.ldexp(1., 33)]:
            for op in [69, 70, 71, 72, 73, 74]:
                # Print bit patterns, preserving sign of zero and subnormal bits.
                code += literal(bits(a)) + literal(bits(b)) + [op, 36, (16, 10), 33]
    for value in [-1, 0, 7, 1 << 53, (1 << 53)+1, -(1 << 63), (1 << 63)-1]:
        code += literal(value) + [76, 36, (16, 10), 33]
    return code + [(37, 0)]


def counter(limit):
    # Fill and unwind the separate native return stack.
    return [(30, 2), (37, 0), (17, 0), (16, 1), 21, 34, (18, 0), (16, limit),
            27, (29, 11), (30, 2), 31]


def promote(block_inner):
    code = [(16, 100000), (18, 0), (16, 4), (18, 100001), (16, 0), (18, 100002)]
    read1 = [(17, 0), (16, 1), 21, 19]
    read2 = [(17, 0), (16, 2), 21, 19]
    store1 = [(18, 1), (17, 0), (16, 1), 21, (17, 1), 20]
    store2 = [(18, 1), (17, 0), (16, 2), 21, (17, 1), 20]
    start = len(code)
    # while i < 999: total += i % 7; i += 1
    body = read2 + read1 + literal(7) + [66, 62] + store2 + read1 + literal(1) + [62] + store1
    code += read1 + literal(999) + [67, (29, start + 8 + len(body))] + body + [(28, start)]
    code += read2 + [68, (37, 0)]
    if block_inner:
        # Even an unreachable incoming edge makes the interior a legal PC.
        code.append((28, start+1))
    return code


def main():
    with tempfile.TemporaryDirectory(prefix="kun-register-check-") as directory:
        d = Path(directory)
        check(d, "integers", arithmetic())
        check(d, "binary64", floating())
        check(d, "return-limit", counter(65536))
        check(d, "return-overflow", counter(65537), 70)
        check(d, "return-underflow", [31], 70)
        check(d, "value-overflow", [(16, 1), (28, 0)], 70)
        check(d, "value-underflow", [(16, 2), 34, 35, 21], 70)
        check(d, "division-before-pop", [(16, 1), (16, 0), 65, 35, 35, (37, 0)], 70)
        check(d, "overflow-before-pop", literal(1 << 62) + [(16, 4), 64, 35, 35, (37, 0)], 70)
        check(d, "fdiv-before-pop", [(16, 0), (16, 0), 72, 35, 35, (37, 0)], 70)
        for op in [69, 70, 71, 72, 73, 74]:
            check(d, f"float-before-pop {op}", literal(bits(math.nan)) + [op, (37, 0)], 70)
            check(d, f"float-underflow {op}", literal(bits(1.0)) + [op, (37, 0)], 70)
        check(d, "heap-end", [(16, 4194303), (16, 42), 20, (16, 4194303), 19, 36, (37, 0)],
              expected=b"42")
        check(d, "heap-read-range", [(16, 4194304), 19], 70)
        check(d, "heap-write-range", [(16, 4194304), (16, 0), 20], 70)
        check(d, "VM-resume", [1, 1, 1, 7, 5, 9, 1, 10, 8, 9, 3, 32, 33, (37, 0)],
              expected=b"3Z")
        check(d, "branch-merge", [(16, 42), (16, 0), (29, 5), (16, 0), 21, 36, (37, 0)],
              expected=b"42")
        answer = str(sum(i % 7 for i in range(4, 999))).encode()
        for block_inner in [False, True]:
            stats = check(d, "loop-entries", promote(block_inner), expected=answer)
            assert stats["loops"] == int(not block_inner), stats
        for op, a, b in [
            (62, (1 << 63)-1, 1), (63, 1 << 63, 1), (64, 1 << 62, 4),
            (65, 1 << 63, -1), (66, 1 << 63, -1), (65, 1, 0), (66, -1, 0),
            (24, -1, 0), (25, 1, 0), (72, bits(1.), bits(-0.)),
            (71, bits(sys.float_info.max), bits(2.)),
            (73, bits(math.inf), bits(1.)), (74, bits(math.nan), bits(1.))
        ]:
            check(d, f"trap {op}", literal(a)+literal(b)+[op, (37, 0)], 70)
    print("PASS: CHN3 vs CHV1 mixed scalar arithmetic, register boundaries, promoted loops, VM resumes, heap/stack limits and fault parity.")


if __name__ == "__main__":
    main()
