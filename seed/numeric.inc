/* Opcodes 62..79. All values occupy one existing u64 stack slot.
 * Preserve the CHN2 VM registers rbx, rbp, r12-r15 across dispatch.
 * No x87 temporaries, libc, or host decimal formatter. */
.section .text
.macro signed_binary name,op
\name:
 popv rdx
 popv rax
 \op rax,rdx
 jo .signed_overflow
 jmp number_push
.endm
signed_binary iadd_v,add
signed_binary isub_v,sub
signed_binary imul_v,imul
compare ilt_v,setl

idiv_v:
 xor r9d,r9d
 jmp .signed_divide
imod_v:
 mov r9d,1
.signed_divide:
 popv rcx
 popv rax
 test rcx,rcx
 jnz .signed_nonzero
 test r9d,r9d
 jnz .remainder_zero
 jmp .division_zero
.signed_nonzero:
 /* Check the one nonrepresentable quotient before idiv, even for %. */
 cmp rcx,-1
 jne .signed_safe
 mov rdx,0x8000000000000000
 cmp rax,rdx
 je .signed_overflow
.signed_safe:
 cqo
 idiv rcx
 test r9d,r9d
 cmovnz rax,rdx
number_push:
 pushv rax
 jmp next

iprint_v:
 popv rax
 test rax,rax
 jns print_value
 neg rax                         /* Unsigned magnitude includes 2^63. */
 push rax
 lea rsi,[rip+buf]
 mov byte ptr [rsi],'-'
 mov edx,1
 write_chars
 pop rax
 jmp print_value

/* Reject infinities and NaNs by exponent bits, before doing arithmetic
 * (including comparisons), and again on floating results. */
.macro require_finite
 mov rdx,rax
 shr rdx,52
 and edx,2047
 cmp edx,2047
 je .float_nonfinite
.endm
.macro float_pop reg
 popv rax
 require_finite
 movq \reg,rax
.endm
.macro float_binary name,op
\name:
 float_pop xmm1
 float_pop xmm0
 \op xmm0,xmm1
 jmp float_push
.endm
float_binary fadd_v,addsd
float_binary fsub_v,subsd
float_binary fmul_v,mulsd
fdiv_v:
 float_pop xmm1
 float_pop xmm0
 movq rax,xmm1
 add rax,rax                     /* Both +0 and -0 become zero. */
 jz .division_zero
 divsd xmm0,xmm1
float_push:
 movq rax,xmm0
 require_finite
 jmp number_push

.macro float_compare name,cond
\name:
 float_pop xmm1
 float_pop xmm0
 ucomisd xmm0,xmm1
 \cond al
 movzx eax,al
 jmp number_push
.endm
float_compare flt_v,setb
float_compare feq_v,sete

itof_v:
 popv rax
.signed_to_double:
 cvtsi2sd xmm0,rax
 jmp float_push
utof_v:
 popv rax
 test rax,rax
 jns .signed_to_double
 /* Convert half, keeping a sticky low bit so ties round correctly. */
 mov rcx,rax
 and ecx,1
 shr rax,1
 or rax,rcx
 cvtsi2sd xmm0,rax
 addsd xmm0,xmm0
 jmp float_push

ftoi_v:
 float_pop xmm0
 ucomisd xmm0,[rip+.double_min_i]
 jb .conversion_range
 ucomisd xmm0,[rip+.double_2p63]
 jae .conversion_range
.truncate_integer:
 cvttsd2si rax,xmm0
 jmp number_push
ftou_v:
 float_pop xmm0
 pxor xmm1,xmm1
 ucomisd xmm0,xmm1
 jb .conversion_range
 ucomisd xmm0,[rip+.double_2p64]
 jae .conversion_range
 ucomisd xmm0,[rip+.double_2p63]
 jb .truncate_integer
 subsd xmm0,[rip+.double_2p63]
 cvttsd2si rax,xmm0
 bts rax,63
 jmp number_push

/* FPRINT: exact base-10 expansion, then a single nearest-even rounding
 * to 15 significant digits. A finite binary64 is m * 2^e. For e < 0
 * expand m * 5^(-e) with decimal scale e. Even at e = -1074, m < 2^53
 * needs fewer than 770 decimal digits. Scratch is little-endian. */
fprint_v:
 popv rax
 require_finite
 lea rdi,[rip+buf]
 test rax,rax
 jns .fp_abs
 mov byte ptr [rdi],'-'
 inc rdi
 btr rax,63
.fp_abs:
 test rax,rax
 jnz .fp_nonzero
 mov word ptr [rdi],0x2e30      /* 0.0, preserving the sign of -0.0 */
 mov byte ptr [rdi+2],'0'
 add rdi,3
 jmp .fp_write
.fp_nonzero:
 push rdi
 mov r10,rax
 shr r10,52
 shl rax,12
 shr rax,12
 test r10d,r10d
 jz .fp_subnormal
 bts rax,52
 jmp .fp_unbias
.fp_subnormal:
 mov r10d,1
.fp_unbias:
 sub r10d,1075
 /* Cancel powers of two before the decimal expansion. */
 bsf rcx,rax
 shr rax,cl
 add r10d,ecx
 xor r11d,r11d                 /* decimal scale */
 mov edi,2
 test r10d,r10d
 jns .fp_seed
 mov r11d,r10d
 neg r10d
 mov edi,5
.fp_seed:
 lea rsi,[rip+.fp_digits]
 xor r8d,r8d
 mov ecx,10
.fp_mantissa:
 xor edx,edx
 div rcx
 mov [rsi+r8],dl
 inc r8d
 test rax,rax
 jnz .fp_mantissa

