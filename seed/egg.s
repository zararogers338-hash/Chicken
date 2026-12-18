/* Original Egg: Linux x86-64, System V process entry and Linux syscalls.
 * CHV1, followed by fixed-width [u8 opcode,u32le arg] records.
 * No libc, dynamic loader, assembler invocation, or host language runtime. */
.intel_syntax noprefix
.ifdef KUN_SYSTEM
.include "seed/blocks2914.inc"
.endif
.global _start
.equ CAP,262144
.equ STACK,65536
.equ HEAP,4194304
.equ TAPE,1048576
.ifdef KUN_SYSTEM
.ifndef KUN_TOOL
.equ KUN_WIDE_RUNTIME,1
.section .data
.align 8
guest_end: .quad HEAP
.section .rodata
.ascii "KUN2916_WIDE_GUEST_V1"
.endif
.endif
.macro check_indirect reg
.ifdef KUN_WIDE_RUNTIME
 cmp \reg,qword ptr [rip+guest_end]
.else
 cmp \reg,HEAP
.endif
.endm
.section .text
.macro pushv reg
 cmp r13,STACK
 jae trap
 mov [rbx+r13*8],\reg
 inc r13
.endm
.macro popv reg
 test r13,r13
 jz trap
 dec r13
 mov \reg,[rbx+r13*8]
.endm
.macro write_chars
.ifdef KUN_TOOL
 call tool_write
.else
 mov eax,1
 mov edi,1
 syscall
 cmp rax,rdx
 jne trap
.endif
.endm
_start:
.ifdef KUN_SYSTEM
 jmp system_start
.endif
 cmp qword ptr [rsp],1
 je embedded
 cmp qword ptr [rsp],2
 je normal_arg
 cmp qword ptr [rsp],3
 jne usage
 mov rax,[rsp+16]

 lea rdx,[rip+trace_option]
 xor ecx,ecx
.compare_option:
 mov dil,[rax+rcx]
 cmp dil,[rdx+rcx]
 jne usage
 inc ecx
 test dil,dil
 jnz .compare_option
 mov byte ptr [rip+trace_enabled],1
 mov rdi,[rsp+24]
 jmp arg_open
normal_arg:
 mov rdi,[rsp+16]
arg_open:
 xor esi,esi
 xor edx,edx
 mov eax,2
 syscall
 test rax,rax
 js ioerr
 mov r8d,eax
 mov r10d,CAP*5+5
 jmp getcode
embedded:
 lea rdi,[rip+selfpath]
 xor esi,esi
 xor edx,edx
 mov eax,2
 syscall
 test eax,eax
 js ioerr
 mov r8d,eax
 mov edi,r8d
 mov rsi,-20
 mov edx,2
 mov eax,8
 syscall
 test rax,rax
 js usage
 lea rsi,[rip+buf]
 mov edx,20
 xor eax,eax
 syscall
 cmp eax,20
 jne usage
 mov rsi,-8
 cmp dword ptr [rip+buf+16],0x4b504843
 je .packed
 cmp dword ptr [rip+buf+16],0x324e4843
.ifdef KUN_SYSTEM
 je .read_native
 cmp dword ptr [rip+buf+16],0x334e4843
 jne usage
 mov byte ptr [rip+compact_native],1
.read_native:
.else
 jne usage
.endif
 mov rax,[rip+buf+8]
 mov [rip+native_hash_expected],rax
 mov eax,[rip+buf+4]
 test eax,eax
 jz bad
.ifdef KUN_SYSTEM
 cmp eax,CAP*128
.else
 cmp eax,CAP*64
.endif
 ja bad
 mov [rip+native_len],rax
 mov r10d,[rip+buf]
 mov rsi,-20
 sub rsi,rax
 jmp .embedded_size
.packed:
 mov r10d,[rip+buf+12]
.embedded_size:
 cmp r10d,9
 jb bad
 cmp r10d,CAP*5+4
 ja bad
 sub rsi,r10
 mov edi,r8d
 mov edx,2
 mov eax,8
 syscall
 test rax,rax
 js bad
