from pathlib import Path
def declarations(k):
    output=[]
    for i in range(12):
        t=f'tree{i}'
        p=f'tree{i-1}'
        args='1' if i==0 else f'make{i-1}(),make{i-1}()'
        fields='tag: int' if i==0 else f'left:{p}\n right:{p}'
        score='a.tag' if i==0 else f'1+score{i-1}(a.left)+score{i-1}(a.right)'
        output.append(f'struct {t} {{ {fields} }}\nfn make{i}()->{t} {{return new {t}({args})}}\nfn score{i}(a:{t})->int {{return {score}}}')
    output.append('struct joinnode {l:int\n r:int}\nfn folded(d:int)->int {')
    output.extend(f' if d=={i} {{return score{i}(make{i}())}}' for i in range(12))
    output.append(' let a=new joinnode(folded(d-1),folded(d-1))\n return 1+a.l+a.r\n}')
    import re
    s='\n'.join(output)
    return '\n'.join(re.findall(r'struct [^}]+}',s))+'\n'+re.sub(r'struct [^}]+}','',s)
kun=declarations(11)+"""
fn main(){
 let n=@N@
 println(folded(n+1))
 let d=4
 let keep=make11()
 let i=0
 let v=0
 let count=0
 while d<=n {
    i=0
    count=1
    while i<n-d+4 {count=count*2;i=i+1;}
    v=0
    i=0
    while i<count {v=v+folded(d);i=i+1;}
    println(count)
    println(d)
    println(v)
    d=d+2
 }
 let total=score11(keep)
 println(total)
}
"""
c="""#include <stdio.h>
#include <stdlib.h>
typedef struct Node{struct Node *l,*r;} Node;
Node *make(int d){Node *p=malloc(sizeof(*p));p->l=d?make(d-1):0;p->r=d?make(d-1):0;return p;}
long score(Node *p){long n=1;if(p->l)n+=score(p->l)+score(p->r);free(p);return n;}
long folded(int d){if(d<=11)return score(make(d));long l=folded(d-1),r=folded(d-1);return 1+l+r;}
int main(){int n=@N@;printf("%ld\\n",folded(n+1));Node *keep=make(11);for(int d=4;d<=n;d+=2){long count=1L<<(n-d+4),v=0;for(long i=0;i<count;i++)v+=folded(d);printf("%ld\\n%d\\n%ld\\n",count,d,v);}printf("%ld\\n",score(keep));}
"""
js="""function make(d){return d?{l:make(d-1),r:make(d-1)}:{l:null,r:null}}
function score(t){return t.l?1+score(t.l)+score(t.r):1}
function folded(d){return d<=11?score(make(d)):1+folded(d-1)+folded(d-1)}
let n=@N@;console.log(folded(n+1));let keep=make(11)
for(let d=4;d<=n;d+=2){let count=1<<(n-d+4),v=0;for(let i=0;i<count;i++)v+=folded(d);console.log(count);console.log(d);console.log(v)}
console.log(score(keep))
"""
for ext,s in zip(['kun','c','cjs'],[kun,c,js]):
    # Hold one complete subtree throughout, then materialize its siblings.
    if ext=='kun':s=s.replace(' println(total)',' i=11\n v=1\n while i<n {v=v*2;i=i+1;}\n i=1\n while i<v {total=total+1+folded(11);i=i+1;}\n println(total)')
    elif ext=='c':s=s.replace('printf("%ld\\n",score(keep));','long total=score(keep);for(int i=1;i<(1<<(n-11));i++)total+=1+folded(11);printf("%ld\\n",total);')
    else:s=s.replace('console.log(score(keep))','let total=score(keep);for(let i=1;i<(1<<(n-11));i++)total+=1+folded(11);console.log(total)')
    Path(__file__).with_name('binarytrees.'+ext).write_text(s)
