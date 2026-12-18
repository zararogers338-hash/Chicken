/* Linux x86-64 filesystem services. No user pointers enter the kernel.
 * eax: 8 kind, 9 regular file size, 10 open regular, 11 mkdir, 12 unlink,
 *      13 rmdir, 14 rename without replacement.
 * rsi: path including its terminating NUL; rdx: size in bytes. For rename
 * pass two adjacent, separately terminated paths; edi holds the second offset.
 * Never copy host bytes back to the VM. Return an integer or negative errno. */
.section .text
system_fs:
 cmp rdx,8192
 ja .Lfs_invalid
 cmp eax,14
 je .Lfs_rename
 call .Lfs_validate
 jc .Lfs_invalid
 cmp eax,8
 je .Lfs_stat
 cmp eax,9
 je .Lfs_stat
 cmp eax,10
 je .Lfs_open
 mov rdi,rsi
 cmp eax,11
 je .Lfs_mkdir
 cmp eax,12
 je .Lfs_unlink
 cmp eax,13
 jne .Lfs_invalid
 mov eax,84                       /* rmdir */
 jmp .Lfs_simple

.Lfs_mkdir:
 mov eax,83                       /* mkdir */
 mov esi,448                      /* 0700, before umask */
 jmp .Lfs_simple
.Lfs_unlink:
 mov eax,87                       /* unlink, never recursive */
.Lfs_simple:
 syscall
 jmp .Lfs_done

/* Validate the full span even for handwritten FREADN requests. */
.Lfs_validate:
 cmp edx,2
 jb .Lfs_bad_path
 cmp edx,4096
 ja .Lfs_bad_path
 cmp byte ptr [rsi+rdx-1],0
 jne .Lfs_bad_path
 cmp edx,2
 je .Lfs_scan
 cmp byte ptr [rsi+rdx-2],47
 je .Lfs_bad_path                 /* no trailing slash except root */
.Lfs_scan:
 lea rcx,[rdx-1]
.Lfs_next:
 cmp byte ptr [rsi+rcx-1],0
 je .Lfs_bad_path
 dec rcx
 jne .Lfs_next
 clc
 ret
.Lfs_bad_path:
 stc
 ret

.Lfs_stat:
 mov r8d,eax
 mov rdi,rsi
 sub rsp,144
 mov rsi,rsp
 mov eax,6                        /* lstat, never follow final symlink */
 syscall
 test rax,rax
 js .Lfs_stat_end
 mov eax,[rsp+24]                 /* st_mode */
 and eax,0xf000
 cmp r8d,8
 je .Lfs_stat_end
 cmp eax,0x8000
 jne .Lfs_not_regular
 mov rax,[rsp+48]                 /* st_size */
 jmp .Lfs_stat_end
.Lfs_not_regular:
 mov rax,-22
.Lfs_stat_end:
 add rsp,144
 jmp .Lfs_done

.Lfs_open:
 /* CLOEXEC, NOFOLLOW, NOCTTY, NONBLOCK; reject non-regular files below. */
 mov edx,0xa0900
 test edi,edi
 jz .Lfs_get_fd
 cmp edi,1
 je .Lfs_append
 cmp edi,2
 jne .Lfs_invalid
 or edx,0xc1                      /* WRONLY | CREAT | EXCL */
 jmp .Lfs_get_fd
.Lfs_append:
 or edx,0x401                     /* WRONLY | APPEND, existing file only */
.Lfs_get_fd:
 mov r10d,384                     /* 0600, before umask */
 mov edi,-100                     /* AT_FDCWD */
 mov eax,257                      /* openat */
 syscall
 cmp rax,-4
 je .Lfs_get_fd
 test rax,rax
 js .Lfs_done
 mov rdi,rax
 cmp eax,3
 jae .Lfs_check_fd
 /* Never leak a newly acquired descriptor in a reserved stdio slot. */
 mov eax,72                       /* fcntl F_DUPFD_CLOEXEC */
 mov esi,1030
 mov edx,3
 syscall
 mov r8,rax
 mov eax,3
 syscall
 mov rax,r8
 test rax,rax
 js .Lfs_done
 mov rdi,rax
.Lfs_check_fd:
 mov r8,-24                       /* EMFILE, VM descriptors are <= 1023 */
 cmp edi,1023
 ja .Lfs_close_error
 sub rsp,144
 mov rsi,rsp
 mov eax,5                        /* fstat the acquired fd, not a path */
 syscall
 mov edx,[rsp+24]
 add rsp,144
 mov r8,rax
 test rax,rax
 js .Lfs_close_error
 and edx,0xf000
 cmp edx,0x8000
 mov r8,-22
 jne .Lfs_close_error
 mov rax,rdi
 jmp .Lfs_done
.Lfs_close_error:
 mov eax,3
 syscall
 mov rax,r8
 jmp .Lfs_done

.Lfs_rename:
 cmp edi,edx
 jae .Lfs_invalid
 mov r9d,edx
 mov edx,edi
 call .Lfs_validate
 jc .Lfs_invalid
 mov r8,rsi
 add rsi,rdx
 sub r9d,edx
 mov edx,r9d
 call .Lfs_validate
 jc .Lfs_invalid
 mov r10,rsi
 mov rsi,r8
 mov edi,-100
 mov edx,-100
 mov r8d,1                        /* RENAME_NOREPLACE */
 mov eax,316                      /* renameat2 */
 syscall
 jmp .Lfs_done
.Lfs_invalid:
 mov rax,-22
.Lfs_done:
 xor edx,edx
 ret
