/* Optional system SDL2 device shim. Fixed 640x480 ARGB8888, no game logic. */
.section .text
gfx_open:
 cmp qword ptr [rip+gw],0
 jne .open_yes
 mov edi,32
 call SDL_Init@PLT
 test eax,eax
 js .open_no
 lea rdi,[rip+gtitle]
 mov esi,0x2fff0000
 mov edx,0x2fff0000
 mov ecx,640
 mov r8d,480
 mov r9d,4
 call SDL_CreateWindow@PLT
 test rax,rax
 jz .open_cleanup
 mov [rip+gw],rax
 mov rdi,rax
 mov esi,-1
 mov edx,1
 call SDL_CreateRenderer@PLT
 test rax,rax
 jz .open_cleanup
 mov [rip+gr],rax
 mov rdi,rax
 mov esi,0x16362004
 mov edx,1
 mov ecx,640
 mov r8d,480
 call SDL_CreateTexture@PLT
 test rax,rax
 jz .open_cleanup
 mov [rip+gtexture],rax
.open_yes:
 mov eax,1
 pushv rax
 jmp next
.open_cleanup:
 call release_window
.open_no:
 xor eax,eax
 pushv rax
 jmp next
gfx_pixel:
 popv rcx
 popv rdx
 popv rax
 cmp rax,640
 jae trap
 cmp rdx,480
 jae trap
 imul rdx,640
 add rdx,rax
 lea rax,[rip+frame_pixels]
 mov [rax+rdx*4],ecx
 jmp next
gfx_present:
 mov rdi,[rip+gtexture]
 test rdi,rdi
 jz trap
 xor esi,esi
 lea rdx,[rip+frame_pixels]
 mov ecx,2560
 call SDL_UpdateTexture@PLT
 test eax,eax
 js trap
 mov rdi,[rip+gr]
 mov rsi,[rip+gtexture]
 xor edx,edx
 xor ecx,ecx
 call SDL_RenderCopy@PLT
 test eax,eax
 js trap
 mov rdi,[rip+gr]
 call SDL_RenderPresent@PLT
 jmp next
gfx_key:
 lea rdi,[rip+gxevent]
 call SDL_PollEvent@PLT
 test eax,eax
 jz .no_key
 mov eax,[rip+gxevent]
 cmp eax,0x100
 je .quit_ev
 cmp eax,0x300
 je .keydown
 cmp eax,0x301
 jne gfx_key
 mov eax,[rip+gxevent+20]
 and eax,0xffff
 or eax,0x10000
 jmp .event
.keydown:
 cmp byte ptr [rip+gxevent+13],0
 jne gfx_key
 mov eax,[rip+gxevent+20]
 jmp .event
.quit_ev:
 mov eax,256
 jmp .event
.no_key:
 xor eax,eax
.event:
 pushv rax
 jmp next
gfx_ticks:
 mov eax,228
 mov edi,1
 lea rsi,[rip+gtime]
 syscall
 test eax,eax
 js trap
 mov r8,[rip+gtime]
 imul r8,1000
 mov rax,[rip+gtime+8]
 xor edx,edx
 mov ecx,1000000
 div rcx
 add rax,r8
 pushv rax
 jmp next
gfx_wait:
 popv rdi
 cmp rdi,60000
 ja trap
 call SDL_Delay@PLT
 jmp next
gfx_hash:
 mov rax,0xcbf29ce484222325
 mov r8,0x100000001b3
 lea r9,[rip+frame_pixels]
 mov ecx,1228800
.hash_loop:
 movzx edx,byte ptr [r9]
 xor rax,rdx
 imul rax,r8
 inc r9
 dec ecx
 jnz .hash_loop
 pushv rax
 jmp next
gfx_close:
 call release_window
 jmp next
release_window:
 sub rsp,8
 mov rdi,[rip+gtexture]
 test rdi,rdi
 jz .release_renderer
 call SDL_DestroyTexture@PLT
 mov qword ptr [rip+gtexture],0
.release_renderer:
 mov rdi,[rip+gr]
 test rdi,rdi
 jz .release_w
 call SDL_DestroyRenderer@PLT
 mov qword ptr [rip+gr],0
.release_w:
 mov rdi,[rip+gw]
 test rdi,rdi
 jz .release_sdl
 call SDL_DestroyWindow@PLT
 mov qword ptr [rip+gw],0
.release_sdl:
 call SDL_Quit@PLT
 add rsp,8
 ret
.section .rodata
gtitle: .asciz "Chicken | The Creator Eater"
.section .bss
.align 16
gw: .skip 8
gr: .skip 8
gtexture: .skip 8
gtime: .skip 16
gxevent: .skip 64
frame_pixels: .skip 1228800
