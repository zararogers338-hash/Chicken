/* Kun 0.19 | Linux x86-64. The original seed excludes this file.
 * VM: egg-system [--trace|--debug] PROGRAM [ARG ...]
 * ELF: argv[0] names the user program. Both report argv[1:] to Kun. */
.section .bss
.align 8
system_env: .skip 8
system_args: .skip 8
system_count: .skip 8
system_debug: .skip 1
.section .text
system_start:
 mov rax,[rsp]
 lea rcx,[rsp+rax*8+16]
 mov [rip+system_env],rcx
.ifdef KUN_EMBEDDED
 dec rax
 mov [rip+system_count],rax
 lea rcx,[rsp+16]
 mov [rip+system_args],rcx
 jmp embedded
.else
 cmp rax,2
 jb usage
 lea rcx,[rsp+16]
 mov rdi,[rcx]
 cmp byte ptr [rdi],45
 jne .Lsy_file
 cmp byte ptr [rdi+1],45
 jne .Lsy_file
 mov rdx,0x0065636172742d2d
 cmp qword ptr [rdi],rdx
 jne .Lsy_debug
 mov byte ptr [rip+trace_enabled],1
 jmp .Lsy_flag
.Lsy_debug:
 mov rdx,0x0067756265642d2d
 cmp qword ptr [rdi],rdx
 jne .Lsy_file
 mov byte ptr [rip+system_debug],1
.Lsy_flag:
 cmp rax,3
 jb usage
 dec rax
 add rcx,8
 mov rdi,[rcx]
.Lsy_file:
 sub rax,2
 mov [rip+system_count],rax
 add rcx,8
 mov [rip+system_args],rcx
 jmp arg_open
.endif

/* FREADN: 0x4b55_0000 + operation * 65536 + parameter. The ordinary
 * descriptor ABI remains 0..1023. Buffer offsets are guest cell indices. */
system_io:
 cmp rdi,0x4bb40000
 jae trap
 cmp rdx,65536
 ja trap
 check_indirect r8
 jae trap
 lea rax,[r8+rdx]
 check_indirect rax
 ja trap
 lea r9,[rbp+r8*8]
 lea rsi,[rip+blockbuf]
 xor ecx,ecx
 pack_cells14 rdx
.Lsy_pack:
 cmp rcx,rdx
 jae .Lsy_dispatch
 mov rax,[r9+rcx*8]
 cmp rax,255
 ja trap
 mov [rsi+rcx],al
 inc rcx
 jmp .Lsy_pack
.Lsy_dispatch:
 push rdx
 push r9
 mov eax,edi
 shr eax,16
 sub eax,0x4b55
 and edi,65535
 cmp eax,8
 jb .Lsy_os
 cmp eax,16
 jb .Lsy_fs
 cmp eax,32
 jb .Lsy_net
 cmp eax,40
 jae .Lsy_services
 cmp eax,32
 jne .Lsy_task
 /* Stop the numerical pool before fork. Preserve operation, handle,
  * packet and capacity for the task dispatcher. */
 push rax
 push rdi
 push rsi
 push rdx
 call k27_pause
 pop rdx
 pop rsi
 pop rdi
 pop rax
.Lsy_task:
 call system_task
 jmp .Lsy_return
.Lsy_services:
 /* System V ABI: (op, param, buffer, capacity). The two-word return
  * structure uses rax for the result and rdx for bytes to copy back.
  * The original process stack is aligned and both saved words stay live. */
 mov rcx,rdx
 mov rdx,rsi
 mov esi,edi
 mov edi,eax
 cmp eax,94
 je .Lsy_table
 cmp eax,93
 je .Lsy_num
 cmp eax,75
 jae .Lsy_dataset
 cmp eax,73
 jae .Lsy_json
 cmp eax,72
 je .Lsy_async
 cmp eax,64
 jae .Lsy_ffi
 cmp eax,48
 jae .Lsy_sql
 call kun_regex
 jmp .Lsy_return
.Lsy_num:
 call kun_num
 jmp .Lsy_return
.Lsy_table:
 call kun_table
 jmp .Lsy_return
.Lsy_dataset:
 call kun_dataset
 jmp .Lsy_return
.Lsy_json:
 call kun_json
 jmp .Lsy_return
.Lsy_async:
 call kun_async
 jmp .Lsy_return
.Lsy_ffi:
 call kun_ffi
 jmp .Lsy_return
.Lsy_sql:
 call kun_db
 jmp .Lsy_return
.Lsy_fs:
 call system_fs
 jmp .Lsy_return
.Lsy_net:
 call system_net
 jmp .Lsy_return
.Lsy_os:
 call system_os
.Lsy_return:
 pop r9
 pop rcx
 cmp rdx,rcx
 ja trap
 lea rsi,[rip+blockbuf]
 xor ecx,ecx
 unpack_cells14 rdx
.Lsy_unpack:
 cmp rcx,rdx
 jae .Lsy_end
 movzx edi,byte ptr [rsi+rcx]
 mov [r9+rcx*8],rdi
 inc rcx
 jmp .Lsy_unpack
.Lsy_end:
 pushv rax
 jmp next

.include "seed/os18.inc"
.include "seed/fs18.inc"
.include "seed/net18.inc"
.include "seed/task18.inc"
.section .text
