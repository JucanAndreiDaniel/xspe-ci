#!/bin/bash
# make.sh n64|dreamcast OUT: the program for it
set -eu; cd "$(dirname "$0")"; M=$1 O=$(realpath -m "$2"); T=$(mktemp -d); P=/usr/lib/llvm-23/bin; [ -x $P/clang ] || P=/usr/bin
ld() { printf 'ENTRY(_start) SECTIONS { . = %s; .all : { *(.start) *(.text*) *(.rodata*) *(.data*) *(.sdata*) } .bss : { *(.bss*) *(.sbss*) *(COMMON) } /DISCARD/ : { *(.reginfo) *(.MIPS*) *(.pdr) *(.comment) *(.note*) *(.eh_frame) *(.gnu*) } }' "$1" > $T/l.ld; }
if [ $M = n64 ]; then
 F="--target=mips-unknown-elf -mcpu=mips3 -mabi=32 -mno-abicalls -fno-pic -mfp32 -G0"; ld 0x80000400
 $P/clang $F -O2 -fno-builtin -ffreestanding -c work.c -o $T/w.o; $P/clang $F -c start_mips.s -o $T/s.o
 $P/ld.lld -T $T/l.ld -o $T/p.elf $T/s.o $T/w.o; $P/llvm-objcopy -O binary $T/p.elf $T/p.bin
 $P/llvm-mc --triple=mips-unknown-unknown -mcpu=mips3 -filetype=obj -o $T/b.o n64.s; $P/llvm-objcopy -O binary --only-section=.text $T/b.o $T/b.bin
 truncate -s 65536 $T/p.bin; cat $T/b.bin $T/p.bin > "$O"; truncate -s 1114112 "$O"
else
 C=sh4-linux-gnu; ld 0x8C010000
 $C-gcc -m4-single-only -ml -O2 -fno-builtin -ffreestanding -fno-pic -c work.c -o $T/w.o 2> $T/e || $C-gcc -ml -O2 -fno-builtin -ffreestanding -fno-pic -c work.c -o $T/w.o
 $C-gcc -ml -c start_sh.s -o $T/s.o; $C-ld -T $T/l.ld -o "$O" $T/s.o $T/w.o $($C-gcc -ml -print-libgcc-file-name)
fi
ls -l "$O"
