/* Independent C comparators for the AWFY workload parameters.
 * These run in their own process. No C file is linked to the Kun programs. */
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

static inline void expose(void *p) {
    __asm__ volatile("" : : "r"(p) : "memory");
}
static unsigned next16(unsigned *p) {
    return *p = (*p*1309 + 13849) & 65535;
}
static int bounce(int n) {
    (void)n;
    int x[100],y[100],dx[100],dy[100],count=0;
    unsigned seed=74755;
    for(int i=0;i<100;i++) {
        x[i]=next16(&seed)%500;
        y[i]=next16(&seed)%500;
        dx[i]=(int)(next16(&seed)%300)-150;
        dy[i]=(int)(next16(&seed)%300)-150;
    }
    for(int f=0;f<50;f++)for(int i=0;i<100;i++){
        int hit=0;
        x[i]+=dx[i];y[i]+=dy[i];
        if(x[i]>500){x[i]=500;dx[i]=-dx[i];hit=1;}
        if(x[i]<0){x[i]=0;dx[i]=-dx[i];hit=1;}
        if(y[i]>500){y[i]=500;dy[i]=-dy[i];hit=1;}
        if(y[i]<0){y[i]=0;dy[i]=-dy[i];hit=1;}
        count+=hit;
    }
    return count;
}
static int sieve(int n) {
    (void)n;
    bool a[5000];
    memset(a,1,sizeof(a));
    int hits=0;
    for(int i=2;i<=5000;i++)if(a[i-1]){
        hits++;
        for(int j=i+i;j<=5000;j+=i) a[j-1]=false;
    }
    return hits;
}
static inline void swap(int *a,int *b){int t=*a;*a=*b;*b=t;}
static void perm(int *a,int n,int *calls,int *sum) {
    ++*calls;
    if(n==1){*sum=(*sum*31+a[0])%65536;return;}
    perm(a,n-1,calls,sum);
    for(int k=n-2;k>=0;k--){
        swap(a+n-1,a+k);
        perm(a,n-1,calls,sum);
        swap(a+n-1,a+k);
    }
}
static int permute(int n) {
    (void)n;
    int a[7]={0,1,2,3,4,5,6},calls=0,sum=0;
    perm(a,7,&calls,&sum);
    if(calls!=8660)abort();
    return sum;
}
static bool place(int col,int *q,bool *row,bool *d,bool *u,int *calls) {
    ++*calls;
    for(int r=0;r<8;r++)if(!row[r]&&!d[col+r]&&!u[col-r+7]){
        q[r]=col;
        row[r]=d[col+r]=u[col-r+7]=true;
        if(col==7 || place(col+1,q,row,d,u,calls))return true;
        row[r]=d[col+r]=u[col-r+7]=false;
    }
    return false;
}
static int queens(int n){
    (void)n;
    int sum=0,calls=0;
    for(int t=0;t<10;t++){
        int q[8];
        bool r[8]={0},d[16]={0},u[16]={0};
        if(!place(0,q,r,d,u,&calls))abort();
        sum=((sum*31+q[0])*31+q[7])%65536;
    }
    if(calls!=1130)abort();
    return sum;
}
static int build_list(int *links,int start,int len){
    if(!len)return 0;
    links[start]=build_list(links,start+1,len-1);
    return start;
}
static int tail(int *links,int a,int b,int c) {
    int x=b,y=a;
    while(y){
        if(!x){
            int i=tail(links,links[a],b,c);
            int j=tail(links,links[b],c,a);
            int k=tail(links,links[c],a,b);
            return tail(links,i,j,k);
        }
        x=links[x];y=links[y];
    }
    return c;
}
static int list(int n){
    (void)n;
    int links[32]={0},len=0;
    int a=build_list(links,1,15),b=build_list(links,16,10),c=build_list(links,26,6);
    for(int t=tail(links,a,b,c);t;t=links[t])len++;
    return len;
}
static int transfer(int *head,int *link,int n,int a,int b) {
    int k=3-a-b,count=1;
    if(n>1)count+=transfer(head,link,n-1,a,k);
    int d=head[a];head[a]=link[d];
    if(!d||(head[b]&&head[b]<=d))abort();
    link[d]=head[b];head[b]=d;
    if(n>1)count+=transfer(head,link,n-1,k,b);
    return count;
}
static int towers(int n){
    (void)n;
    int head[3]={0},link[15]={0};
    for(int i=14;i>0;i--){link[i]=head[0];head[0]=i;}
    int steps=transfer(head,link,13,0,1);
    expose(link);
    return steps;
}
static int tree(int depth,unsigned *seed,int *count){
    ++*count;
    int length=depth==1?(int)(next16(seed)%10)+1:4;
    int *a=calloc((size_t)length,sizeof(int));
    if(depth>1)for(int i=0;i<4;i++)a[i]=tree(depth-1,seed,count);
    expose(a);free(a);
    return length;
}
static int storage(int n) {
    (void)n;
    unsigned seed=74755;
    int count=0;
    if(tree(7,&seed,&count)!=4)abort();
    return count;
}
static int mandelbrot(int n){
    int sum=0;
    for(int y=0;y<n;y++){
        int packed=0,bits=0;
        double ci=2.*y/n-1.;
        for(int x=0;x<n;x++){
            double cr=2.*x/n-1.5,rr=0,ii=0,zi=0;
            int escaped=0;
            for(int i=0;i<50;i++){
                double zr=rr-ii+cr;
                zi=2.*zr*zi+ci;
                rr=zr*zr;ii=zi*zi;
                if(rr+ii>4.){escaped=1;break;}
            }
            packed=packed*2+escaped;
            if(++bits==8||x==n-1){sum+=packed<<(8-bits);packed=0;bits=0;}
        }
    }
    return sum;
}
static int nbody(int n){
    double a[35]={0,0,0,0,0,0,1,
        4.841431442464721,-1.1603200440274284,-0.10362204447112311,0.001660076642744037,0.007699011184197404,-0.0000690460016972063,0.0009547919384243266,
        8.34336671824458,4.124798564124305,-0.4035234171143214,-0.002767425107268624,0.004998528012349172,0.000023041729757376393,0.0002858859806661308,
        12.894369562139131,-15.111151401698631,-0.22330757889265573,0.002964601375647616,0.0023784717395948095,-0.000029658956854023756,0.00004366244043351563,
        15.379697114850917,-25.919314609987964,0.17925877295037118,0.0026806777249038932,0.001628241700382423,-0.00009515922545197159,0.000051513890204661145};
    double solar=4.*3.141592653589793*3.141592653589793;
    double dt=.01,e=0,p[3]={0};
    expose(a);
    for(int i=0;i<35;i+=7){
        a[i+6]*=solar;
        for(int k=0;k<3;k++){
            a[i+k+3]*=365.24;
            p[k]+=a[i+k+3]*a[i+6];
        }
    }
    for(int k=0;k<3;k++)a[k+3]=-p[k]/solar;
    for(int step=0;step<n;step++){
        for(int i=0;i<35;i+=7)for(int j=i+7;j<35;j+=7){
            double r[3]={a[i]-a[j],a[i+1]-a[j+1],a[i+2]-a[j+2]};
            double d2=r[0]*r[0]+r[1]*r[1]+r[2]*r[2],m=dt/(d2*sqrt(d2));
            for(int k=0;k<3;k++){
                a[i+3+k]-=r[k]*a[j+6]*m;
                a[j+3+k]+=r[k]*a[i+6]*m;
            }
        }
        for(int i=0;i<35;i+=7)for(int k=0;k<3;k++)a[i+k]+=dt*a[i+3+k];
    }
    for(int i=0;i<35;i+=7){
        double vx=a[i+3],vy=a[i+4],vz=a[i+5];
        e+=.5*a[i+6]*(vx*vx+vy*vy+vz*vz);
        for(int j=i+7;j<35;j+=7){
            double x=a[i]-a[j],y=a[i+1]-a[j+1],z=a[i+2]-a[j+2];
            e-=a[i+6]*a[j+6]/sqrt(x*x+y*y+z*z);
        }
    }
    return (int)(e*1e9);
}
