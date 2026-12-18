#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}
static long intake(unsigned char*b){return fread(b,1,60000,stdin);}

int main(void) {

unsigned char *buf=calloc(60000,sizeof(*buf)); long *mapx=calloc(256,sizeof(*mapx)); long *singles=calloc(4,sizeof(*singles)); long *pairs=calloc(16,sizeof(*pairs)); long *targets=calloc(5,sizeof(*targets));
mapx[97]=0;mapx[99]=1;mapx[103]=2;mapx[116]=3;
mapx[65]=0;mapx[67]=1;mapx[71]=2;mapx[84]=3;
long n=intake(buf); long i=0; long c=0; long rec=0; long head=0; long key=0;long used=0;
while(n>0){
 i=0;
 while(i<n){
  c=(long)(buf[i]);i=i+1;
  if(c==62){rec=rec+1;head=1;}
  if(c==10){head=0;}else if(rec==3 && head==0 && c!=13){
   c=mapx[c];
   used=used+1;
   key=(key*4+c)%(65536L*1048576);
   singles[c]=singles[c]+1;
   if(used>=2){pairs[key%16]=pairs[key%16]+1;}
   if(used>=3 && key%64==43){targets[0]=targets[0]+1;}
   if(used>=4 && key%256==172){targets[1]=targets[1]+1;}
   if(used>=6 && key%4096==2767){targets[2]=targets[2]+1;}
   if(used>=12 && key%16777216==11337487){targets[3]=targets[3]+1;}
   if(used>=18 && key%(65536L*1048576)==(46438L*1000000+350027)){targets[4]=targets[4]+1;}
  }
 }
 n=intake(buf);
}
printnum(used);
i=0;while(i<4){printnum(singles[i]);i=i+1;}
i=0;while(i<16){printnum(pairs[i]);i=i+1;}
i=0;while(i<5){printnum(targets[i]);i=i+1;}
}
