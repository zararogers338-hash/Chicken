/* SSE2 is baseline x86-64. r9 = cells, rsi = bytes; count is preserved.
 * Only full groups are touched. The unchanged scalar loop handles tails. */
.macro pack_cells14 count
    mov r10,\count
    and r10,-8
    jz .Lend_pack14\@
.Lpack14\@:
    movdqu xmm0,[r9+rcx*8]
    movdqu xmm1,[r9+rcx*8+16]
    movdqu xmm2,[r9+rcx*8+32]
    movdqu xmm3,[r9+rcx*8+48]
    movdqa xmm4,xmm0
    por xmm4,xmm1
    por xmm4,xmm2
    por xmm4,xmm3
    psrlq xmm4,8
    pxor xmm5,xmm5
    pcmpeqd xmm4,xmm5
    pmovmskb eax,xmm4
    cmp eax,65535
    jne trap
    shufps xmm0,xmm1,0x88
    shufps xmm2,xmm3,0x88
    packssdw xmm0,xmm2
    packuswb xmm0,xmm0
    movq [rsi+rcx],xmm0
    add rcx,8
    cmp rcx,r10
    jb .Lpack14\@
.Lend_pack14\@:
.endm

.macro unpack_cells14 count
    mov r10,\count
    and r10,-8
    jz .Lend_unpack14\@
    pxor xmm5,xmm5
.Lunpack14\@:
    movq xmm0,[rsi+rcx]
    punpcklbw xmm0,xmm5
    movdqa xmm2,xmm0
    punpcklwd xmm0,xmm5
    punpckhwd xmm2,xmm5
    movdqa xmm1,xmm0
    movdqa xmm3,xmm2
    punpckldq xmm0,xmm5
    punpckhdq xmm1,xmm5
    punpckldq xmm2,xmm5
    punpckhdq xmm3,xmm5
    movdqu [r9+rcx*8],xmm0
    movdqu [r9+rcx*8+16],xmm1
    movdqu [r9+rcx*8+32],xmm2
    movdqu [r9+rcx*8+48],xmm3
    add rcx,8
    cmp rcx,r10
    jb .Lunpack14\@
.Lend_unpack14\@:
.endm
