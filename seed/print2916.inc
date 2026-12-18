/* Only proven, consecutive prints. No buffering across calls that can
 * observe output. Validate the entire packet before attempting any write. */
__attribute__((used)) static const char print_marker16[]="KUN2916_PRINT_V1";
static int print_run16(cell *m,const cell *v) {
    if(!m||!v||m[0]<KFC_FIRST_FRAME||m[0]>=KFC_CALL_LIMIT||
       m[KFC_ROOTS]!=m[m[0]+KFC_SHADOW]||v[0]<2||v[0]>32)return 0;
    const cell cap=kfc_limit(m),front=m[KFC_FRONTIER];
    if(!cap||front<KFC_FIRST_BLOCK||front>=cap||v[1]>=cap-front||
       m[KFC_ROOTS]>KFC_ROOT_LIMIT-128)return 0;
    cell budget=kfc_budget(m,kfc_young(m));
    if(v[2] && (v[2]>budget || m[KFC_SINCE_GC]>budget-v[2]))return 0;
    unsigned char bytes[32*21];
    unsigned pos=0;
    for(unsigned i=0;i<v[0];i++){
        cell type=v[3+i*2],x=v[4+i*2];
        if(type==33) {
            if(x>255)return 0;
            bytes[pos++]=(unsigned char)x;
        } else {
            if(type!=36&&type!=68)return 0;
            if(type==68 && x>>63){bytes[pos++]='-';x=(cell)0-x;}
            unsigned from=pos;
            do { bytes[pos++]=(unsigned char)('0'+x%10); x/=10; } while(x);
            for(unsigned j=from,k=pos-1;j<k;j++,k--){
                unsigned char b=bytes[j];bytes[j]=bytes[k];bytes[k]=b;
            }
        }
    }
    return text_write_all(bytes,pos);
}
