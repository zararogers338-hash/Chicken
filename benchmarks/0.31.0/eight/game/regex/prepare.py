#!/usr/bin/env python3
"""Generate repeatable inputs outside the timed region and check the shipped SHA-256."""
import hashlib,json,os,subprocess,tempfile
from pathlib import Path
root=Path(__file__).resolve().parent
target=Path(os.environ['DNA']).resolve()
target.mkdir(exist_ok=True,parents=True)
for n in (250000,2500000,5000000):
    src=(root.parent/'fasta.c').read_text().replace('@N@',str(n))
    path=target/f'{n}.fa'
    if not path.exists():
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/'generate'
            subprocess.run(['gcc','-O3','-x','c','-','-o',exe],input=src.encode(),check=True)
            with path.open('xb') as stream:subprocess.run([exe],stdout=stream,check=True)
    actual=hashlib.sha256(path.read_bytes()).hexdigest()
    want=json.loads((root/'raw'/f'{n}.oracle.json').read_text())['sha256']
    if actual!=want:raise SystemExit(f'FASTA input mismatch: {path}')
    print(n,actual)
