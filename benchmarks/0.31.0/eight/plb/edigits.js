const n=+process.argv[2], a=new Int32Array(Math.ceil(n/8)+8);
a[0]=1;
for(let k=Math.floor(n/3)+200;k>0;k--) {
  let remain=0;
  for(let j=0;j<a.length;j++) {
    const x=remain*1e8+a[j];
    a[j]=Math.floor(x/k);
    remain=x%k;
  }
  a[0]++;
}
let out=''+a[0];
for(let i=1;out.length<n;i++)out+=(''+a[i]).padStart(8,'0');
console.log(out.slice(0,n));