getcode:
 mov [rip+input_fd],r8d
 lea r9,[rip+code]
 xor r12d,r12d
.read:
 mov edx,r10d
 sub edx,r12d
 jnz .read_more
 cmp r10d,CAP*5+5
 je bad
 jmp .loaded
.read_more:
 mov edi,r8d
 lea rsi,[r9+r12]
 xor eax,eax
 syscall
 cmp rax,-4
 je .read
 test rax,rax
 js ioerr
 jz .loaded
 add r12,rax
 jmp .read
.loaded:
 cmp r10d,CAP*5+5
 je .close_input
 cmp r12,r10
 jne bad
.close_input:
 cmp qword ptr [rip+native_len],0
 jne .header
 mov edi,r8d
 mov eax,3
 syscall
.header:
 cmp r12,9
 jb bad
 cmp dword ptr [r9],0x31564843
 jne bad
 add r9,4
 mov rax,r12
 sub rax,4
 xor edx,edx
 mov ecx,5
 div rcx
 test rdx,rdx
 jnz bad
 mov r12,rax
 xor ecx,ecx
 xor r10d,r10d
 lea r8,[rip+loops]
 lea r11,[rip+verify_stack]
.verify:
 cmp rcx,r12
 jae .verified
 lea rdi,[rcx+rcx*4]
 movzx eax,byte ptr [r9+rdi]
 cmp al,1
 jb bad
 cmp al,12
 jb .core
 cmp al,16
 jb bad
 cmp al,38
 je bad
 cmp al,79
 ja bad
 cmp al,62
 jb .verify_legacy
 cmp dword ptr [r9+rdi+1],0
 jne bad
 jmp .vnext
.verify_legacy:
 cmp al,45
 je bad
 cmp al,46
 je bad
 cmp al,40
 jne .verify_other
 cmp dword ptr [r9+rdi+1],1023
 ja bad
 jmp .vnext
.verify_other:
 cmp al,17
 je .addr
 cmp al,18
 je .addr
 cmp al,28
 jb .vnext
 cmp al,30
 ja .vnext
 cmp dword ptr [r9+rdi+1],r12d
 jae bad
 jmp .vnext
.addr:
 cmp dword ptr [r9+rdi+1],HEAP
 jae bad
 jmp .vnext
.core:
 cmp al,7
 jne .close
 mov [r11+r10*4],ecx
 inc r10
 jmp .vnext
.close:
 cmp al,8
 jne .vnext
 test r10,r10
 jz bad
 dec r10
 mov eax,[r11+r10*4]
 mov [r8+rax*4],ecx
 mov [r8+rcx*4],eax
.vnext:
 inc rcx
 jmp .verify
.verified:
 test r10,r10
 jnz bad
 mov [rip+program],r9
 mov rax,[rip+native_len]
 test rax,rax
 jz .init
 mov rdx,r12
.ifdef KUN_SYSTEM
 cmp byte ptr [rip+compact_native],0
 je .stride64
 shl rdx,2
 cmp rax,rdx
 jbe bad
 jmp .native_alloc
.stride64:
.endif
 shl rdx,6
 cmp rax,rdx
 jne bad
.ifdef KUN_SYSTEM
.native_alloc:
.endif
 mov rsi,rax
 xor edi,edi
 mov edx,3
 mov r10d,34
 mov r8,-1
 xor r9d,r9d
 mov eax,9
 syscall
 test rax,rax
 js ioerr
 mov [rip+native_base],rax
 xor r10d,r10d
.native_read:
 mov rdx,[rip+native_len]
 sub rdx,r10
 jz .native_seal
 mov edi,[rip+input_fd]
 mov rsi,[rip+native_base]
 add rsi,r10
 xor eax,eax
 syscall
 cmp rax,-4
 je .native_read
 test rax,rax
 jle bad
 add r10,rax
 jmp .native_read
