from pathlib import Path
import os,sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from trial import *
def generate(n,path):
    src=(R/'game'/'fasta.c').read_text().replace('@N@',str(n))
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        (w/'in.c').write_text(src)
        sp.run(['gcc','-O3','in.c','-o','gen'],cwd=w,check=True)
        with path.open('wb') as out:sp.run([w/'gen'],stdout=out,check=True)
if __name__=='__main__':
    case=sys.argv[1]
    for value in sys.argv[2:]:
        n=int(value)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'in.fa'
            generate(n,path)
            desc='滚动编码，输出全部单碱基、双碱基和指定五个片段计数。省去通用哈希表构建。' if case=='knucleotide' else '从可定位文件分块逆读，输出完整换行和互补序列。'
            if case=='reverse-complement':
                # Native I/O adapter, no sequence processing.
                sp.run(['gcc','-shared','-fPIC','-O2',str(R/'game'/'offset.c'),'-o',str(Path(tmp)/'offset.so')],check=True)
                os.environ['SEEK8_PATH']=str(Path(tmp)/'offset.so')
            execute('game',case,str(n)+'_in',src=path,rounds=3,kind='adapted',note=desc,id=case+'-'+str(n),cpu=18 if case=='knucleotide' else 24)
