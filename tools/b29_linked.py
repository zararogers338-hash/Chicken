"""Recover trusted KFC helper calls after optimized CHO1 linkage.

Only called by the B-29 driver on compiled Kun projects. A label, exported
identifier, cache entry or unverified source annotation cannot grant a hint.
Recognize the final relocated machine-independent instructions instead.
"""
from hashlib import sha256
import os
import kfc_abi as K
import struct

from kun_arrays271 import index_helper
from kun_map25 import root_helper, RESET


HEADER = [(16, K.FRAME_BASE), (18, 0), (16, K.FIRST_BLOCK), (18, K.FRONTIER)]
ABI = (16, K.UNIT_MAGIC)
HALT = (37, 0)
# Shipped optimized Feed, including the full shadow-stack overflow path.
# One normalized digest for gc_enter .. gc_full (140 records), followed by
# either minimal bounds-only helpers or gc_collect .. gc_post (exclusive).
ROOTS = '8e4e9f76b5d18c479505b7808f9ee78e672ad310a8260398662142b11d01f913'
# A bounds-only unit eliminates kh_toggle between gc_valid and kh_bit.
BOUNDS_COUNT = 37
BOUNDS = 'af33f7d4557e40035db3386c34b02697c6668c143a76f775f64092de8c4d3c0c'
# gc_alloc/gc_sweep/gc_valid retain their offsets. The dynamic bitmap base
# and wide size-class saturation are covered by these complete digests.
COLLECT = {
    1380: (19, False, 'b060a1b7f45a9a57ee72256305bddf2f9aaaf2c679dbf3eec0432fb37fbe59fa'),
    1450: (89, True,  '0f859f375f9d80362c386637e9c3221c28dce355b482e860d1aeae3bfb5e396b'),
    1463: (102, False,'814309f463fb3cf939a487a65f4ca463b6a6a924ca3a6857d06d642143ca2cc3'),
    1533: (172, True, '0eb2bd16c6370f3a4d2b469eff577e87f44ec8566ff94fabc0733a440ec09cc2'),
}

# Relocated, audited 24 MiB profile. Never accept the other heap's helpers.
if K.large_profile:
    BOUNDS_COUNT = 35
    BOUNDS = 'edd5515627845386ff9d613b322dabb16354c19e38e7d3b2dfcfd64af14d1570'
    COLLECT = {
        838: (19, False, '6945c0d3e27ee734796829c6b2f89c1614125a2dddb6c2fb98f967260a767cff'),
        908: (89, True,  '820edd0edf458002dd426c3a073e15f967ed11c1951f68ecd660fad70909c825'),
        921: (102, False,'f7c9de7a675bb1a121488fdff93a93761190e2614aaaf5fd7507addebf3998e6'),
        991: (172, True, 'eee78802f5f638fb3bd334c5d03d550bfbb8acbe8aa157104959be8abdbbe827'),
    }


def digest(code, first, end):
    """Relativize only control destinations; retain all values and addresses."""
    h = sha256()
    for op, value in code[first:end]:
        if op in (28, 29, 30):
            if not first <= value <= end:
                return None
            value -= first
        h.update(struct.pack('<BI', op, value))
    return h.hexdigest()


def unit_hints(code, lo, hi, targets):
    # The generated entry stub follows the user functions. Library units
    # have no main, just HALT. Markers inside ordinary instructions do not
    # identify helpers.
    start = code[lo+4][1]
    if not lo+6 <= start < hi:
        return {}
    if code[start][0] == 30:
        if not lo+6 <= code[start][1] < start or code[start+1:start+3] != [(35,0), HALT]:
            return {}
        start += 3
    elif code[start] == HALT:
        start += 1
    else:
        return {}
    heap = start+140
    if heap+BOUNDS_COUNT >= hi or digest(code, start, heap) != ROOTS:
        return {}
    hints = {start:'gc_enter', start+11:'gc_reset', start+17:'gc_local',
             start+36:'gc_hold_heap'}
    if code[heap][0] == 30 and code[heap+1][0] == 30:
        end = code[heap+1][1]  # call gc_post
        variant = COLLECT.get(end-heap)
        if not variant or end >= hi or digest(code, heap, end) != variant[2]:
            return {}
        alloc = heap+variant[0]
        hints[alloc] = 'gc_alloc'
        hints[alloc+377] = 'gc_sweep'
        if variant[1]:
            hints[alloc-70] = 'gc_resize'
        valid = alloc+459
    elif digest(code, heap, heap+BOUNDS_COUNT) == BOUNDS:
        # A library may consume arrays without constructing any.
        valid, end = heap, heap+BOUNDS_COUNT
    else:
        return {}
    for pc in targets:
        # index_helper verifies all 40 instructions, jump edges and complete
        # gc_valid + kh_bit callees. The first call must point into THIS KFC.
        if (end <= pc <= hi-40 and code[pc+9] == (30, valid)
                and index_helper(code, pc)):
            hints[pc] = 'hcl_index'
    return {pc: name for pc,name in hints.items() if pc in targets}


def identify(code, runtime):
    if (os.getenv('KUN_B29_LINKED') == 'off' or os.getenv('KUN_GC_BACKEND') == 'reference'
            or not K.supported(runtime) or len(code) < 6 or code[-1] != HALT):
        return {}
    units = [i for i in range(len(code)-5)
             if code[i] == HEADER[0] and code[i:i+4] == HEADER
             and code[i+4][0] == 28 and code[i+5] == ABI]
    if not units or units[0] != 0 or len(units) > 128:
        return {}
    hints, external = {}, set()
    for lo,hi in zip(units, units[1:]+[len(code)]):
        if hi-lo < 7 or code[hi-1] != HALT:
            return {}
        targets = set()
        for op,pc in code[lo:hi]:
            if op in (7,8):
                return {}
            if op == 30:
                (targets if lo <= pc < hi else external).add(pc)
        hints.update(unit_hints(code, lo, hi, targets))
    # Only exported application functions may be called across units.
    if hints.keys() & external:
        return {}
    return hints


def trusted_array(e, start, end):
    # Array recognition also checks decoded helper bodies directly. Do not
    # grant that shortcut to an unrecognized unit just because another
    # module in the same application was a match.
    found = set()
    for op,pc in e.code[start:end]:
        if op != 30:
            continue
        if root_helper(e.code, pc):
            name = 'gc_hold_heap'
        elif e.code[pc:pc+len(RESET)] == RESET:
            name = 'gc_reset'
        elif index_helper(e.code, pc):
            name = 'hcl_index'
        else:
            continue  # Out-of-bounds diagnostic branch.
        if e.gc_hints.get(pc) != name:
            return False
        found.add(name)
    return {'gc_hold_heap', 'gc_reset', 'hcl_index'} <= found


def filter_arrays(e, plans):
    return {start:plan for start,plan in plans.items() if trusted_array(e,start,plan[0])}