.native_seal:
 mov edi,[rip+input_fd]
 mov eax,3
 syscall
 mov r8,0x100000001b3
 mov rax,0xcbf29ce484222325
 lea rsi,[rip+code]
 lea rcx,[r12+r12*4+4]
 call native_hash
 mov rsi,[rip+native_base]
 mov rcx,[rip+native_len]
 call native_hash
 cmp rax,[rip+native_hash_expected]
 jne bad
 mov rdi,[rip+native_base]
.ifdef KUN_SYSTEM
 cmp byte ptr [rip+compact_native],0
 je .seal_checked
 lea rdx,[r12*4]
 xor ecx,ecx
.check_offsets:
 mov eax,[rdi+rcx*4]
 cmp rax,rdx
 jb bad
 cmp rax,[rip+native_len]
 jae bad
 inc rcx
 cmp rcx,r12
 jb .check_offsets
.seal_checked:
.endif
 mov rsi,[rip+native_len]
 mov edx,5
 mov eax,10
 syscall
 test rax,rax
 js ioerr
.init:
.ifdef KUN_SYSTEM
.ifndef KUN_TOOL
 /* Only a verified elastic Kun header opts in. Raw CHV1 starts zeroed. */
 cmp r12,6
 jb .Lheap_ready
 mov r9,[rip+program]
 cmp byte ptr [r9],16
 jne .Lheap_ready
 cmp byte ptr [r9+5],18
 jne .Lheap_ready
 cmp dword ptr [r9+6],0
 jne .Lheap_ready
 cmp byte ptr [r9+10],16
 jne .Lheap_ready
 cmp byte ptr [r9+15],18
 jne .Lheap_ready
 cmp dword ptr [r9+16],2
 jne .Lheap_ready
 cmp byte ptr [r9+20],28
 jne .Lheap_ready
 cmp byte ptr [r9+25],16
 jne .Lheap_ready
 cmp dword ptr [r9+1],100000
 jne .Lheap_ready
 cmp dword ptr [r9+11],524289
 jne .Lheap_ready
 cmp dword ptr [r9+26],1262895925
 jne .Lcheck_p15_heap
 mov dword ptr [rip+guest_end],34603008
 mov edx,1
 jmp .Lheap_init
.Lcheck_p15_heap:
 cmp dword ptr [r9+26],1262895924
 jne .Lheap_ready
 xor edx,edx
.Lheap_init:
 lea rdi,[rip+heap]
 mov rsi,[rip+system_env]
 call kun2916_heap_start
.Lheap_ready:
.endif
.endif
 lea rbx,[rip+stack]
 lea rbp,[rip+heap]
 lea r15,[rip+tape+TAPE*4]
 xor r13d,r13d
 xor r14d,r14d
 jmp next
native_hash:
 test rcx,rcx
 jz .hash_done
.hash_next:
 movzx edx,byte ptr [rsi]
 xor rax,rdx
 imul rax,r8
 inc rsi
 dec rcx
 jnz .hash_next
.hash_done:
 ret
next:
 cmp r14,r12
 jae done
 cmp byte ptr [rip+trace_enabled],0
 je trace_complete
 call trace_record
trace_complete:
 mov rdx,[rip+native_base]
 test rdx,rdx
 jz interpreted
.ifdef KUN_SYSTEM
 cmp byte ptr [rip+compact_native],0
 je .legacy_dispatch
 /* CHN3 starts with one checked code offset per CHV1 instruction. */
 mov ecx,[rdx+r14*4]
 add rdx,rcx
 lea r11,[rip+dispatch]
 lea r14,[rip+native_state]
 jmp rdx
.legacy_dispatch:
.endif
 mov rcx,r14
 shl rcx,6
 add rdx,rcx
 inc r14
 lea rax,[rip+dispatch]
 jmp rdx
interpreted:
 lea rax,[r14+r14*4]
 mov rdx,[rip+program]
 movzx ecx,byte ptr [rdx+rax]
 mov r10d,[rdx+rax+1]
 inc r14
 lea rdx,[rip+dispatch]
 movsxd rcx,dword ptr [rdx+rcx*4]
 add rdx,rcx
 jmp rdx
