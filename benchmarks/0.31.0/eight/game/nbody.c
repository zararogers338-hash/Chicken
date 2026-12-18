#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}

int main(void) {
double *x=calloc(5,sizeof(*x)); double *y=calloc(5,sizeof(*y)); double *z=calloc(5,sizeof(*z)); double *vx=calloc(5,sizeof(*vx)); double *vy=calloc(5,sizeof(*vy)); double *vz=calloc(5,sizeof(*vz)); double *w=calloc(5,sizeof(*w)); double *r=calloc(25,sizeof(*r));
x[0]=0.0000000000000000;
y[0]=0.0000000000000000;
z[0]=0.0000000000000000;
vx[0]=0.0000000000000000;
vy[0]=0.0000000000000000;
vz[0]=0.0000000000000000;
w[0]=39.478417604357432;
x[1]=4.8414314424647209;
y[1]=-1.1603200440274284;
z[1]=-0.10362204447112311;
vx[1]=0.60632639299583202;
vy[1]=2.8119868449162602;
vz[1]=-0.025218361659887629;
w[1]=0.037693674870389493;
x[2]=8.3433667182445799;
y[2]=4.1247985641243048;
z[2]=-0.40352341711432138;
vx[2]=-1.0107743461787924;
vy[2]=1.8256623712304119;
vz[2]=0.0084157613765841535;
w[2]=0.011286326131968767;
x[3]=12.894369562139131;
y[3]=-15.111151401698631;
z[3]=-0.22330757889265573;
vx[3]=1.0827910064415354;
vy[3]=-0.86871301816960822;
vz[3]=-0.010832637401363636;
w[3]=0.0017237240570597112;
x[4]=15.379697114850917;
y[4]=-25.919314609987964;
z[4]=0.17925877295037118;
vx[4]=0.97909073224389798;
vy[4]=0.59469899864767617;
vz[4]=-0.034755955504078104;
w[4]=0.0020336868699246304;

long i=0; long j=0; long t=0;
double dx=0.0; double dy=0.0; double dz=0.0; double r2=0.0; double h=0.0; double m=0.0; double e=0.0;
i=1;
while (i<5){
 vx[0]=vx[0]-vx[i]*w[i]; vy[0]=vy[0]-vy[i]*w[i]; vz[0]=vz[0]-vz[i]*w[i]; i=i+1;
}
vx[0]=vx[0]/w[0]; vy[0]=vy[0]/w[0]; vz[0]=vz[0]/w[0];
i=0;
while(i<25){ r[i]=20.0; i=i+1; }
t=0;
while (t<2){
 e=0.0; i=0;
 while(i<5){
  e=e+0.5*w[i]*(vx[i]*vx[i]+vy[i]*vy[i]+vz[i]*vz[i]);
  j=i+1;
  while(j<5){
   dx=x[i]-x[j]; dy=y[i]-y[j]; dz=z[i]-z[j];
   r2=dx*dx+dy*dy+dz*dz;
   h=r[i*5+j];
   long a=0;
   while(a<12){h=0.5*(h+r2/h); a=a+1;}
   r[i*5+j]=h; e=e-w[i]*w[j]/h;
   j=j+1;
  }
  i=i+1;
 }
 printdec(e);
 if(t==0){
  long step=0;
  while(step<@N@){
   i=0;
   while(i<5){
    j=i+1;
    while(j<5){
     dx=x[i]-x[j]; dy=y[i]-y[j]; dz=z[i]-z[j];
     r2=dx*dx+dy*dy+dz*dz;
     h=r[i*5+j]; h=0.5*(h+r2/h);h=0.5*(h+r2/h);h=0.5*(h+r2/h);h=0.5*(h+r2/h);
     r[i*5+j]=h; m=0.01/(r2*h);
     vx[i]=vx[i]-dx*w[j]*m;vy[i]=vy[i]-dy*w[j]*m;vz[i]=vz[i]-dz*w[j]*m;
     vx[j]=vx[j]+dx*w[i]*m;vy[j]=vy[j]+dy*w[i]*m;vz[j]=vz[j]+dz*w[i]*m;
     j=j+1;
    }
    i=i+1;
   }
   i=0;
   while (i<5){x[i]=x[i]+0.01*vx[i];y[i]=y[i]+0.01*vy[i];z[i]=z[i]+0.01*vz[i];i=i+1;}
   step=step+1;
  }
 }
 t=t+1;
}
}
