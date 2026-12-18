#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}
static void emit(unsigned char*b,long n){fwrite(b,1,n,stdout);}

int main(void) {

long *aa=calloc(28000,sizeof(*aa)); long *qt=calloc(28000,sizeof(*qt)); long *tt=calloc(28000,sizeof(*tt)); unsigned char *digs=calloc(@N@,sizeof(*digs));
long base=10000000;long lo=3;long hi=3;long k=1;long d=0;long n=0;long j=0;long a=0;long q=0;long t=0;
long ax=0;long qx=0;long tx=0;long carry=0;long below=0;long above=0;
tt[3]=1;aa[3]=3;qt[3]=1;
while(n<@N@){
 a=aa[hi]*base+aa[hi-1];
 t=tt[hi]*base+tt[hi-1];
 q=qt[hi]*base+qt[hi-1];
 d=(long)(a/t);
 below=0;above=0;
 if(d<10 && a>=d*(t+1) && a+q+2<(d+1)*t){above=1;}
 else if(d<10 && a+q<(d+1)*(t+1)){
  j=lo;carry=0;
  while(j<=hi){
   ax=aa[j]-d*tt[j]+carry;
   carry=(long)((ax+12*base)/base)-12;
   j=j+1;
  }
  if(carry<0){d=d-1;}
  j=lo;carry=0;
  while(j<=hi){
   ax=aa[j]+qt[j]-(d+1)*tt[j]+carry;
   carry=(long)((ax+12*base)/base)-12;
   j=j+1;
  }
  if(carry<0){above=1;}
 }
 if(above==1){
  digs[n]=(unsigned char)(48+d);n=n+1;
  j=lo;a=0;q=0;
  while(j<=hi){
   ax=(aa[j]-d*tt[j])*10+a; qx=qt[j]*10+q;
   a=(long)((ax+110*base)/base)-110;q=(long)(qx/base);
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
   a=(long)(ax/base);q=(long)(qx/base);t=(long)(tx/base);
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
