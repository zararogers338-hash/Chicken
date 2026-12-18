#!/usr/bin/env python3
"""Reproduce the Preview 14 per-task affinity split using the original runner."""
from pathlib import Path
import os,sys,json,subprocess as sp,concurrent.futures as cf
BASE=Path(__file__).resolve().parent
SUDOKU=int(os.environ.get('SUDOKU_CPU','10'))
OTHER=int(os.environ.get('PLB2_CPU','22'))

def measure(cpu,tasks):
    env=dict(os.environ,CPU=str(cpu),TMPDIR=os.environ.get("TMPDIR",str(BASE)),PYTHONDONTWRITEBYTECODE='1')
    snippet=f'import run; jobs={tasks!r}; [run.run(task,lang,run.CASES[task][0]) for task in jobs for lang in run.LANGS]'
    with (BASE/f'cpu{cpu}.log').open('w') as log:
        def launch(*cmd):
            sp.run(cmd,env=env,cwd=BASE,stdout=log,stderr=sp.STDOUT,check=True)
        launch('date')
        launch(sys.executable,'-B','-c',snippet)
        launch('date')
        # Independent RSS measurement, one extra process per language/task.
        # The shipped reference outputs are available before the timing ends.
        if cpu==OTHER:
            launch('date')
            launch(sys.executable,'-B','rss.py')
            launch('date')

def summarize():
    env=dict(os.environ,CPU=str(OTHER),TMPDIR=os.environ.get("TMPDIR",str(BASE)),PYTHONDONTWRITEBYTECODE='1')
    subprocess_result=sp.run([sys.executable,'-B','run.py','--check-only'],env=env,cwd=BASE,
                             check=True,capture_output=True,text=True)
    output=BASE/'results.json'
    rows=json.loads(output.read_text())
    usage=json.loads((BASE/'rss.json').read_text())
    assert len(usage)==3*len(rows) and all(x['cpu']==OTHER for x in usage)
    for row in rows:
        row['cpu']=SUDOKU if row['name']=='sudoku' else OTHER
        row['rss_cpu']=OTHER
        row['rss_rounds']=1
        for lang in ('kun','v8','c'):
            entries=[x for x in usage if x['name']==row['name'] and x['language']==lang]
            assert len(entries)==1 and entries[0]['rc']==0 and entries[0]['peak_kib']>0
            row[lang+'_kib']=entries[0]['peak_kib']
    output.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n')
    (BASE/'measure.log').write_text(subprocess_result.stdout)
    print('Verified 36 timed outputs and 12 separate RSS runs.')

if __name__=='__main__':
    if SUDOKU==OTHER:raise SystemExit('Choose separate cores, or run run.py followed by rss.py sequentially.')
    if len(sys.argv)==1:
        (BASE/'raw.jsonl').write_text('')
        with cf.ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(measure,SUDOKU,['sudoku']),pool.submit(measure,OTHER,['nqueen','matmul','bedcov'])]
            for job in jobs:job.result()
    elif sys.argv[1:]!=['--summarize']:raise SystemExit('usage: python3 -B retest.py [--summarize]')
    summarize()
