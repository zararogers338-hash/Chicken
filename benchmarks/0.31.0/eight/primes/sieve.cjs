function sieve(n){let a=new Float64Array(n/2);for(let p=3;p*p<n;p+=2)if(!a[p>>1])for(let j=p*p>>1;j<n/2;j+=p)a[j]=1;return a}
let start=Math.floor(performance.now()),passes=0,elapsed=0,a;
while(elapsed<5001){a=null;a=sieve(1000000);passes++;elapsed=Math.floor(performance.now())-start}
let count=1;for(let i=1;i<a.length;i++)count+=1-a[i]
console.log(passes);console.log(elapsed);console.log(count)
