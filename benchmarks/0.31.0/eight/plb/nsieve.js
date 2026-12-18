function sieve(n){
  const flags=new Int32Array(65536), primes=new Int32Array(10000);
  let count=0,np=0;
  for(let base=0;base<n;base+=65536) {
    const width=Math.min(n-base,65536);
    flags.fill(0);
    for(let q=0;q<np;q++){
      const p=primes[q];
      for(let j=(p-base%p)%p;j<width;j+=p)flags[j]=1;
    }
    for(let i=base?0:2;i<width;i++) if(!flags[i]){
      count++;
      if(!base&&i*i<n) {
        primes[np++]=i;
        for(let j=i*i;j<width;j+=i)flags[j]=1;
      }
    }
  }
  console.log(n,count);
}
let n=10000<<Number(process.argv[2]);
for(let i=0;i<3;i++,n/=2)sieve(n);
