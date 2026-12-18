/* Linux x86-64 TCP channel for std.net. The system dispatcher checks and packs
 * the guest bytes before this call. No guest value is used as a host pointer.
 * eax = operation, edi = port or fd, rsi = blockbuf, rdx = byte capacity.
 * Return rax = result or negative errno, rdx = bytes written to blockbuf.
 * Stack: +0 op, +4 argument, +8 base, +16 capacity, +24 sockaddr_in,
 * +40 socklen, +44 SO_TYPE, +48 timeval, +64 new fd, +72 progress. */
.section .text
system_net:
 sub rsp,88
 mov [rsp],eax
 mov [rsp+4],edi
 mov [rsp+8],rsi
 mov [rsp+16],rdx
 mov qword ptr [rsp+72],0
 cmp eax,16
 je .Lnet_create
 cmp eax,17
 je .Lnet_create
 cmp eax,18
 jb .Lnet_noop
 cmp eax,25
 ja .Lnet_noop
 cmp edi,3
 jb .Lnet_badfd
 cmp edi,1023
 ja .Lnet_badfd
 /* Reject foreign descriptor kinds before using or closing them. */
 mov dword ptr [rsp+40],16
 lea rsi,[rsp+24]
 lea rdx,[rsp+40]
 mov eax,51                        /* getsockname */
 syscall
 test rax,rax
 js .Lnet_done
 cmp dword ptr [rsp+40],16
 jne .Lnet_wrongtype
 cmp word ptr [rsp+24],2
 jne .Lnet_wrongtype
 mov dword ptr [rsp+40],4
 mov esi,1
 mov edx,3
 lea r10,[rsp+44]
 lea r8,[rsp+40]
 mov eax,55                        /* getsockopt(SO_TYPE) */
 syscall
 test rax,rax
 js .Lnet_done
 cmp dword ptr [rsp+44],1
 jne .Lnet_wrongtype
 mov eax,[rsp]
 cmp eax,18
 je .Lnet_port
 cmp eax,19
 je .Lnet_accept
 cmp eax,20
 je .Lnet_io
 cmp eax,21
 je .Lnet_io
 cmp eax,22
 je .Lnet_io
 cmp eax,23
 je .Lnet_close
 cmp eax,24
 je .Lnet_timeout
 mov esi,1                         /* shutdown(SHUT_WR) */
 mov eax,48
 syscall
 jmp .Lnet_done

.Lnet_create:
 mov qword ptr [rsp+24],2
 mov qword ptr [rsp+32],0
 mov eax,edi
 xchg al,ah
 mov [rsp+26],ax                   /* htons(port) */
 mov dword ptr [rsp+28],0x0100007f /* listen only on 127.0.0.1 */
 cmp dword ptr [rsp],16
 je .Lnet_make_socket
 test edi,edi
 jz .Lnet_invalid
 cmp rdx,4
 jne .Lnet_invalid
 mov eax,[rsi]
 mov [rsp+28],eax
.Lnet_make_socket:
 mov edi,2
 mov esi,0x80001                   /* SOCK_STREAM | SOCK_CLOEXEC */
 mov edx,6
 mov eax,41                        /* socket */
 syscall
 jmp .Lnet_configure
.Lnet_accept:
 xor esi,esi
 xor edx,edx
 mov r10d,0x80000
 mov eax,288                       /* accept4 */
 syscall
 cmp rax,-4
 je .Lnet_accept
.Lnet_configure:
 test rax,rax
 js .Lnet_done
 mov [rsp+64],eax
 cmp eax,3
 jb .Lnet_toomany
 cmp eax,1023
 ja .Lnet_toomany
 mov edi,eax
 mov eax,5000
 call .Lnet_set_times
 test rax,rax
 js .Lnet_abandon
 cmp dword ptr [rsp],19
 je .Lnet_created
 lea rsi,[rsp+24]
 mov edx,16
 cmp dword ptr [rsp],16
 je .Lnet_bind
 mov eax,42                        /* connect */
 syscall
 cmp rax,-115                      /* timeout from blocking SO_SNDTIMEO */
 jne .Lnet_check
 mov rax,-110
 jmp .Lnet_abandon
.Lnet_bind:
 mov eax,49
 syscall
 test rax,rax
 js .Lnet_abandon
 mov esi,64
 mov eax,50                        /* listen */
 syscall
.Lnet_check:
 test rax,rax
 js .Lnet_abandon
.Lnet_created:
 mov eax,[rsp+64]
 jmp .Lnet_done
.Lnet_toomany:
 mov rax,-24
.Lnet_abandon:
 mov r8,rax
 mov edi,[rsp+64]
 mov eax,3
 syscall
 mov rax,r8
 jmp .Lnet_done

.Lnet_port:
 movzx eax,word ptr [rsp+26]
 xchg al,ah
 jmp .Lnet_done
.Lnet_close:
 mov eax,3
 syscall
 jmp .Lnet_done
.Lnet_timeout:
 cmp qword ptr [rsp+16],2
 jne .Lnet_invalid
 mov rsi,[rsp+8]
 movzx eax,word ptr [rsi]
 test eax,eax
 jz .Lnet_invalid
 cmp eax,60000
 ja .Lnet_invalid
 call .Lnet_set_times
 jmp .Lnet_done

/* eax positive milliseconds, edi socket. Account for the saved return PC. */
.Lnet_set_times:
 xor edx,edx
 mov ecx,1000
 div ecx
 mov [rsp+56],rax
 imul edx,edx,1000
 mov [rsp+64],rdx
 lea r10,[rsp+56]
 mov r8d,16
 mov esi,1
 mov edx,20                        /* SO_RCVTIMEO */
 mov eax,54
 syscall
 test rax,rax
 js .Lnet_times_done
 mov edx,21                        /* SO_SNDTIMEO */
 mov eax,54
 syscall
.Lnet_times_done:
 ret

.Lnet_io:
 mov rdx,[rsp+16]
 mov rsi,[rsp+8]
 mov rax,[rsp+72]
 cmp rax,rdx
 je .Lnet_complete
 sub rdx,rax
 add rsi,rax
 xor r8d,r8d
 xor r9d,r9d
 xor r10d,r10d
 mov eax,45                        /* recvfrom */
 cmp dword ptr [rsp],20
 jne .Lnet_transfer
 mov r10d,0x4000                   /* MSG_NOSIGNAL */
 mov eax,44                        /* sendto */
.Lnet_transfer:
 syscall
 cmp rax,-4
 je .Lnet_io
 test rax,rax
 js .Lnet_done
 add [rsp+72],rax
 cmp dword ptr [rsp],21            /* recv: one successful read, incl. EOF */
 je .Lnet_complete
 test rax,rax
 jnz .Lnet_io
 mov rax,-61                       /* ENODATA: short frame on EOF */
 jmp .Lnet_done
.Lnet_complete:
 mov rax,[rsp+72]
 cmp dword ptr [rsp],20
 je .Lnet_done
 mov rdx,rax
 add rsp,88
 ret

.Lnet_wrongtype:
 mov rax,-95
 jmp .Lnet_done
.Lnet_invalid:
 mov rax,-22
 jmp .Lnet_done
.Lnet_badfd:
 mov rax,-9
 jmp .Lnet_done
.Lnet_noop:
 mov rax,-38
.Lnet_done:
 xor edx,edx
 add rsp,88
 ret
