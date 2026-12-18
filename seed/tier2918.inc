/* P18 stack lowering. Descriptors come from the native image. Use this
 * path for direct calls, shared locals, checked division and binary64.
 * r12 holds a private stack watermark, restored on every side exit. */
static void emit_bytes(struct buffer *w,const unsigned char *s,size_t n) {
    memcpy(w->code+w->n,s,n);w->n+=(unsigned)n;
}
#define PUT(...) emit_bytes(w,(const unsigned char[]){__VA_ARGS__},sizeof((const unsigned char[]){__VA_ARGS__}))
static void finite_guard(struct buffer *w,int right) {
    /* RAX or RCX -> RDX, discard sign and fraction, reject exponent 2047. */
    PUT(0x48,0x89,right?0xca:0xc2,0x48,0xd1,0xe2,0x48,0xc1,0xea,53,0x81,0xfa);
    word(w,2047);branch(w,0x84);
}
static void restore_frame(struct buffer *w) {
    PUT(0x4c,0x89,0xe4,0x41,0x5c); /* mov rsp,r12; pop r12 */
}
static int extended(struct buffer *w,const struct arm *a,unsigned nargs) {
    unsigned live=0,locals=0;
    for(unsigned i=0;i<a->size;i++){
        struct op x=a->code[i];
        unsigned k=x.kind;
        /* Even the longest floating op fits within 128 bytes. */
        if(w->n>sizeof(w->code)-160 || w->branches+4>4*OPS)return 0;
        if(k==4){
            /* Store one completed local. Its value stays on the stack. */
            if(live!=1||x.value!=locals||locals>=12)return 0;
            ++locals;live=0;continue;
        }
        if(k<=6){
            if(k==1){b(w,0xb8);word(w,x.value);b(w,0x50);}
            else if(k==2||k==6){
                if(x.value>=nargs||(!x.value&&k==2))return 0;
                PUT(0x42,0xff,0xb4,0xeb);word(w,8u*(x.value-nargs));
            }else if(k==3){
                if(x.value>=63)return 0;
                PUT(0xff,0xb6);word(w,8*x.value);
            }else if(k==5){
                if(x.value>=locals)return 0;
                PUT(0x41,0xff,0x74,0x24,(unsigned char)(-8*(x.value+1)));
            }else return 0;
            ++live;continue;
        }
        if(live<2 || x.value)return 0;
        --live;
        PUT(0x59,0x58); /* right = rcx, left = rax */
        if(k>=69 && k<=74){
            finite_guard(w,0);finite_guard(w,1);
            if(k==72){
                PUT(0x48,0x89,0xca,0x48,0xd1,0xe2);branch(w,0x84);
            }
            PUT(0x66,0x48,0x0f,0x6e,0xc0,0x66,0x48,0x0f,0x6e,0xc9);
            if(k>=73){
                PUT(0x66,0x0f,0x2e,0xc1,0x0f,k==73?0x92:0x94,0xc0,0x0f,0xb6,0xc0);
            }else{
                static const unsigned char ops[]={0x58,0x5c,0x59,0x5e};
                PUT(0xf2,0x0f,ops[k-69],0xc1,0x66,0x48,0x0f,0x7e,0xc0);
                finite_guard(w,0);
            }
        }else if(k==24||k==25||k==65||k==66){
            PUT(0x48,0x85,0xc9);branch(w,0x84);
            if(k>=65){
                /* Route -1 to baseline, including INT64_MIN / -1. */
                PUT(0x48,0x83,0xf9,0xff);branch(w,0x84);
                PUT(0x48,0x99,0x48,0xf7,0xf9);
            }else PUT(0x31,0xd2,0x48,0xf7,0xf1);
            if(k==25||k==66)PUT(0x48,0x89,0xd0);
        }else if(k==26||k==27||k==67){
            PUT(0x48,0x39,0xc8,0x0f,k==26?0x94:k==27?0x92:0x9c,0xc0,0x0f,0xb6,0xc0);
        }else{
            switch(k){
                case 21: case 62: PUT(0x48,0x01,0xc8);break;
                case 22: case 63: PUT(0x48,0x29,0xc8);break;
                case 23: case 64: PUT(0x48,0x0f,0xaf,0xc1);break;
                case 61: PUT(0x48,0x31,0xc8);break;
                default:return 0;
            }
            if(k>=62)branch(w,0x80);
        }
        b(w,0x50);
    }
    if(live!=1)return 0;
    b(w,0x58);restore_frame(w);
    return 1;
}
#undef PUT
