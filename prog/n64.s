# SPDX-License-Identifier: GPL-3.0-or-later
# the cartridge: our own boot code in IPL3's place copies the program from the ROM's 1000 to RDRAM and goes there
        .set    noreorder
        .text
        .long   0x80371240, 0x0000000F, 0x80000400, 0x00001444
        .org    0x40
        lui     $8, 0xB000
        ori     $8, $8, 0x1000
        lui     $9, 0x8000
        ori     $9, $9, 0x400
        lui     $10, 1                  # 64 KiB
1:      lw      $11, 0($8)
        sw      $11, 0($9)
        addiu   $8, $8, 4
        addiu   $10, $10, -4
        bnez    $10, 1b
        addiu   $9, $9, 4
        mfc0    $8, $12                 # the FPU on, 32 registers of 32 bits
        lui     $9, 0x2000
        or      $8, $8, $9
        mtc0    $8, $12
        lui     $29, 0x8020
        lui     $8, 0x8000
        ori     $8, $8, 0x400
        jr      $8
        nop
        .org    0x1000
