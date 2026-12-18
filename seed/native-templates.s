.intel_syntax noprefix
.text
.macro primitive op
 cmp r13,2
 jb 1f
 mov rcx,[rbx+r13*8-16]
 \op rcx,[rbx+r13*8-8]
 dec r13
 mov [rbx+r13*8-8],rcx
 movsxd rdx,dword ptr [rax+45*4]
 add rax,rdx
 jmp rax
1:
 movsxd rdx,dword ptr [rax+46*4]
 add rax,rdx
 jmp rax
.endm
.global aa,ss,mm,zz
aa: primitive add
ss: primitive sub
mm: primitive imul
zz:
