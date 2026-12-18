#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void printnum(long n){printf("%ld\n",n);}
static void printdec(double f){printf("%.17g\n",f);}
long nextch(){return getchar();}

int main(void) {

long *op=calloc(14000,sizeof(*op)); long *step=calloc(14000,sizeof(*step)); long *aux=calloc(14000,sizeof(*aux)); long *stack=calloc(14000,sizeof(*stack)); long *tape=calloc(65536,sizeof(*tape));
long pc=0; long sp=0; long c=nextch(); long lenx=0; long opx=0; long dx=0;
while(c>=0 && c<256){
 opx=0;dx=1;
 if(c==43){opx=1;}else if(c==45){opx=1;dx=-1;}else if(c==62){opx=2;}else if(c==60){opx=2;dx=-1;}else if(c==46){opx=3;}else if(c==91){opx=4;}else if(c==93){opx=5;}
 if(opx>0){
  if((opx==1 || opx==2) && lenx>0 && op[lenx-1]==opx){
   step[lenx-1]=step[lenx-1]+dx;
  }else{
   op[lenx]=opx; step[lenx]=dx;
   if(opx==4){stack[sp]=lenx; sp=sp+1;}
   if(opx==5){
    sp=sp-1;
    aux[stack[sp]]=lenx;aux[lenx]=stack[sp];
    if(lenx==stack[sp]+2 && op[lenx-1]==1 && step[lenx-1]==-1){op[lenx-2]=6;}
   }
   lenx=lenx+1;
  }
 }
 c=nextch();
}
long ptr=0; long x=0; long a=0; long b=0; long size=0;
while(pc<lenx){
 x=op[pc];
 if(x==1){tape[ptr]=tape[ptr]+step[pc];}
 else if(x==2){ptr=ptr+step[pc];}
 else if(x==3){a=(a+tape[ptr])%255;b=(b+a)%255;size=size+1;}
 else if(x==4){if(tape[ptr]==0){pc=aux[pc];}}
 else if(x==5){if(tape[ptr]!=0){pc=aux[pc];}}
 else if(x==6){tape[ptr]=0;pc=pc+2;}
 pc=pc+1;
}
printnum(size);printnum(b*256+a);
}
