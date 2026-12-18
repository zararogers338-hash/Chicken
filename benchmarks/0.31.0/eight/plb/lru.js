const capacity=+process.argv[2],n=+process.argv[3],m=capacity*10;
const prev=new Int32Array(m+1), next=new Int32Array(m+1), used=new Int32Array(m+1);
function touch(key,insert) {
  if(!used[key]&&!insert)return 0;
  let drop=key;
  if(!used[key]) {
    if(used[0]<capacity){used[0]++;drop=0;}
    else {drop=next[0];used[drop]=0;}
  }
  if(drop){next[prev[drop]]=next[drop];prev[next[drop]]=prev[drop];}
  used[key]=1;
  prev[key]=prev[0];next[prev[0]]=key;next[key]=0;prev[0]=key;
  return 1;
}
let a=0,b=1,hits=0;
for(let i=0;i<n;i++){
  a=(Math.imul(1103515245,a)+12345)&0x7fffffff;
  b=(Math.imul(1103515245,b)+12345)&0x7fffffff;
  touch(a%m+1,true);
  hits+=touch(b%m+1,false);
}
console.log(hits);console.log(n-hits);
