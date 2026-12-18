"""KFC 2.0 layout for Feed, native code, and the optional C runtime.

All guest addresses are in cells unless a name ends with OFFSET. Run
python3 -I -B tools/kfc_abi.py --check to detect stale generated files.
"""
from hashlib import sha256

# The profile builder sets this in its private installation only. Never
# select an ABI at run time from environment variables or user source.
large_profile = False
ABI_VERSION = 2 if large_profile else 4
UNIT_MAGIC = 1262895923 if large_profile else 1262895925
CELL_BYTES = 8
VM_CELLS = 4194304 if large_profile else 34603008
EMPTY_STRING = 524288
FIRST_BLOCK = EMPTY_STRING + 1
HEAP_END = 3670016 if large_profile else 34078720
HEADER_CELLS = 6
LENGTH_OFFSET_IN_CELLS = HEADER_CELLS - 1
LENGTH_LIMIT = HEAP_END - FIRST_BLOCK - HEADER_CELLS
DEFAULT_STEP = 512
CH_MARKS = 54000
CH_ROOT_INDEX = 64000
BITMAP = HEAP_END
POWERS = 63300
BIN_HEAD = 63400
BIN_FIRST = BIN_HEAD + HEADER_CELLS
BIN_COARSE = BIN_HEAD + 60
COARSE_COUNT = 64
BIN_MAX_OFFSET_IN_CELLS = 2 * COARSE_COUNT
MAX_BIN = 64 + COARSE_COUNT - 1
ROOT_BASE = 66000
ROOT_LIMIT = 34000
ROOT_OVERFLOW = ROOT_LIMIT + 1
FRAME_BASE = ROOT_BASE + ROOT_LIMIT
FRAME_CELLS = 128
FIRST_FRAME = FRAME_BASE + FRAME_CELLS
LOCAL_MASK = 65
SHADOW = 66
MARK_LIMIT = EMPTY_STRING - SHADOW
FRAME_LIMIT = EMPTY_STRING - FRAME_CELLS
CALL_LIMIT = EMPTY_STRING - 5 * FRAME_CELLS

# Guest register numbers shared by the allocator and its guarded shortcuts.
FRONTIER = 2
BLOCKS = 25
CELLS = 26
PEAK = 27
SWEPT = 28
SINCE_GC = 29
HOLD = 30
ROOTS = 32
STEP = 33
HIGH = 40
FREE = 41
LAST_BIN = 42
BIT_POWER = 60
BIT_ADDRESS = 61

# Dispatch table entries are relative signed 32-bit displacements.
COLLECTION_OFFSET = 85 * 4
JSON_OFFSET = COLLECTION_OFFSET + 4
KFC_OFFSET = JSON_OFFSET + 4
ALLOC = 42
RESIZE = 43
SWEEP = 44


def offset(cell):
    return cell * CELL_BYTES


_VALUES = {key: value for key, value in globals().items() if key.isupper() and isinstance(value, int)}
# Private guest cells between the Chicken index and the shadow stack.
if not large_profile:
    CAPACITY, FIXED, TRACE_HEAP = 65520, 65521, 65522
    WIDE_OFFSET, COMPAT = 65523, 65524
    _VALUES.update(CAPACITY=CAPACITY, FIXED=FIXED, TRACE_HEAP=TRACE_HEAP,
                   WIDE_OFFSET=WIDE_OFFSET, COMPAT=COMPAT)
_DIGEST = sha256("".join(f"{key}={value}\n" for key, value in sorted(_VALUES.items())).encode()).hexdigest()
MARKER = f"KUN271_GC:KFC/{ABI_VERSION}/{_DIGEST}".encode("ascii")


# Extra names for existing registers, not a change to heap layout v1.
# The op-45 implementation has its own KUN296_JSON capability marker.
CH_LIVE = 53264
CYCLES = 34
AUTOS = 35
CH_POLL = 36
CH_MIN_POLL = 768
_VALUES.update(CH_LIVE=CH_LIVE, CYCLES=CYCLES, AUTOS=AUTOS, CH_POLL=CH_POLL,
               CH_MIN_POLL=CH_MIN_POLL)


# Optional collector commands use the existing KFC dispatch, not new bytecode
# or a different object layout. Old templates do not carry this capability.
CORE_CELLS = 4194304
WIDE_MARKER = b"KUN2916_WIDE_GUEST_V1"
GEN_MARKER = b"KFC298_CARDS_V2"
GEN_ALLOC, GEN_RESIZE, GEN_SWEEP = 61, 62, 63
GEN_TRACE = 256
# Optional pressure-safe entry and adaptive nursery, independently gated.
MOVE_MARKER = b"KFC299_PRESSURE_V1"
GEN_SAFE, GEN_ADAPT = 512, 1024
FEEDBACK_MARKER = b"KFC2910_FEEDBACK_V1"
GEN_FEEDBACK = 2048
PUBLIC_MARKER = b"KFC2911_PUBLIC_V1"
GEN_PUBLIC = 4096
POLICY_MARKER = b"KFC2912_ALLOCATION_V1"
GEN_POLICY = 8192
_VALUES.update(GEN_POLICY=GEN_POLICY)
_VALUES.update(GEN_PUBLIC=GEN_PUBLIC)
_VALUES.update(GEN_FEEDBACK=GEN_FEEDBACK)
NURSERY_MIN, NURSERY_MAX = 8192, 131072
_VALUES.update(GEN_SAFE=GEN_SAFE, GEN_ADAPT=GEN_ADAPT,
               NURSERY_MIN=NURSERY_MIN, NURSERY_MAX=NURSERY_MAX)