inc_t:
 add qword ptr [r15],1
 jc trap
 jmp next
double_t:
 shl qword ptr [r15],1
 jc trap
 jmp next
dec_t:
 cmp qword ptr [r15],0
 je next
 dec qword ptr [r15]
 jmp next
zero_t:
 mov qword ptr [r15],0
 jmp next
begin_t:
 cmp qword ptr [r15],0
 jne next
 jmp loop_t
end_t:
 cmp qword ptr [r15],0
 je next
loop_t:
 lea rax,[rip+loops]
 mov r14d,[rax+r14*4-4]
 inc r14
 jmp next
right_t:
 add r15,8
 lea rax,[rip+tape+TAPE*8]
 cmp r15,rax
 jae trap
 jmp next
left_t:
 sub r15,8
 lea rax,[rip+tape]
 cmp r15,rax
 jb trap
 jmp next
count_t:
 mov rax,[r15]
 jmp print_value
sing_t:
 mov rax,[r15]
 lea rsi,[rip+buf]
 cmp rax,0x10ffff
 ja trap
 cmp eax,0xd800
 jb .valid
 cmp eax,0xdfff
 jbe trap
.valid:
 mov edx,1
 cmp eax,0x80
 jb .store
 mov edx,2
 cmp eax,0x800
 jb .more
 mov edx,3
 cmp eax,0x10000
 jb .more
 mov edx,4
.more:
 mov ecx,edx
 dec ecx
.cont:
 mov r8d,eax
 and r8d,63
 or r8d,128
 mov [rsi+rcx],r8b
 shr eax,6
 dec ecx
 jnz .cont
 lea r8,[rip+utflead]
 or al,[r8+rdx]
.store:
 mov [rsi],al
 write_chars
 jmp next
listen_t:
 call input_byte
 cmp rax,-1
 jne .nonempty
 xor eax,eax
 jmp .listen_store
.nonempty:
 cmp eax,128
 jb .listen_store
 cmp eax,0xc2
 jb trap
 cmp eax,0xdf
 jbe .two
 cmp eax,0xef
 jbe .three
 cmp eax,0xf4
 ja trap
 mov r9d,3
 mov r10d,65536
 and eax,7
 jmp .prefix
.three:
 mov r9d,2
 mov r10d,2048
 and eax,15
 jmp .prefix
.two:
 mov r9d,1
 mov r10d,128
 and eax,31
.prefix:
 mov r8d,eax
.utf:
 call input_byte
 cmp eax,128
 jb trap
 cmp eax,191
 ja trap
 and eax,63
 shl r8d,6
 or r8d,eax
 dec r9d
 jnz .utf
 mov eax,r8d
 cmp eax,r10d
 jb trap
 cmp eax,0x10ffff
 ja trap
 cmp eax,0xd800
 jb .listen_store
 cmp eax,0xdfff
 jbe trap
.listen_store:
 mov [r15],rax
 jmp next
lit:
 pushv r10
 jmp next
load:
 mov rax,[rbp+r10*8]
 pushv rax
 jmp next
store:
 popv rax
 mov [rbp+r10*8],rax
 jmp next
get:
 popv rax
 check_indirect rax
 jae trap
 mov rax,[rbp+rax*8]
 pushv rax
 jmp next
put:
 popv rdx
 popv rax
 check_indirect rax
 jae trap
 mov [rbp+rax*8],rdx
 jmp next
.macro binary name,op
 \name:
 popv rdx
 popv rax
 \op rax,rdx
 pushv rax
 jmp next
.endm
binary add_v,add
binary sub_v,sub
binary mul_v,imul
binary xor_v,xor
div_v:
 mov r9d,0
 jmp divide
mod_v:
 mov r9d,1
divide:
 popv rcx
 popv rax
 test rcx,rcx
 jz trap
 xor edx,edx
 div rcx
 test r9,r9
 cmovnz rax,rdx
 pushv rax
 jmp next
