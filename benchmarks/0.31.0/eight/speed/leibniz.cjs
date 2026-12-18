let sign=1,s=0
for(let i=0;i<@N@;i++){s+=sign/(i*2+1);sign=-sign}
console.log(s*4)
console.log(new BigUint64Array(new Float64Array([s*4]).buffer)[0].toString())
