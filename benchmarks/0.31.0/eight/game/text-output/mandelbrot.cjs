const write=require('node:fs').writeSync;function emit(b,n){let i=0;while(i<n)i+=write(1,b,i,n-i)}
function headpbm(){write(1,"P4\n@N@ @N@\n")}
function main() {

headpbm();
let y=0; let x=0; let k=0; let bits=0; let zc=0;
let ar=0.0; let ai=0.0; let zr=0.0; let zi=0.0; let rr=0.0; let ii=0.0;
let line=new Uint8Array(Math.trunc((@N@+7)/8));
while(y<@N@){
 ai=2.0*Number(y)/Number(@N@)-1.0;
 x=0;bits=0;zc=0;
 while(x<@N@){
  ar=2.0*Number(x)/Number(@N@)-1.5;
  k=0;zr=0.0;zi=0.0;rr=0.0;ii=0.0;
  while(k<50 && rr+ii<=4.0){
   zi=2.0*zr*zi+ai;zr=rr-ii+ar;rr=zr*zr;ii=zi*zi;k=k+1;
  }
  bits=bits*2;
  if(rr+ii<=4.0){bits=bits+1;}
  x=x+1;
  if(x%8==0){line[zc]=Number(bits);zc=zc+1;bits=0;}
 }
 if(x%8!=0){
  while(x%8!=0){bits=bits*2;x=x+1;}
  line[zc]=Number(bits);zc=zc+1;
 }
 emit(line,zc);y=y+1;
}
}
main()