/* Multiply in chunks to avoid one pass per exponent bit. Each factor is
 * <= 200,000,000 so 9*factor + carry fits in a 32-bit unsigned word. */
.fp_chunk:
 test r10d,r10d
 jz .fp_round
 mov r9d,1
.fp_factor:
 imul r9d,edi
 dec r10d
 jz .fp_multiply
 cmp r9d,40000000
 jb .fp_factor
.fp_multiply:
 xor ecx,ecx
 xor eax,eax
.fp_mul_digit:
 movzx edx,byte ptr [rsi+rcx]
 imul edx,r9d
 add eax,edx
 xor edx,edx
 div dword ptr [rip+.ten]
 mov [rsi+rcx],dl
 inc ecx
 cmp ecx,r8d
 jb .fp_mul_digit
.fp_carry:
 test eax,eax
 jz .fp_chunk
 xor edx,edx
 div dword ptr [rip+.ten]
 mov [rsi+r8],dl
 inc r8d
 jmp .fp_carry

.fp_round:
 pop rdi
 lea r9d,[r8-15]              /* lowest retained digit */
 test r9d,r9d
 jg .fp_discard
 xor r9d,r9d
 jmp .fp_rounded
.fp_discard:
 mov ecx,r9d
 cmp byte ptr [rsi+rcx-1],5
 jb .fp_rounded
 ja .fp_increment
 test byte ptr [rsi+rcx],1
 jnz .fp_increment
 dec ecx
.fp_tie:
 test ecx,ecx
 jz .fp_rounded
 dec ecx
 cmp byte ptr [rsi+rcx],0
 je .fp_tie
.fp_increment:
 mov ecx,r9d
.fp_round_up:
 inc byte ptr [rsi+rcx]
 cmp byte ptr [rsi+rcx],10
 jb .fp_rounded
 mov byte ptr [rsi+rcx],0
 inc ecx
 cmp ecx,r8d
 jb .fp_round_up
 mov byte ptr [rsi+r8],1
 inc r8d
.fp_rounded:
 dec r8d                      /* most significant digit's index */
 add r11d,r8d                 /* exponent of the leading decimal digit */
.fp_trim:
 cmp byte ptr [rsi+r9],0
 jne .fp_style
 inc r9d
 jmp .fp_trim
.fp_style:
 xor r10d,r10d
 cmp r11d,-4
 jl .fp_scientific
 cmp r11d,15
 jl .fp_fixed
.fp_scientific:
 mov r10d,r11d
 xor r11d,r11d
.fp_fixed:
 test r11d,r11d
 jns .fp_integer
 mov byte ptr [rdi],'0'
 inc rdi
 jmp .fp_dot
.fp_integer:
 mov al,'0'
 test r8d,r8d
 js .fp_int_digit
 add al,[rsi+r8]
 dec r8d
.fp_int_digit:
 mov [rdi],al
 inc rdi
 dec r11d
 jns .fp_integer
.fp_dot:
 mov byte ptr [rdi],'.'
 inc rdi
 inc r11d
 jz .fp_fraction
.fp_leading_zero:
 mov byte ptr [rdi],'0'
 inc rdi
 inc r11d
 jnz .fp_leading_zero
.fp_fraction:
 cmp r8d,r9d
 jge .fp_frac_digit
 mov byte ptr [rdi],'0'
 inc rdi
 jmp .fp_suffix
.fp_frac_digit:
 mov al,[rsi+r8]
 add al,'0'
 mov [rdi],al
 inc rdi
 dec r8d
 cmp r8d,r9d
 jge .fp_frac_digit
.fp_suffix:
 test r10d,r10d
 jz .fp_write
 mov byte ptr [rdi],'e'
 inc rdi
 mov al,'+'
 test r10d,r10d
 jns .fp_exp
 mov al,'-'
 neg r10d
.fp_exp:
 mov [rdi],al
 inc rdi
 mov eax,r10d
 lea rsi,[rip+buf+32]
 xor ecx,ecx
.fp_exp_digit:
 xor edx,edx
 div dword ptr [rip+.ten]
 add dl,'0'
 dec rsi
 mov [rsi],dl
 inc ecx
 test eax,eax
 jnz .fp_exp_digit
 rep movsb
.fp_write:
 lea rsi,[rip+buf]
 mov rdx,rdi
 sub rdx,rsi
 write_chars
 jmp next

/* Numeric diagnostics share the original Egg's stderr and exit ABI.
 * Stack faults still use the generic VM report. No message depends on
 * the frontend, so native and interpreted code report identical text. */
report .division_zero,.msg_division,70
report .remainder_zero,.msg_remainder,70
report .conversion_range,.msg_conversion,70
report .signed_overflow,.msg_signed,70
report .float_nonfinite,.msg_float,70

.section .rodata
.msg_division: .ascii "Chicken E0303: division by zero\n"
.msg_division_end:
.msg_remainder: .ascii "Chicken E0304: remainder by zero\n"
.msg_remainder_end:
.msg_conversion: .ascii "Chicken E0312: numeric conversion out of range\n"
.msg_conversion_end:
.msg_signed: .ascii "Chicken E0313: signed integer overflow\n"
.msg_signed_end:
.msg_float: .ascii "Chicken E0314: non-finite Float64 value\n"
.msg_float_end:
.align 8
.double_min_i: .quad 0xc3e0000000000000
.double_2p63:  .quad 0x43e0000000000000
.double_2p64:  .quad 0x43f0000000000000
.ten:          .long 10
.section .bss
.fp_digits: .skip 800
.section .text
