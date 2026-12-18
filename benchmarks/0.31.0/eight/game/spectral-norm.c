#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}

int main(void) {

double *u=calloc(@N@,sizeof(*u)); double *v=calloc(@N@,sizeof(*v)); double *w=calloc(@N@,sizeof(*w));
long i=0; long j=0; long t=0; double s=0.0; double a=0.0; double b=0.0;
while(i<@N@){u[i]=1.0;i=i+1;}
while(t<10){
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+u[j]*(1.0/(double)((i+j)*(i+j+1)/2+i+1));
   j=j+1;
  }
  w[i]=s;i=i+1;
 }
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+w[j]*(1.0/(double)((i+j)*(i+j+1)/2+j+1));
   j=j+1;
  }
  v[i]=s;i=i+1;
 }
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+v[j]*(1.0/(double)((i+j)*(i+j+1)/2+i+1));
   j=j+1;
  }
  w[i]=s;i=i+1;
 }
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+w[j]*(1.0/(double)((i+j)*(i+j+1)/2+j+1));
   j=j+1;
  }
  u[i]=s;i=i+1;
 }
 t=t+1;
}
i=0;
while(i<@N@){a=a+u[i]*v[i];b=b+v[i]*v[i];i=i+1;}
s=1.0;i=0;
while(i<10){s=(s+(a/b)/s)*0.5;i=i+1;}
printdec(s);
}
