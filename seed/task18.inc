/* std.task for the Linux x86-64 system image.
 * Private child and endpoint tables are copied on fork. The child inherits
 * open channels, never the right to join unrelated workers.
 * Request: eax op, edi endpoint, rsi packed buffer, rdx byte count.
 * Reply: rax result or -errno, rdx bytes to copy back.
 */
.section .bss
.align 8
task18_children: .skip 32*4
task18_channels: .skip 64*8   /* fd, generation-tagged token */
task18_worker: .skip 1

.section .text
system_task:
 cmp eax,32
 je .Lt18_fork
 cmp eax,33
 je .Lt18_join
 cmp eax,34
 je .Lt18_try_join
 cmp eax,35
 je .Lt18_pair
 cmp eax,36
 jb .Lt18_invalid
 cmp eax,38
 ja .Lt18_invalid
 /* The low six bits index a table, never an arbitrary descriptor. */
 mov r8d,edi
 and r8d,63
 lea r9,[rip+task18_channels]
 lea r8,[r9+r8*8]
 cmp [r8+4],edi
 jne .Lt18_badfd
 mov edi,[r8]
 test edi,edi
 jz .Lt18_badfd
 cmp eax,36
 je .Lt18_send
 cmp eax,37
 je .Lt18_recv
 mov dword ptr [r8],0
 mov eax,3                       /* close, never retry a released fd */
 syscall
 jmp .Lt18_return

.Lt18_fork:
 cmp byte ptr [rip+system_debug],0
 jne .Lt18_unsupported
 cmp byte ptr [rip+task18_worker],0
 jne .Lt18_unsupported
 lea r8,[rip+task18_children]
 lea r9,[r8+32*4]
.Lt18_free:
 cmp dword ptr [r8],0
 je .Lt18_start
 add r8,4
 cmp r8,r9
 jb .Lt18_free
 mov rax,-11                      /* EAGAIN: join a worker first */
 jmp .Lt18_return
.Lt18_start:
 mov eax,57                       /* fork */
 syscall
 test rax,rax
 js .Lt18_return
 jz .Lt18_child
 mov [r8],eax
 jmp .Lt18_return
.Lt18_child:
 mov byte ptr [rip+task18_worker],1
 mov qword ptr [rip+readpos],0   /* do not replay the parent's input buffer */
 mov qword ptr [rip+readlen],0
 lea rdi,[rip+task18_children]
 mov ecx,16
 rep stosq
 jmp .Lt18_return

.Lt18_join:
 xor r9d,r9d
 jmp .Lt18_wait
.Lt18_try_join:
 mov r9d,1                        /* WNOHANG */
.Lt18_wait:
 cmp rdx,4
 jne .Lt18_invalid
 mov edi,[rsi]                    /* positive pid, all 32 bits */
 test edi,edi
 jle .Lt18_invalid
 lea r8,[rip+task18_children]
 lea r10,[r8+32*4]
.Lt18_find:
 cmp [r8],edi
 je .Lt18_waitpid
 add r8,4
 cmp r8,r10
 jb .Lt18_find
 mov rax,-10                      /* ECHILD */
 jmp .Lt18_return
.Lt18_waitpid:
 mov eax,61                       /* wait4, status in host scratch buffer */
 mov edx,r9d
 xor r10d,r10d
 syscall
 cmp rax,-4
 je .Lt18_waitpid
 cmp rax,-10
 jne .Lt18_waitret
 mov dword ptr [r8],0             /* inherited SIGCHLD=SIG_IGN */
.Lt18_waitret:
 test rax,rax
 js .Lt18_return
 jz .Lt18_busy
 mov dword ptr [r8],0
 movzx eax,byte ptr [rsi]
 and eax,127
 jnz .Lt18_signal
 movzx eax,byte ptr [rsi+1]
 jmp .Lt18_return
.Lt18_signal:
 add eax,128
 jmp .Lt18_return
.Lt18_busy:
 mov rax,-11
 jmp .Lt18_return

.Lt18_pair:
 lea rsi,[rip+task18_channels]
 xor r8d,r8d
.Lt18_first:
 cmp dword ptr [rsi+r8*8],0
 je .Lt18_free1
 inc r8d
 cmp r8d,63
 jb .Lt18_first
 jmp .Lt18_full
.Lt18_free1:
 lea r9d,[r8+1]
.Lt18_second:
 cmp dword ptr [rsi+r9*8],0
 je .Lt18_free2
 inc r9d
 cmp r9d,64
 jb .Lt18_second
 jmp .Lt18_full
.Lt18_free2:
 sub rsp,8
 mov eax,53                       /* socketpair(AF_UNIX, SOCK_SEQPACKET|CLOEXEC) */
 mov edi,1
 mov esi,0x80005
 xor edx,edx
 mov r10,rsp
 syscall
 pop rcx
 test rax,rax
 js .Lt18_return
 mov rdx,rcx
 shr rdx,32
 cmp ecx,3
 jb .Lt18_reject
 cmp edx,3
 jb .Lt18_reject
 lea rsi,[rip+task18_channels]
 mov [rsi+r8*8],ecx
 mov [rsi+r9*8],edx
 /* Endpoint zero and raw Chicken file descriptors 0..1023 are reserved.
    Advancing the generation invalidates stale handles on slot reuse. */
 mov edi,r8d
 call .Lt18_token
 mov r10d,eax
 mov edi,r9d
 call .Lt18_token
 shl eax,16
 or eax,r10d
 jmp .Lt18_return
.Lt18_token:
 mov eax,[rsi+rdi*8+4]
 add eax,64
 and eax,0xffc0
 cmp eax,1024
 jae .Lt18_gen
 mov eax,1024
.Lt18_gen:
 or eax,edi
 mov [rsi+rdi*8+4],eax
 ret
.Lt18_reject:
 mov edi,ecx
 mov eax,3
 syscall
 mov edi,edx
 mov eax,3
 syscall
.Lt18_full:
 mov rax,-24                      /* EMFILE */
 jmp .Lt18_return

.Lt18_send:
 test rdx,rdx
 jz .Lt18_invalid                 /* zero-length packet reserved for EOF */
 mov eax,44                       /* sendto */
 mov r10d,0x4000                  /* MSG_NOSIGNAL */
 xor r8d,r8d
 xor r9d,r9d
 syscall
 cmp rax,-4
 je .Lt18_send
 jmp .Lt18_return
.Lt18_recv:
 test rdx,rdx
 jz .Lt18_invalid
 mov eax,45                       /* recvfrom */
 mov r10d,0x20                    /* MSG_TRUNC: detect oversized packets */
 xor r8d,r8d
 xor r9d,r9d
 syscall
 cmp rax,-4
 je .Lt18_recv
 test rax,rax
 js .Lt18_return
 cmp rax,rdx
 ja .Lt18_too_big
 mov rdx,rax
 ret
.Lt18_too_big:
 mov rax,-90                      /* EMSGSIZE */
 jmp .Lt18_return
.Lt18_badfd:
 mov rax,-9                       /* EBADF */
 jmp .Lt18_return
.Lt18_unsupported:
 mov rax,-95                      /* EOPNOTSUPP */
 jmp .Lt18_return
.Lt18_invalid:
 mov rax,-22                      /* EINVAL */
.Lt18_return:
 xor edx,edx
 ret
