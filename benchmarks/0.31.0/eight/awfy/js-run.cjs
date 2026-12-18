'use strict';
// Wrap upstream modules without replacing their benchmark or its result check.
const fs=require('node:fs');
const name=process.argv[2], mod=require(process.env.REF+'/'+name.toLowerCase()+'.js');
const inst=mod.newInstance();
let result;
const verify=inst.verifyResult.bind(inst);
inst.verifyResult=function (r,n) {
  const ok=verify(r,n);
  if (!ok) throw Error('AWFY '+name+' failed');
  if(name==='NBody') result=Math.trunc(r*1e9);
  else if(name==='Havlak') result=r[0]*10000+r[1];
  else if(name==='Json') result=r.asObject().get('operations').asArray().size();
  else if(name==='Queens')result=inst.checksum;
  else result=Number(r);
  return true;
};
const packet=Buffer.alloc(3);
while(fs.readSync(0,packet,0,1,null) && packet[0]) {
  let pos=1;
  while(pos<3) { const k=fs.readSync(0,packet,pos,3-pos,null); if(!k)throw Error('short read');pos+=k; }
  const n=packet.readUInt16BE(1);
  let sum=0;
  for(let i=0;i<packet[0];i++) {
    result=undefined;
    const valid=inst.innerBenchmarkLoop(n);
    if(!valid) throw Error('AWFY verification failed '+name);
    sum+=(name==='DeltaBlue'?Number(valid):result);
  }
  fs.writeSync(1,String(sum)+'\n');
}
