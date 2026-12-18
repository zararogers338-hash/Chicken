#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}

int main(void) {

unsigned char *input=calloc(131072,sizeof(*input)); unsigned char *enc=calloc(174764,sizeof(*enc)); unsigned char *back=calloc(131072,sizeof(*back)); long *tab=calloc(64,sizeof(*tab)); long *rev=calloc(128,sizeof(*rev));
long i=0;long t=0;long j=0;long a=0;long b=0;long c=0; long sum=0;
while(i<64){
 if(i<26){tab[i]=i+65;}else if(i<52){tab[i]=i+71;}else if(i<62){tab[i]=i-4;}else if(i==62){tab[i]=43;}else{tab[i]=47;}
 rev[tab[i]]=i;i=i+1;
}
i=0;while(i<131072){input[i]=(unsigned char)(97);i=i+1;}
while(t<@N@){
free(enc);free(back);enc=calloc(174764,1);back=calloc(131072,1);
 i=0;j=0;
 while(i<131070){
  a=(long)(input[i]);b=(long)(input[i+1]);c=(long)(input[i+2]);
  enc[j]=(unsigned char)(tab[(long)(a/4)]);enc[j+1]=(unsigned char)(tab[(a%4)*16+(long)(b/16)]);enc[j+2]=(unsigned char)(tab[(b%16)*4+(long)(c/64)]);enc[j+3]=(unsigned char)(tab[c%64]);
  i=i+3;j=j+4;
 }
 a=(long)(input[i]);b=(long)(input[i+1]);
 enc[j]=(unsigned char)(tab[(long)(a/4)]);enc[j+1]=(unsigned char)(tab[(a%4)*16+(long)(b/16)]);enc[j+2]=(unsigned char)(tab[(b%16)*4]);enc[j+3]=(unsigned char)(61);
 sum=sum+(long)(enc[t%174764]);
 j=0;i=0;
 while(j<174760){
  a=rev[(long)(enc[j])];b=rev[(long)(enc[j+1])];c=rev[(long)(enc[j+2])];
  back[i]=(unsigned char)(a*4+(long)(b/16)); back[i+1]=(unsigned char)((b%16)*16+(long)(c/4));back[i+2]=(unsigned char)((c%4)*64+rev[(long)(enc[j+3])]);
  i=i+3;j=j+4;
 }
 a=rev[(long)(enc[j])];b=rev[(long)(enc[j+1])];c=rev[(long)(enc[j+2])];
 back[i]=(unsigned char)(a*4+(long)(b/16));back[i+1]=(unsigned char)((b%16)*16+(long)(c/4));
 sum=sum+(long)(back[t%131072]); t=t+1;
}
i=0;
while(i<131072){if(back[i]!=input[i]){printnum(-1);}i=i+1;}
printnum(sum);printnum(174764*t);printnum(131072*t);
}