CARD_OFFSET = KFC_OFFSET + 4
NUMERIC_OFFSET = CARD_OFFSET+4+len(b"KUN25_CALLS")+len(MARKER)
NUMERIC_MARKER = b"KUN2913_NEST_V1"
IC_OFFSET = NUMERIC_OFFSET+4
OBSERVE_OFFSET = IC_OFFSET+4
TIER_MARKER = b"KUN2918_IC_V2"
CARD_SHIFT = 6  # One card holds 64 guest cells, or 512 bytes.
NURSERY_CELLS = 65536
_VALUES.update(CARD_OFFSET=CARD_OFFSET, CARD_SHIFT=CARD_SHIFT, NURSERY_CELLS=NURSERY_CELLS)
_VALUES.update(GEN_ALLOC=GEN_ALLOC, GEN_RESIZE=GEN_RESIZE,
               GEN_SWEEP=GEN_SWEEP, GEN_TRACE=GEN_TRACE)


def supported(runtime):
    """Previous runtimes lack the dedicated entry. Retain normal CHV1 calls."""
    return MARKER in runtime and (large_profile or WIDE_MARKER in runtime)


# Legacy HCL and its direct C test clients have the original 4 MiB
# address-space contract. Only production system runtimes use ABI 4.
_legacy = dict(ABI_VERSION=1, VM_CELLS=CORE_CELLS, UNIT_MAGIC=1262895922, HEAP_END=1048576,
               LENGTH_LIMIT=524281, BITMAP=55040, COARSE_COUNT=52,
               BIN_MAX_OFFSET_IN_CELLS=104, MAX_BIN=115)
def outputs(root):
    import re
    # V1 keeps the bitmap before the power table. V2 moves it entirely
    # above all allocatable cells. Never alias shadow roots or object data.
    size = HEAP_END - EMPTY_STRING
    bitmap_end = BITMAP + (size + 63)//64
    bitmap_ok = HEAP_END <= BITMAP and bitmap_end <= VM_CELLS
    # Four coarse bins per doubling up to 2^22; larger spans share bin 127.
    if not (bitmap_ok and CH_MARKS + 1025 <= POWERS and
            0 < size and HEAP_END <= VM_CELLS and size % 4096 == 0 and
            4*(min((size-1).bit_length(),22)-6) <= COARSE_COUNT <= 64 and
            POWERS + 64 <= BIN_HEAD and BIN_HEAD + MAX_BIN + 2*COARSE_COUNT < CH_ROOT_INDEX and
            CH_ROOT_INDEX + 1025 <= 65520 and 65524 < ROOT_BASE and
            FRAME_BASE < CALL_LIMIT < FRAME_LIMIT and BIT_ADDRESS < LOCAL_MASK):
        raise ValueError("overlapping KFC regions")
    note = "/* Generated by tools/kfc_abi.py --write. */\n"
    header = note + "#ifndef KFC_ABI_H\n#define KFC_ABI_H\n"
    for name, n in _VALUES.items():
        macro = name if name.startswith("KFC_") else "KFC_" + name
        if not large_profile and name in _legacy:
            header += f"#if defined(KUN_RUNTIME)\n#define {macro} {n}\n#else\n#define {macro} {_legacy[name]}\n#endif\n"
        else:
            header += f"#define {macro} {n}\n"
    yield root/"seed/kfc_abi.h", header + "#endif\n"
    asm = note
    for at, name in ((COLLECTION_OFFSET, "kun24_collection"), (JSON_OFFSET, "kun25_json"),
                     (KFC_OFFSET, "kun294_kfc"), (CARD_OFFSET, "kun298_cards")):
        asm += f'.if (. - dispatch) != {at}\n.error "wrong offset for {name}"\n.endif\nd {name}\n'
    asm += '.ascii "KUN25_CALLS"\n.ascii "' + MARKER.decode() + '"\n'
    asm += f'.if (. - dispatch) != {NUMERIC_OFFSET}\n.error "numeric dispatch offset"\n.endif\nd kun2913_run\n'
    asm += f'.if (. - dispatch) != {IC_OFFSET}\n.error "IC offset"\n.endif\nd kun2917_sites\nd kun2917_observe\n'
    yield root/"seed/kfc_abi.inc", asm
    # Feed still compiles via the original seed without Python. Only annotated
    # operands are generated, so unrelated literals and user comments survive.
    required = {
        "roots": {"ROOT_BASE", "ROOT_LIMIT", "LOCAL_MASK", "SHADOW", "ROOTS"},
        "heap": {"BITMAP", "POWERS", "BIN_HEAD", "FIRST_BLOCK", "HEAP_END"},
        "mark": {"CH_MARKS", "CH_ROOT_INDEX", "FIRST_FRAME", "MARK_LIMIT", "ROOT_BASE"},
    }
    feed = _VALUES if large_profile else {**_VALUES, **_legacy}
    for part, expected in required.items():
        path = root/f"view/kfc-{part}.feed"
        src = path.read_text(encoding="utf8")
        names = set()

        def render(match):
            name, opcode = match.groups()
            names.add(name)
            return f"# @kfc {name}\n{opcode} {feed[name]}"
        code, count = re.subn(r"^# @kfc (\w+)\n(LIT|LOAD|STORE) [0-9]+$", render, src, flags=re.M)
        if not expected <= names or count != src.count("# @kfc "):
            raise ValueError(f"invalid KFC annotations in {path}")
        yield path, code


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stale = []
    for path, data in list(outputs(Path(__file__).resolve().parents[1])):
        raw = data.encode()
        if path.exists() and path.read_bytes() == raw:
            continue
        if args.write:
            path.write_bytes(raw)
        else:
            stale.append(path.name)
    if stale:
        parser.error("run tools/kfc_abi.py --write to update " + ", ".join(stale))
