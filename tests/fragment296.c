#include "../seed/kfc_heap.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static kfc_cell m[KFC_HEAP_END],b[KFC_HEAP_END];
int main(void){
 struct kfc_arena a;
 m[0]=KFC_FIRST_FRAME;
 m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
 m[KFC_STEP]=2048;
 assert(kfc_open(&a,m));
 assert(kfc_reserve(&a,512,60000));
 for(unsigned i=0;i<512;i++){
  unsigned pos=kfc_alloc(&a,10+(i*27)%100,KFC_SCALAR,0);
  m[pos-1]=i%2;
 }
 kfc_publish(&a);
 kfc_cell v[4]={0};
 assert(kun294_kfc(m,v,KFC_SWEEP));
 m[KFC_SINCE_GC]=0;
 assert(m[KFC_FREE]==256 && m[KFC_BLOCKS]==256);
 memcpy(b,m,sizeof m);
 assert(kfc_open(&a,m)&&!kfc_reserve(&a,1,12));
 assert(kfc_open(&a,m)&&kfc_reserve(&a,36,500));
 for(unsigned i=0;i<36;i++)kfc_alloc(&a,10,KFC_SCALAR,0);
 kfc_publish(&a);
 assert(m[KFC_BLOCKS]==292);
 memcpy(m,b,sizeof m);
 unsigned first=KFC_BIN_FIRST;
 while(!m[first])first++;
 kfc_cell p=m[first];
 m[p+4]=p;
 assert(kfc_open(&a,m)&&!kfc_reserve(&a,36,500));
 memcpy(m,b,sizeof m);
 /* Forge another block inside the first. All size and kind fields are
  * individually valid, but these two allocations overlap. */
 kfc_cell q=p+6;
 m[q]=6;m[q+1]=0;m[q+4]=0;
 m[KFC_BIN_FIRST]=q;
 m[KFC_FREE]++;
 assert(kfc_open(&a,m)&&!kfc_reserve(&a,36,500));
 puts("PASS: fragmented KFC reservations and rejection of cycles/overlap.");
}