.macro compare name,cond
 \name:
 popv rdx
 popv rax
 cmp rax,rdx
 \cond al
 movzx eax,al
 pushv rax
 jmp next
.endm
compare eq_v,sete
compare lt_v,setb
jump:
 mov r14,r10
 jmp next
ifzero:
 popv rax
 test rax,rax
 jz jump
 jmp next
invoke:
 mov rcx,[rip+depth]
 cmp rcx,STACK
 jae trap
 lea rax,[rip+returns]
 mov [rax+rcx*8],r14
 inc rcx
 mov [rip+depth],rcx
 jmp jump
ret_v:
 mov rcx,[rip+depth]
 test rcx,rcx
 jz trap
 dec rcx
 mov [rip+depth],rcx
 lea rax,[rip+returns]
 mov r14,[rax+rcx*8]
 jmp next
input_byte:
 mov rax,[rip+readpos]
 cmp rax,[rip+readlen]
 jb .cached
 xor eax,eax
 xor edi,edi
 lea rsi,[rip+readbuf]
 mov edx,8192
 syscall
 cmp rax,-4
 je input_byte
 test rax,rax
 js trap
 jz .eof
 mov [rip+readlen],rax
 xor eax,eax
.cached:
 lea rsi,[rip+readbuf]
 movzx edx,byte ptr [rsi+rax]
 inc rax
 mov [rip+readpos],rax
 mov eax,edx
 ret
.eof:
 mov rax,-1
 ret
read_v:
 call input_byte
 pushv rax
 jmp next
tload:
 mov rax,[r15]
 pushv rax
 jmp next
tstore:
 popv rax
 mov [r15],rax
 jmp next
fd_dynamic:
 popv r10
 cmp r10,1023
 ja trap
read_fd:
 mov edi,r10d
 lea rsi,[rip+buf]
 mov edx,1
 xor eax,eax
 syscall
 cmp rax,-4
 je read_fd
 test rax,rax
 js trap
 jz .fdeof
 movzx eax,byte ptr [rsi]
 pushv rax
 jmp next
.fdeof:
 mov rax,-1
 pushv rax
 jmp next
file_open_r:
 mov r10d,0x80000
 jmp file_open
file_create:
 mov r10d,0x800c1
file_open:
 popv rax
 check_indirect rax
 jae trap
 mov r8,[rbp+rax*8]
 test r8,r8
 jz file_failure
 cmp r8,4095
 ja file_failure
 lea r9,[rax+r8]
 check_indirect r9
 jae trap
 lea rsi,[rip+pathbuf]
 xor ecx,ecx
.path_byte:
 inc rax
 mov rdx,[rbp+rax*8]
 test rdx,rdx
 jz file_failure
 cmp rdx,255
 ja file_failure
 mov [rsi+rcx],dl
 inc rcx
 cmp rcx,r8
 jb .path_byte
 mov byte ptr [rsi+rcx],0
.path_syscall:
 mov eax,257
 mov edi,-100
 mov edx,r10d
 mov r10d,384
 syscall
 test rax,rax
 js file_failure
 cmp rax,1023
 ja file_bad_fd
 pushv rax
 jmp next
file_bad_fd:
 mov edi,eax
 mov eax,3
 syscall
file_failure:
 mov rax,-1
 pushv rax
 jmp next
file_write:
.ifdef KUN_TOOL
 call tool_flush
.endif
 popv rax
 popv rdi
 cmp rax,255
 ja trap
 cmp rdi,1023
 ja trap
 lea rsi,[rip+buf]
 mov [rsi],al
.file_write_again:
 mov eax,1
 mov edx,1
 syscall
 cmp rax,-4
 je .file_write_again
 cmp rax,1
 sete al
 movzx eax,al
 pushv rax
 jmp next
file_close:
 popv rdi
 cmp rdi,3
 jb .close_failure
 cmp rdi,1023
 ja .close_failure
 mov eax,3
 syscall
 test rax,rax
 setz al
 movzx eax,al
 pushv rax
 jmp next
.close_failure:
 xor eax,eax
 pushv rax
 jmp next
