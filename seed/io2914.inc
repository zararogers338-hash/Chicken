/* Bulk output is synchronous at the same source-level print call. No
 * buffering across reads, writes, process exits or different descriptors. */
__attribute__((used)) static const char io_marker[]="KUN2914_BULK_V2";
static int text_write_all(const unsigned char *p,unsigned n) {
    while(n) {
        long r;
        __asm__ volatile("syscall" : "=a"(r)
                : "a"(1L),"D"(1L),"S"(p),"d"((long)n) : "rcx","r11","memory");
        if (r == -4) continue;
        if (r<=0 || (unsigned long)r>n) return 3;
        p+=r;n-=(unsigned)r;
    }
    return 1;
}
static int print_cells(cell *m,cell *v) {
    struct local_string s;
    if (!m || !v || m[KFC_FRONTIER]>=KFC_HEAP_END || m[0]<KFC_FRAME_BASE ||
        m[0]>=KFC_CALL_LIMIT || !str_read(m,v[0],&s) || s.bytes) return 0;
    cell combined=0;
    for(unsigned i=0;i<s.length;i++) combined|=s.cells[i];
    if(combined>255)return 0; /* Preserve diagnostics and the partial prefix. */
    unsigned char temp[8192];
    unsigned i=0;
    while(i<s.length) {
        unsigned n=s.length-i;
        if(n>sizeof temp)n=sizeof temp;
        for(unsigned j=0;j<n;j++)temp[j]=(unsigned char)s.cells[i+j];
        if(text_write_all(temp,n)!=1)return 3; /* Never replay committed I/O. */
        i+=n;
    }
    m[10]=v[0];m[11]=s.length;
    if(s.length){m[3]=s.length-1;m[4]=s.length;}
    return 1;
}
