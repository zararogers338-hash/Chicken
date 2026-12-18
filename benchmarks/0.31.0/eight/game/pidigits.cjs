const write=require('node:fs').writeSync;function emit(b,n){let i=0;while(i<n)i+=write(1,b,i,n-i)}

function main() {

let aa=new Int32Array(28000); let qt=new Int32Array(28000); let tt=new Int32Array(28000); let digs=new Uint8Array(@N@);
let base=10000000;let lo=3;let hi=3;let k=1;let d=0;let n=0;let j=0;let a=0;let q=0;let t=0;
let ax=0;let qx=0;let tx=0;let carry=0;let below=0;let above=0;
tt[3]=1;aa[3]=3;qt[3]=1;
while(n<@N@){
 a=aa[hi]*base+aa[hi-1];
 t=tt[hi]*base+tt[hi-1];
 q=qt[hi]*base+qt[hi-1];
 d=Math.trunc(a/t);
 below=0;above=0;
 if(d<10 && a>=d*(t+1) && a+q+2<(d+1)*t){above=1;}
 else if(d<10 && a+q<(d+1)*(t+1)){
  j=lo;carry=0;
  while(j<=hi){
   ax=aa[j]-d*tt[j]+carry;
   carry=Math.trunc((ax+12*base)/base)-12;
   j=j+1;
  }
  if(carry<0){d=d-1;}
  j=lo;carry=0;
  while(j<=hi){
   ax=aa[j]+qt[j]-(d+1)*tt[j]+carry;
   carry=Math.trunc((ax+12*base)/base)-12;
   j=j+1;
  }
  if(carry<0){above=1;}
 }
 if(above==1){
  digs[n]=Number(48+d);n=n+1;
  j=lo;a=0;q=0;
  while(j<=hi){
   ax=(aa[j]-d*tt[j])*10+a; qx=qt[j]*10+q;
   a=Math.trunc((ax+110*base)/base)-110;q=Math.trunc(qx/base);
   aa[j]=ax-a*base;qt[j]=qx-q*base;
   j=j+1;
  }
  aa[j]=a;qt[j]=q;
  if(a>0 || q>0){hi=hi+1;}
 }else{
  j=lo;a=0;q=0;t=0;
  while(j<=hi){
   ax=aa[j]*(k*2+1)+qt[j]*(k-1)+a;
   qx=qt[j]*k+q;
   tx=tt[j]*(k*2+1)+t;
   a=Math.trunc(ax/base);q=Math.trunc(qx/base);t=Math.trunc(tx/base);
   aa[j]=ax-a*base;qt[j]=qx-q*base;tt[j]=tx-t*base;
   j=j+1;
  }
  aa[j]=a;qt[j]=q;tt[j]=t;
  if(t>0 || a>0 || q>0){hi=hi+1;}
  k=k+1;
 }
}
emit(digs,n);
}
main()