file_read_block:
 popv rdx
 popv r8
 popv rdi
.ifdef KUN_SYSTEM
 cmp rdi,0x4b550000
 jae system_io
.endif
 call block_check
 test rdx,rdx
 jz block_empty
 lea rsi,[rip+blockbuf]
.block_read_again:
 xor eax,eax
 syscall
 cmp rax,-4
 je .block_read_again
 test rax,rax
 js file_failure
 mov rdi,rax
 xor ecx,ecx
 lea r9,[rbp+r8*8]
.ifdef KUN_SYSTEM
 unpack_cells14 rdi
.endif
.read_unpack:
 cmp rcx,rdi
 jae block_count_rdi
 movzx eax,byte ptr [rsi+rcx]
 mov [r9+rcx*8],rax
 inc rcx
 jmp .read_unpack
file_write_block:
.ifdef KUN_TOOL
 call tool_flush
.endif
 popv rdx
 popv r8
 popv rdi
 call block_check
 test rdx,rdx
 jz block_empty
 lea r9,[rbp+r8*8]
 lea rsi,[rip+blockbuf]
 xor ecx,ecx
.ifdef KUN_SYSTEM
 pack_cells14 rdx
.endif
.write_pack:
 cmp rcx,rdx
 jae .block_write_again
 mov rax,[r9+rcx*8]
 cmp rax,255
 ja trap
 mov [rsi+rcx],al
 inc rcx
 jmp .write_pack
.block_write_again:
 mov eax,1
 syscall
 cmp rax,-4
 je .block_write_again
 test rax,rax
 js file_failure
 pushv rax
 jmp next
block_count_rdi:
 pushv rdi
 jmp next
block_empty:
 xor eax,eax
 pushv rax
 jmp next
block_check:
 cmp rdi,1023
 ja trap
 cmp rdx,65536
 ja trap
 check_indirect r8
 jae trap
 lea rax,[r8+rdx]
 check_indirect rax
 ja trap
 ret
write_v:
 popv rax
 cmp rax,255
 ja trap
 lea rsi,[rip+buf]
 mov [rsi],al
 mov edx,1
 write_chars
 jmp next
err_v:
 popv rax
 cmp rax,255
 ja trap
 lea rsi,[rip+buf]
 mov [rsi],al
 mov eax,1
 mov edi,2
 mov edx,1
 syscall
 cmp eax,1
 jne trap
 jmp next
dup_v:
 popv rax
 pushv rax
 pushv rax
 jmp next
drop_v:
 popv rax
 jmp next
print_v:
 popv rax
print_value:
 lea rsi,[rip+buf+32]
 xor r8d,r8d
 mov ecx,10
.digit:
 xor edx,edx
 div rcx
 add dl,48
 dec rsi
 mov [rsi],dl
 inc r8d
 test rax,rax
 jnz .digit
 mov edx,r8d
 write_chars
 jmp next
done:
 xor r10d,r10d
dynhalt:
 popv r10
 cmp r10,255
 ja trap
 jmp halt
halt:
.ifdef KUN_TOOL
 call tool_flush
.endif
 mov edi,r10d
.ifdef KUN_SYSTEM
 mov eax,231                   /* exit_group includes idle numerical workers */
.else
 mov eax,60
.endif
 syscall
.macro report name,msg,status
 \name:
 mov eax,1
 mov edi,2
 lea rsi,[rip+\msg]
 mov edx,\msg\()_end-\msg
 syscall
 mov r10d,\status
 jmp halt
.endm
trace_record:
 mov rax,r14
 call trace_uint
 mov al,9
 call trace_char
 mov rax,[rip+program]
 lea rcx,[r14+r14*4]
 movzx eax,byte ptr [rax+rcx]
 call trace_uint
 mov al,9
 call trace_char
 mov rax,r13
 call trace_uint
 test r13,r13
 jz .end
 mov al,9
 call trace_char
 mov rax,[rbx+r13*8-8]
 call trace_uint
.end:
 mov al,10
 jmp trace_char
