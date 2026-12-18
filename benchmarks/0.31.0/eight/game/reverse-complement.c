#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}
static void emit(unsigned char*b,long n){fwrite(b,1,n,stdout);}
static long intake(unsigned char*b){return fread(b,1,60000,stdin);}
static void reposition(long f,long p){if(fseek(stdin,p,SEEK_SET))exit(74);}

int main(void) {
long fd=0;
unsigned char *buf=calloc(60000,sizeof(*buf));unsigned char *out=calloc(60000,sizeof(*out));unsigned char *codes=calloc(256,sizeof(*codes));unsigned char *headers=calloc(5000,sizeof(*headers));
codes[65]=(unsigned char)(84);codes[97]=(unsigned char)(84);
codes[67]=(unsigned char)(71);codes[99]=(unsigned char)(71);
codes[71]=(unsigned char)(67);codes[103]=(unsigned char)(67);
codes[84]=(unsigned char)(65);codes[116]=(unsigned char)(65);
codes[85]=(unsigned char)(65);codes[117]=(unsigned char)(65);
codes[77]=(unsigned char)(75);codes[109]=(unsigned char)(75);
codes[82]=(unsigned char)(89);codes[114]=(unsigned char)(89);
codes[87]=(unsigned char)(87);codes[119]=(unsigned char)(87);
codes[83]=(unsigned char)(83);codes[115]=(unsigned char)(83);
codes[89]=(unsigned char)(82);codes[121]=(unsigned char)(82);
codes[75]=(unsigned char)(77);codes[107]=(unsigned char)(77);
codes[86]=(unsigned char)(66);codes[118]=(unsigned char)(66);
codes[72]=(unsigned char)(68);codes[104]=(unsigned char)(68);
codes[68]=(unsigned char)(72);codes[100]=(unsigned char)(72);
codes[66]=(unsigned char)(86);codes[98]=(unsigned char)(86);
codes[78]=(unsigned char)(78);codes[110]=(unsigned char)(78);
long *begin=calloc(10,sizeof(*begin)); long *end=calloc(10,sizeof(*end)); long *hl=calloc(10,sizeof(*hl));
long size=intake(buf);long i=0;long line=0;long rec=0;long last=0;long head=0;long c=0;
while(size>0){
 i=0;
 while(i<size){
  c=(long)(buf[i]);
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
long k=1;long idx=0;long stop=0;long start=0;
while(k<=rec){
 i=0;while(i<hl[k]){out[idx]=headers[k*256+i];idx=idx+1;i=i+1;}
 stop=end[k];line=0;
 while(stop>begin[k]){
  start=stop-60000;if(start<begin[k]){start=begin[k];}
  reposition(fd,start);
  size=intake(buf);
  i=stop-start;
  while(i>0){
   i=i-1;c=(long)(buf[i]);
   if(c>32){
    out[idx]=codes[c];idx=idx+1;line=line+1;
    if(idx==60000){emit(out,idx);idx=0;}
    if(line==60){out[idx]=(unsigned char)(10);idx=idx+1;line=0;}
    if(idx==60000){emit(out,idx);idx=0;}
   }
  }
  stop=start;
 }
 if(line!=0){out[idx]=(unsigned char)(10);idx=idx+1;}
 if(idx>0){emit(out,idx);idx=0;}
 k=k+1;
}
}
