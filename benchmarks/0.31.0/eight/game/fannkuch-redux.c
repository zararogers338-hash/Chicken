#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}

int main(void) {

long n=@N@;
long *a=calloc(@N@,sizeof(*a)); long *b=calloc(@N@,sizeof(*b)); long *count=calloc(@N@,sizeof(*count));
long i=0; long p=0; long f=0; long flips=0; long peak=0; long check=0; long r=n;
long k=0; long v=0; long j=0;
while(i<n){a[i]=i;i=i+1;}
while (r<n+1){
 while(r>1){count[r-1]=r;r=r-1;}
 if(a[0]!=0){
  i=0;while(i<n){b[i]=a[i];i=i+1;}
  flips=0; k=b[0];
  while(k>0){
   i=0;j=k;
   while(i<j){v=b[i];b[i]=b[j];b[j]=v;i=i+1;j=j-1;}
   flips=flips+1;k=b[0];
  }
  if(flips>peak){peak=flips;}
  if(p%2==0){check=check+flips;}else{check=check-flips;}
 }
 p=p+1;
 f=0;
 while(f==0 && r<n){
  v=a[0];j=0;
  while(j<r){a[j]=a[j+1];j=j+1;}
  a[r]=v;
  count[r]=count[r]-1;
  if(count[r]>0){f=1;}else{r=r+1;}
 }
 if(r==n){r=n+1;}
}
printnum(check);printnum(peak);printnum(p);
}
