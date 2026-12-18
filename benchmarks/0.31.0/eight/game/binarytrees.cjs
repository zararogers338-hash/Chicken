function make(d){return d?{l:make(d-1),r:make(d-1)}:{l:null,r:null}}
function score(t){return t.l?1+score(t.l)+score(t.r):1}
function folded(d){return d<=11?score(make(d)):1+folded(d-1)+folded(d-1)}
let n=@N@;console.log(folded(n+1));let keep=make(11)
for(let d=4;d<=n;d+=2){let count=1<<(n-d+4),v=0;for(let i=0;i<count;i++)v+=folded(d);console.log(count);console.log(d);console.log(v)}
let total=score(keep);for(let i=1;i<(1<<(n-11));i++)total+=1+folded(11);console.log(total)