trace_char:
 lea rsi,[rip+buf]
 mov [rsi],al
 mov edx,1
 jmp trace_write
trace_uint:
 lea rsi,[rip+buf+32]
 xor r8d,r8d
 mov ecx,10
.trace_digit:
 xor edx,edx
 div rcx
 add dl,48
 dec rsi
 mov [rsi],dl
 inc r8d
 test rax,rax
 jnz .trace_digit
 mov edx,r8d
trace_write:
 mov eax,1
 mov edi,2
 syscall
 ret
report bad,invalid,65
report ioerr,io,66
report trap,fault,70
report usage,help,64
.ifdef KUN_SYSTEM
.include "seed/system.inc"
.endif
.ifdef KUN_TOOL
.include "seed/buffer25.inc"
.endif
.include "seed/numeric.inc"
.ifdef GUI
.include "seed/window.inc"
.endif
.section .rodata
trace_option: .asciz "--trace"
selfpath: .asciz "/proc/self/exe"
utflead: .byte 0,0,0xc0,0xe0,0xf0
invalid: .ascii "Chicken: invalid bytecode (header, opcode, jump, address, or loop)\n"
invalid_end:
io: .ascii "Chicken: cannot read program\n"
io_end:
fault: .ascii "Chicken: VM fault (stack, address, arithmetic or I/O)\n"
fault_end:
help: .ascii "Usage: egg [--trace] PROGRAM.cvm < INPUT > OUTPUT\n"
help_end:
.align 4
dispatch:
.macro d target
 .long \target-dispatch
.endm
d bad
d inc_t
d double_t
d count_t
d sing_t
d dec_t
d zero_t
d begin_t
d end_t
d right_t
d left_t
d listen_t
d bad
d bad
d bad
d bad
d lit
d load
d store
d get
d put
d add_v
d sub_v
d mul_v
d div_v
d mod_v
d eq_v
d lt_v
d jump
d ifzero
d invoke
d ret_v
d read_v
d write_v
d dup_v
d drop_v
d print_v
d halt
d bad
d err_v
d read_fd
d tload
d tstore
d fd_dynamic
d dynhalt
d next
d trap
.ifdef GUI
d gfx_open
d gfx_pixel
d gfx_present
d gfx_key
d gfx_ticks
d gfx_wait
d gfx_hash
d gfx_close
.else
.rept 8
d trap
.endr
.endif
d file_open_r
d file_create
d file_write
d file_close
d file_read_block
d file_write_block
d xor_v
d iadd_v
d isub_v
d imul_v
d idiv_v
d imod_v
d ilt_v
d iprint_v
d fadd_v
d fsub_v
d fmul_v
d fdiv_v
d flt_v
d feq_v
d fprint_v
d itof_v
d ftoi_v
d utof_v
d ftou_v
.ifdef KUN_SYSTEM
/* Internal exits from register-allocated code, never valid CHV1 opcodes. */
d .signed_overflow
d .division_zero
d .remainder_zero
d .float_nonfinite
d done
.include "seed/kfc_abi.inc"
.endif
.section .bss
.align 16
code: .skip CAP*5+5
loops: .skip CAP*4
verify_stack: .skip CAP*4
stack: .skip STACK*8
returns: .skip STACK*8
.ifdef KUN_WIDE_RUNTIME
heap: .skip 34603008*8
.else
heap: .skip HEAP*8
.endif
tape: .skip TAPE*8
program: .skip 8
input_fd: .skip 8
trace_enabled: .skip 8
native_base: .skip 8
native_len: .skip 8
native_hash_expected: .skip 8
depth: .skip 8
readpos: .skip 8
readlen: .skip 8
readbuf: .skip 8192
buf: .skip 32
pathbuf: .skip 4096
blockbuf: .skip 65536
.ifdef KUN_SYSTEM
compact_native: .skip 1
.align 16
/* A separate checked return stack with native continuations. */
native_state: .skip STACK*8+8
.endif
.section .note.GNU-stack,"",@progbits
