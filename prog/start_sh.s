        .section .start, "ax"
        .globl  _start
_start: mov.l   1f, r15
        mov.l   2f, r0
        jmp     @r0
        nop
        .align  2
1:      .long   0x8C800000
2:      .long   _work
