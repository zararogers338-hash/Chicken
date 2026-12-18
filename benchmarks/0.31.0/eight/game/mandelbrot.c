#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}
static void emit(unsigned char*b,long n){fwrite(b,1,n,stdout);}
void headpbm(){puts("P4\n@N@ @N@");}
int main(void) {

headpbm();
long y=0; long x=0; long k=0; long bits=0; long zc=0;
double ar=0.0; double ai=0.0; double zr=0.0; double zi=0.0; double rr=0.0; double ii=0.0;
unsigned char *line=calloc((long)((@N@+7)/8),sizeof(*line));
while(y<@N@){
 ai=2.0*(double)(y)/(double)(@N@)-1.0;
 x=0;bits=0;zc=0;
 while(x<@N@){
  ar=2.0*(double)(x)/(double)(@N@)-1.5;
  k=0;zr=0.0;zi=0.0;rr=0.0;ii=0.0;
  while(k<50 && rr+ii<=4.0){
   zi=2.0*zr*zi+ai;zr=rr-ii+ar;rr=zr*zr;ii=zi*zi;k=k+1;
  }
  bits=bits*2;
  if(rr+ii<=4.0){bits=bits+1;}
  x=x+1;
  if(x%8==0){line[zc]=(unsigned char)(bits);zc=zc+1;bits=0;}
 }
 if(x%8!=0){
  while(x%8!=0){bits=bits*2;x=x+1;}
  line[zc]=(unsigned char)(bits);zc=zc+1;
 }
 emit(line,zc);y=y+1;
}
}
