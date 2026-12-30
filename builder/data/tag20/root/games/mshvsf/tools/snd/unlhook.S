# Runtime hook of the stock sound-bank unload 0x8007b06c(bank) (tools/snd/snd.c installs it at 0x801ff000 and puts
# `j 0x801ff000; nop` over the function's first two instructions).  Besides the stock work (the bank's entries in the
# table 0x8007d330), drop the bank's overflow entries OVF[0..OVFN): id table 0x8007e220[id] = 0 where it points at
# the entry, entry id 0, bank 0xff.  Then the two replaced instructions and back.  a0 (bank, 0..5) is kept; t0-t9 only.
# Unloading bank 0 or 1 also puts back the stock size of bank 0 (0x8007cd60 = 0x305c0) and the stock SPU address of
# bank 1 (0x8007cd4c = 0x315d0) (#36).  The game's own load of a bank (0x8007ae24) unloads it first and then reads both:
# with the last battle's values the main menu wrote only the front of the stock COMMON, and the menus' bank 1 over its
# end.  The battle loaders write their own values after the unload.
        .set noreorder
        .set noat
        .section .text
        .globl unlhook
unlhook:
        lui     $t0, 0x8020
        lw      $t1, -0x0f84($t0)       # OVFN 0x801ff07c
        addiu   $t2, $t0, -0x0f80       # OVF  0x801ff080
1:      beqz    $t1, 3f
        lbu     $t3, 0x11($t2)
        lh      $t4, 0($t2)
        bne     $t3, $a0, 2f
        sll     $t5, $t4, 2
        lui     $t6, 0x8008
        addu    $t6, $t6, $t5
        lw      $t7, -0x1de0($t6)       # id table 0x8007e220
        ori     $t3, $zero, 0xff
        bne     $t7, $t2, 21f
        sh      $zero, 0($t2)
        sw      $zero, -0x1de0($t6)
21:     sb      $t3, 0x11($t2)
2:      addiu   $t2, $t2, 20
        b       1b
        addiu   $t1, $t1, -1
3:      sltiu   $t9, $a0, 2
        beqz    $t9, 4f
        lui     $t6, 0x8008
        lui     $t7, 0x0003
        ori     $t7, $t7, 0x05c0
        sw      $t7, -0x32a0($t6)       # 0x8007cd60: size of bank 0
        addiu   $t7, $t7, 0x1010
        sw      $t7, -0x32b4($t6)       # 0x8007cd4c: SPU address of bank 1
4:      addiu   $sp, $sp, -0x20
        j       0x8007b074
        move    $a1, $zero
