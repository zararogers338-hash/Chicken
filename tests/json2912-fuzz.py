"""Compare P11 views and P12 quick, retained and combined JSON under mutations."""
from pathlib import Path
import ctypes as C, random, json, sys, tempfile, subprocess
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
import kfc_abi as K

cell=C.c_uint64
heap=(cell*K.HEAP_END)()
rng=random.Random(29121218)
with tempfile.TemporaryDirectory() as td:
    lib=Path(td)/'scan.so'
    subprocess.run(['cc','-fPIC','-shared','-O2','-std=c11','-Wall','-Wextra','-Werror',
                    root/'seed/json24.c',root/'seed/kfc_heap.c','-o',lib],check=True)
    engine=C.CDLL(str(lib))
    dispatch=engine.kun25_json
    dispatch.argtypes=[C.POINTER(cell),C.POINTER(cell),C.c_uint]
    alloc=engine.kun294_kfc
    alloc.argtypes=dispatch.argtypes

def inspect(blob,op):
    # Reset the active VM header, bitmap, frame and the small working region.
    C.memset(C.addressof(heap),0,(K.FIRST_BLOCK+8192)*8)
    heap[0]=K.FIRST_FRAME
    heap[K.FIRST_FRAME]=K.FRAME_BASE
    heap[K.FRONTIER]=heap[K.HIGH]=K.FIRST_BLOCK
    v=(cell*5)(len(blob),1,0,0)
    assert alloc(heap,v,K.ALLOC)
    p=v[0]
    heap[p+1:p+1+len(blob)]=blob
    if not dispatch(heap,v,op): return None
    d=v[0]
    n=15
    result=[n]
    # Inspect the first 16 positions, including ids past the original document end.
    # A detached record deliberately has no P11 node-count field.
    for i in range(n+1):
        for q,t,k in [(49,0,0),(49,2,0),(50,0,0),(51,1,97),(51,1,98),(53,0,0)]:
            v=(cell*5)(d,i,t,k,0)
            rc=dispatch(heap,v,q)
            if q!=53: result.append((rc,v[0]))
            elif rc==1:
                msg=heap[d+3]
                error=bytes(heap[msg+1:msg+1+heap[msg]]) if msg else b''
                result.append((rc,heap[d+1],heap[d+2],error))
            else: result.append(rc)
    return result

accepted=0
for i in range(3000):
    fields={'a':rng.randrange(-10**9,10**9),
            'b':rng.choice([None,False,'中\\\0\t1234567890123456','x'*(i%305),True]),
            'c':[i if i%5 else 1.23,'abc',None],'小鸡':{'a':i,'b':None}}
    blob=json.dumps(fields,ensure_ascii=bool(i&1),separators=(',',':')).encode()
    if i%3:
        j=rng.randrange(len(blob))
        blob=blob[:j]+bytes([rng.randrange(256)])+blob[j+1:]
    view=inspect(blob,52)
    accepted+=view is not None
    for op in (103,107,111):
        assert inspect(blob,op)==view,(i,op,blob)
assert 1000<=accepted<3000
print('PASS: 3000 seeded inputs, 4 JSON modes, %d parsed, %d declined, queried fields and integer errors agree.'%(accepted,3000-accepted))
