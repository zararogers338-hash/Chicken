/* std.os, Linux x86-64. Only copy the requested argument or environment
 * value into the checked byte buffer. Environment names are case sensitive. */
.section .text
system_os:
 cmp eax,0
 je .Los_pid
 cmp eax,1
 je .Los_argc
 cmp eax,2
 je .Los_arg
 cmp eax,3
 je .Los_env
 cmp eax,4
 je .Los_cwd
 cmp eax,7
 je .Los_sleep
 /* Clock 0 is Unix time, clock 1 is monotonic. */
 sub eax,5
 mov edi,eax
 sub rsp,16
 mov rsi,rsp
 mov eax,228
 syscall
 test rax,rax
 js .Los_clock_err
 mov rax,[rsp+8]
 xor edx,edx
 mov ecx,1000000
 div rcx
 imul rdi,[rsp],1000
 add rax,rdi
.Los_clock_err:
 add rsp,16
 jmp .Los_result
.Los_sleep:
 mov eax,edi
 xor edx,edx
 mov ecx,1000
 div ecx
 imul rdx,rdx,1000000
 push rdx
 push rax
.Los_retry:
 mov rdi,rsp
 mov rsi,rsp
 mov eax,35
 syscall
 cmp rax,-4
 je .Los_retry
 add rsp,16
 jmp .Los_result
.Los_pid:
 mov eax,39
 syscall
 jmp .Los_result
.Los_argc:
 mov rax,[rip+system_count]
 jmp .Los_result
.Los_arg:
 cmp rdi,[rip+system_count]
 jae .Los_missing
 mov rcx,[rip+system_args]
 mov r8,[rcx+rdi*8]
 jmp .Los_copy
.Los_env:
 test edi,edi
 jz .Los_bad
 cmp rdi,rdx
 ja .Los_bad
 xor ecx,ecx
.Los_checkkey:
 cmp byte ptr [rsi+rcx],0
 je .Los_bad
 cmp byte ptr [rsi+rcx],61
 je .Los_bad
 inc ecx
 cmp ecx,edi
 jb .Los_checkkey
 mov r9,[rip+system_env]
.Los_entry:
 mov r8,[r9]
 test r8,r8
 jz .Los_missing
 add r9,8
 xor ecx,ecx
.Los_key:
 mov al,[rsi+rcx]
 cmp al,[r8+rcx]
 jne .Los_entry
 inc ecx
 cmp ecx,edi
 jb .Los_key
 cmp byte ptr [r8+rcx],61
 jne .Los_entry
 lea r8,[r8+rcx+1]
.Los_copy:
 xor eax,eax
.Los_next:
 mov cl,[r8+rax]
 test cl,cl
 jz .Los_count
 cmp rax,rdx
 jae .Los_long
 mov [rsi+rax],cl
 inc rax
 jmp .Los_next
.Los_cwd:
 mov rdi,rsi
 mov rsi,rdx
 mov eax,79
 syscall
 test rax,rax
 js .Los_result
 dec rax
.Los_count:
 mov rdx,rax
 ret
.Los_bad:
 mov rax,-22
 jmp .Los_result
.Los_missing:
 mov rax,-2
 jmp .Los_result
.Los_long:
 mov rax,-34
.Los_result:
 xor edx,edx
 ret
