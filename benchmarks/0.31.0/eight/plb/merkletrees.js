const d=Number(process.argv[2]),base=1048576;
function build(a,i) {
  if(i<a.length){a[i]=0;build(a,i*2);build(a,i*2+1);}
}
function create(n){
  let a=new Float64Array(2**n);
  build(a,1);
  return a;
}
function digest(a,i=1){
  if(i>=a.length)return 1;
  const l=digest(a,2*i),r=digest(a,2*i+1);
  a[i]=l*base+r;
  if(i===1)a[0]=l+r;
  return l+r;
}
function check(a,i,expected){
  if(i>=a.length)return expected===1;
  const l=Math.floor(a[i]/base),r=a[i]%base;
  return l+r===expected && check(a,i*2,l) && check(a,i*2+1,r);
}
function show(a){console.log(digest(a));console.log(check(a,1,a[0]));}
show(create(d+1));
const tree=create(d);
for(let level=4;level<=d;level+=2){
  let n=2**(d-level+4), total=0;
  for(let j=0;j<n;j++)total+=digest(create(level));
  console.log(n,total);
}
show(tree);
