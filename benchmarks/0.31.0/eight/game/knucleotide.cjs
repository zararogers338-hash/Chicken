const src=require("node:fs");let pos=0;function intake(b){let n=src.readSync(0,b,0,60000,pos);pos+=n;return n}

function main() {

let buf=new Uint8Array(60000); let mapx=new Int32Array(256); let singles=new Int32Array(4); let pairs=new Int32Array(16); let targets=new Int32Array(5);
mapx[97]=0;mapx[99]=1;mapx[103]=2;mapx[116]=3;
mapx[65]=0;mapx[67]=1;mapx[71]=2;mapx[84]=3;
let n=intake(buf); let i=0; let c=0; let rec=0; let head=0; let key=0;let used=0;
while(n>0){
 i=0;
 while(i<n){
  c=Math.trunc(buf[i]);i=i+1;
  if(c==62){rec=rec+1;head=1;}
  if(c==10){head=0;}else if(rec==3 && head==0 && c!=13){
   c=mapx[c];
   used=used+1;
   key=(key*4+c)%(65536*1048576);
   singles[c]=singles[c]+1;
   if(used>=2){pairs[key%16]=pairs[key%16]+1;}
   if(used>=3 && key%64==43){targets[0]=targets[0]+1;}
   if(used>=4 && key%256==172){targets[1]=targets[1]+1;}
   if(used>=6 && key%4096==2767){targets[2]=targets[2]+1;}
   if(used>=12 && key%16777216==11337487){targets[3]=targets[3]+1;}
   if(used>=18 && key%(65536*1048576)==(46438*1000000+350027)){targets[4]=targets[4]+1;}
  }
 }
 n=intake(buf);
}
console.log(used);
i=0;while(i<4){console.log(singles[i]);i=i+1;}
i=0;while(i<16){console.log(pairs[i]);i=i+1;}
i=0;while(i<5){console.log(targets[i]);i=i+1;}
}
main()
