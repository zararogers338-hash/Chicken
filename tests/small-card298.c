#include "../seed/kfc_heap.h"
#include <string.h>
#include <assert.h>
#include <stdio.h>
extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell m[KFC_HEAP_END],prior[KFC_HEAP_END];
static kfc_cell alloc(unsigned n) {
  kfc_cell v[]={n,KFC_SCALAR,0,0};
  assert(kun294_kfc(m,v,KFC_GEN_ALLOC));
  return v[0];
}
int main(void){
  m[0]=KFC_FIRST_FRAME;m[KFC_FIRST_FRAME]=KFC_FRAME_BASE;
  m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
  m[KFC_STEP]=512;
  const char *s="[null,42,1.3,9223372036854775808]";
  unsigned n=strlen(s); kfc_cell p=alloc(n);
  for(unsigned i=0;i<n;i++)m[p+1+i]=s[i];
  m[KFC_ROOTS]=1;m[KFC_ROOT_BASE]=p;
  kfc_cell v[6]={p};
  kfc_cell limit=kun298_cards.limit;
  kun298_cards.limit=kun298_cards.top+1;
  memcpy(prior,m,sizeof m);
  assert(!kun25_json(m,v,52) && !memcmp(prior,m,sizeof m));
  kun298_cards.limit=limit;
  assert(kun25_json(m,v,52)==1);
  kfc_cell d=v[0];assert(d==m[d+2] && d>=kun298_cards.base);
  m[KFC_ROOT_BASE]=d;
  m[KFC_SINCE_GC]=512; kfc_cell toss=alloc(17);
  assert(kfc_live(m,d,KFC_RECORD) && d<kun298_cards.base);
  v[0]=d;v[1]=1;
  assert(kun25_json(m,v,53)==2 && v[1]==1 && v[0]==d);
  v[1]=2; assert(kun25_json(m,v,53)==1 && m[d+2]==42);
  kfc_cell child=alloc(8), old=m[d+7];
  m[d+2]=toss;
  m[d+7]=child;
  v[1]=4;
  assert(kun25_json(m,v,53)==1 && m[d+3]==child);
  m[d+7]=old; m[d+2]=toss;
  m[KFC_SINCE_GC]=512;alloc(10);
  assert(kfc_live(m,child,KFC_SCALAR) && !kfc_live(m,toss,KFC_SCALAR));
  for (unsigned i=0;i<5;i++){
    v[1]=i%2?2:3;
    assert(kun25_json(m,v,53)==1);
    m[KFC_SINCE_GC]=512;alloc(15);
  }
  assert(m[KFC_CYCLES]==7);
  puts("PASS: compact P8 nursery over-capacity refusal; no young target lost after barrier through scratch; seven minor cycles");
}
