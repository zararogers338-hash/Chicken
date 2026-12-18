const write=require('node:fs').writeSync;function emit(b,n){let i=0;while(i<n)i+=write(1,b,i,n-i)}
const src=require("node:fs");let pos=0;function intake(b){let n=src.readSync(0,b,0,60000,pos);pos+=n;return n}
function reposition(f,p){pos=p}

function main() {
let fd=0;
let buf=new Uint8Array(60000);let out=new Uint8Array(60000);let codes=new Uint8Array(256);let headers=new Uint8Array(5000);
codes[65]=Number(84);codes[97]=Number(84);
codes[67]=Number(71);codes[99]=Number(71);
codes[71]=Number(67);codes[103]=Number(67);
codes[84]=Number(65);codes[116]=Number(65);
codes[85]=Number(65);codes[117]=Number(65);
codes[77]=Number(75);codes[109]=Number(75);
codes[82]=Number(89);codes[114]=Number(89);
codes[87]=Number(87);codes[119]=Number(87);
codes[83]=Number(83);codes[115]=Number(83);
codes[89]=Number(82);codes[121]=Number(82);
codes[75]=Number(77);codes[107]=Number(77);
codes[86]=Number(66);codes[118]=Number(66);
codes[72]=Number(68);codes[104]=Number(68);
codes[68]=Number(72);codes[100]=Number(72);
codes[66]=Number(86);codes[98]=Number(86);
codes[78]=Number(78);codes[110]=Number(78);
let begin=new Int32Array(10); let end=new Int32Array(10); let hl=new Int32Array(10);
let size=intake(buf);let i=0;let line=0;let rec=0;let last=0;let head=0;let c=0;
while(size>0){
 i=0;
 while(i<size){
  c=Math.trunc(buf[i]);
  if(c==62){end[rec]=last+i; rec=rec+1;head=1;}
  if(head==1){
   headers[rec*256+hl[rec]]=buf[i];hl[rec]=hl[rec]+1;
   if(c==10){begin[rec]=last+i+1;head=0;}
  }
  i=i+1;
 }
 last=last+size;size=intake(buf);
}
end[rec]=last;
let k=1;let idx=0;let stop=0;let start=0;
while(k<=rec){
 i=0;while(i<hl[k]){out[idx]=headers[k*256+i];idx=idx+1;i=i+1;}
 stop=end[k];line=0;
 while(stop>begin[k]){
  start=stop-60000;if(start<begin[k]){start=begin[k];}
  reposition(fd,start);
  size=intake(buf);
  i=stop-start;
  while(i>0){
   i=i-1;c=Math.trunc(buf[i]);
   if(c>32){
    out[idx]=codes[c];idx=idx+1;line=line+1;
    if(idx==60000){emit(out,idx);idx=0;}
    if(line==60){out[idx]=Number(10);idx=idx+1;line=0;}
    if(idx==60000){emit(out,idx);idx=0;}
   }
  }
  stop=start;
 }
 if(line!=0){out[idx]=Number(10);idx=idx+1;}
 if(idx>0){emit(out,idx);idx=0;}
 k=k+1;
}
}
main()
