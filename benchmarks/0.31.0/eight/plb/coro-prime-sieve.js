// Cooperative generator pipeline. At most 128 filters per stage.
const goal=Number(process.argv[2]), stages=Math.ceil(goal/128), slots=new Uint32Array(stages+1);
let done=false;
function* stage(id){
  const filters=new Uint16Array(128);
  let used=0;
  while(!done){
    const x=slots[id];
    if(x&&!slots[id+1]){
      slots[id]=0;
      let i=0;
      while(i<used && x%filters[i])i++;
      if(i===used){
        if(used===128)slots[id+1]=x;
        else {
          filters[used++]=x;
          console.log(x);
          if(id*128+used===goal)done=true;
        }
      }
    }
    yield;
  }
}
let pipeline=Array.from({length:stages},(_,i)=>stage(i));
let x=2;
while(!done){
  if(!slots[0])slots[0]=x++;
  for(const it of pipeline)it.next();
}
