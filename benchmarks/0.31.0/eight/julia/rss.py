#!/usr/bin/env python3
"""Single supplementary RSS pass. Never alters the original timing observations."""
from pathlib import Path
import os, math, subprocess as sp, json, tempfile, shutil
import run
BASE=Path(__file__).resolve().parent
KUN=os.environ.get("KUN") or shutil.which("kun")
NODE=os.environ.get("NODE") or shutil.which("node")
CPU=int(os.environ.get('CPU','10'))
def main():
    os.sched_setaffinity(0,{CPU})
    result=BASE/'results.json'
    rows=json.loads(result.read_text())
    data=[]
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        os.environ["KUN_CACHE_DIR"]=str(work/'cache')
        for row in rows:
            name=row['name']
            if hasattr(run,'CASES'):
                n=run.CASES[name][0]
                stdin=n.to_bytes({'matmul':2,'bedcov':4}.get(name,1),'big')
                if name=='sudoku':stdin+=bytes(map(int,''.join((BASE/'hard20.txt').read_text().split())))
                expected=json.loads((BASE/'oracle.json').read_text())[name]
            else:
                n=0
                stdin=run.SPEC[name][0]
                expected=json.loads((BASE/'raw'/(name+'.json')).read_text())['samples'][0]['answer']
            k=work/(name+'-k')
            c=work/(name+'-c')
            sp.run([KUN,'build','--b29',str(BASE/(name+'.kun')),str(k)],check=True,cwd=work,capture_output=True)
            sp.run(['gcc','-O3','-march=native','-ffp-contract=off',str(BASE/(name+'.c')),'-lm','-o',str(c)],check=True,cwd=work)
            for lang,entry in [('kun',[str(k)]),('v8',[NODE,str(BASE/(name+'.js'))]),('c',[str(c)])]:
                if n and lang!='kun':entry.append(str(n))
                usage=work/'usage'
                cmd=['/usr/bin/time','-o',str(usage),'-f','%M']+entry
                null=name=='print_to_file'
                proc=sp.run(cmd,cwd=work,input=stdin if n==0 or lang=='kun' or name!='nqueen' else b'',
                            stdout=sp.DEVNULL if null else sp.PIPE,stderr=sp.PIPE,check=True,timeout=300)
                if not null:
                    actual=list(map(float,proc.stdout.split()))
                    assert len(actual)==len(expected) and all(math.isclose(x,y,rel_tol=1e-12,abs_tol=1e-12) for x,y in zip(actual,expected))
                peak=int(usage.read_text())
                print(name,lang,peak,flush=True)
                data.append(dict(name=name,language=lang,peak_kib=peak,cpu=CPU,rc=proc.returncode))
                row[lang+'_kib']=peak
                row['rss_rounds']=1
    (BASE/'rss.json').write_text(json.dumps(data,indent=2)+'\n')
    result.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
