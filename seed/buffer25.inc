/* Only for the two compiler stages. Batch single-byte writes without
 * altering application or standard stream semantics in ordinary programs. */
.section .bss
.align 16
tool_count: .skip 8
tool_data: .skip 32768
.section .text
tool_write:
 push rax
 push rcx
 push rdi
 push rsi
 push rdx
 mov rax,[rip+tool_count]
 lea rcx,[rax+rdx]
 cmp rcx,32768
 jbe .Lroom
 call tool_flush
 xor eax,eax
.Lroom:
 cmp rdx,32768
 ja .Lio_fail
 lea rdi,[rip+tool_data]
 add rdi,rax
 add rax,rdx
 mov [rip+tool_count],rax
 cmp edx,1
 je .Lbyte
 mov rcx,rdx
 rep movsb
 jmp .Lwrote
.Lbyte:
 mov al,[rsi]
 mov [rdi],al
.Lwrote:
 pop rdx
 pop rsi
 pop rdi
 pop rcx
 pop rax
 ret

tool_flush:
 cmp qword ptr [rip+tool_count],0
 je .Lempty
 push rax
 push rcx
 push rdi
 push rsi
 push rdx
 push r11
 mov rdx,[rip+tool_count]
 lea rsi,[rip+tool_data]
 mov edi,1
.Lagain:
 mov eax,1
 syscall
 cmp rax,-4
 je .Lagain
 test rax,rax
 jle .Lio_fail
 add rsi,rax
 sub rdx,rax
 jnz .Lagain
 mov [rip+tool_count],rdx
 pop r11
 pop rdx
 pop rsi
 pop rdi
 pop rcx
 pop rax
.Lempty:
 ret
.Lio_fail:
 mov edi,74
 mov eax,60
 syscall
