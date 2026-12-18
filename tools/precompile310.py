"""Optional deterministic checked-hash accelerators for the extended driver.

Only project-owned compiler modules. No user programs or machine paths.
A source hash or interpreter mismatch causes ordinary source loading.
"""
import pathlib, py_compile, sys, importlib.util, hashlib, argparse
root=pathlib.Path(__file__).resolve().parent
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--check',action='store_true')
    args=ap.parse_args()
    files=sorted(set(root.glob('b29_*.py'))|{root/n for n in (
        'kun_opt.py','kun_ir.py','kun_equiv.py','kun_map25.py','kun_sroa.py',
        'kun_arrays271.py','kun_count271.py','kun_gc271.py','kfc_abi.py',
        'kun_async.py','kun_expand.py','kun_pass_ipc.py','kun_native.py')})
    count=0
    for f in files:
        if not f.is_file():continue
        c=pathlib.Path(importlib.util.cache_from_source(str(f)))
        if not args.check:
            py_compile.compile(str(f),cfile=str(c),dfile='tools/'+f.name,
                doraise=True,invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
        data=c.read_bytes()
        if (data[:4]!=importlib.util.MAGIC_NUMBER or int.from_bytes(data[4:8],'little')!=3 or
                data[8:16]!=importlib.util.source_hash(f.read_bytes())):
            raise SystemExit('Stale accelerator: '+f.name)
        count+=1
    print('Checked',count,'source-hash imports for',sys.implementation.cache_tag)
if __name__=='__main__': main()
