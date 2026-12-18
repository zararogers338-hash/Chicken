/* Dedicated operation range 128..133. 90..93 belong to list/record allocation. */
/* KFC byteblock is a normal traced record. Pointers into its backing
 * store are acquired anew on each synchronous, non-allocating call. */
#include "values2915.inc"
#include "print2916.inc"
static int byte_service(cell *m,cell *v,unsigned op) {
    if (!m || !v || m[KFC_FRONTIER]>=KFC_HEAP_END ||
        m[0]<KFC_FIRST_FRAME || m[0]>=KFC_CALL_LIMIT) return 0;
    if (op==170) return print_run16(m,v);
    if (op>=140 && op<=159) return library15(m,v,op);
    cell p=v[0];
    if (op==129) {
        struct local_string s;
        if(!kfc_live(m,p,KFC_SCALAR) || m[p-2] || m[p-3] || !str_read(m,v[2],&s)
           || s.bytes || p==v[2] || v[1]>m[p] || s.length>m[p]-v[1])return 0;
        if (s.length)memmove(m+p+1+v[1],s.cells,sizeof(cell)*s.length);
        v[0]=v[1]+s.length;
        return 1;
    }
    if (!kfc_live(m,p,KFC_RECORD) || m[p]!=2 || m[p-3]!=1 || m[p-2])return 0;
    cell words=m[p+1], n=m[p+2];
    if (!kfc_live(m,words,KFC_SCALAR) || m[words-2] || m[words-3] ||
        n>8*m[words])return 0;
    unsigned char *s=(unsigned char *)(m+words+1);
    cell pos=v[1];
    if(op==130) {
        v[0]=pos<n?s[pos]:UINT64_MAX;
    } else if(op==131) {
        int ok=pos<n && v[2]<256;
        if(ok)s[pos]=(unsigned char)v[2];
        v[0]=(cell)ok;
    } else if(op==132) {
        cell q=v[2],count=v[3];
        if(q==words || !kfc_live(m,q,KFC_SCALAR) || m[q-2] || m[q-3])return 0;
        int ok=pos<=n && count<=n-pos && count<=m[q];
        if(ok)for(unsigned j=0;j<count;j++)m[q+1+j]=s[pos+j];
        v[0]=(cell)ok;
    } else if(op==133) {
        if(pos<=255)memset(s,(int)pos,(size_t)n);
        v[0]=(cell)(pos<=255);
    } else return 0;
    return 1;
}
