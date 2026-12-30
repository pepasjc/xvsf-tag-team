.set noreorder
.set noat
.text

g2get:  addiu $sp, $sp, -96
        sw    $t0, 20($sp)
        sw    $t1, 24($sp)
        subu  $t0, $v0, $v1
        lwl   $t1, 3($t0)
        lwr   $t1, 0($t0)
        lui   $t0, 0x4b50
#ifdef G4
        ori   $t0, $t0, 0x3447
#else
        ori   $t0, $t0, 0x3347
#endif
        bne   $t0, $t1, g2stock
        nop
        sw    $ra, 0($sp)
        bal   g2pc
        sw    $v1, 68($sp)
g2pc:   addiu $t1, $ra, G2RAM - g2pc
        lw    $ra, 0($sp)
        srl   $t0, $s1, 4
        srl   $v1, $s1, 10
        xor   $t0, $t0, $v1
        andi  $t0, $t0, 15
        sll   $t0, $t0, 3
        addu  $t0, $t0, $t1
        sw    $t0, 64($sp)
        lw    $v1, 192($t0)
        nop
        bne   $v1, $v0, g2scan
        lw    $v1, 192 + 4($t0)
        nop
        lw    $t0, 0($v1)
        nop
        bne   $t0, $v0, g2scan
        lw    $t0, 324($t1)
        nop
        addiu $t0, $t0, 1
        sw    $t0, 324($t1)
        sw    $t0, 8($v1)
        lhu   $t0, 4($v1)
        nop
        addu  $v0, $t1, $t0
        addiu $v0, $v0, 336
        lw    $t0, 20($sp)
        lw    $t1, 24($sp)
        jr    $ra
        addiu $sp, $sp, 96
g2scan: sw    $ra, 0($sp)
        sw    $a0, 4($sp)
        sw    $a1, 8($sp)
        sw    $a2, 12($sp)
        sw    $a3, 16($sp)
        sw    $t2, 28($sp)
        sw    $t3, 32($sp)
        sw    $t4, 36($sp)
        sw    $t5, 40($sp)
        sw    $t6, 44($sp)
        sw    $t7, 48($sp)
        sw    $t8, 52($sp)
        sw    $t9, 56($sp)
        move  $a1, $t1
        move  $a3, $v0
        lw    $a2, 68($sp)
        move  $t4, $a1
        addiu $t5, $a1, 16 * 12
        li    $t6, -1
        move  $t3, $a1
1:      lw    $t7, 0($t4)
        lw    $t8, 8($t4)
        beq   $t7, $a3, g2found
        sltu  $t2, $t8, $t6
        beqz  $t2, 2f
        nop
        move  $t6, $t8
        move  $t3, $t4
2:      addiu $t4, $t4, 12
        bne   $t4, $t5, 1b
        nop
        sw    $t3, 72($sp)
        lw    $t7, 328($a1)
        nop
        addiu $t7, $t7, 1
        sw    $t7, 328($a1)
        subu  $t0, $a3, $a2
        b     g2miss
        nop
g2found: lw   $t7, 324($a1)
        lw    $t5, 64($sp)
        addiu $t7, $t7, 1
        sw    $t7, 324($a1)
        sw    $t7, 8($t4)
        sw    $a3, 192($t5)
        sw    $t4, 192 + 4($t5)
        lhu   $t2, 4($t4)
        addiu $v0, $a1, 336
        b     g2out
        addu  $v0, $v0, $t2
g2miss:

        lhu   $t6, 6($t0)
        lhu   $t2, 8($t0)
        addiu $t6, $t6, 15
        srl   $t6, $t6, 4
        addiu $t6, $t6, -1
        addu  $t2, $t2, $t0
        move  $t5, $zero
2:      slt   $t7, $t5, $t6
        beqz  $t7, 3f
        addu  $t8, $t5, $t6
        addiu $t8, $t8, 1
        srl   $t8, $t8, 1
        sll   $t9, $t8, 2
#ifdef G4
        addu  $t9, $t9, $t8
        addu  $t9, $t9, $t8
#endif
        addu  $t9, $t9, $t2
        lhu   $t9, 0($t9)
        nop
        sltu  $t7, $a2, $t9
        beqz  $t7, 21f
        nop
        b     2b
        addiu $t6, $t8, -1
21:     b     2b
        move  $t5, $t8
3:      sll   $t9, $t5, 2
#ifdef G4
        addu  $t9, $t9, $t5
        addu  $t9, $t9, $t5
#endif
        addu  $t9, $t9, $t2
#ifdef G4
        lhu   $a0, 4($t9)
#endif
        lhu   $t5, 0($t9)
        lhu   $t9, 2($t9)
        lhu   $t1, 10($t0)
        nop
        addu  $t1, $t1, $t9
        addu  $t1, $t1, $t0
4:      bal   g2rec
        nop
        sltu  $t7, $t5, $a2
        beqz  $t7, 5f
        addu  $t5, $t5, $t9
#ifdef G4
        addu  $a0, $a0, $v1
#endif
        b     4b
        addu  $t1, $t1, $t8
5:
#ifdef G4
        /* g2rec returns the part count in t6. */
#else
        lbu   $t6, 0($t1)
        li    $t7, 127
        bne   $t6, $t7, 6f
        addiu $t1, $t1, 1
        lbu   $t6, 0($t1)
        addiu $t1, $t1, 1
#endif
6:      lw    $t2, 320($a1)
        sll   $t3, $t6, 3
        addiu $t3, $t3, 6
        addu  $t3, $t3, $t2
        sltiu $t7, $t3, 2048 + 1
        bnez  $t7, 7f
        nop
        move  $t2, $zero
        sll   $t3, $t6, 3
        addiu $t3, $t3, 6
7:      move  $t4, $a1
8:      lw    $t8, 4($t4)
        nop
        andi  $t7, $t8, 0xffff
        srl   $t8, $t8, 16
        sltu  $t7, $t7, $t3
        sltu  $t8, $t2, $t8
        and   $t7, $t7, $t8
        beqz  $t7, 9f
        nop
        sw    $zero, 0($t4)
        sw    $zero, 4($t4)
9:      addiu $t4, $t4, 12
        addiu $t7, $a1, 16 * 12
        bne   $t4, $t7, 8b
        nop
        sw    $t2, 60($sp)
        addiu $t4, $a1, 336
        addu  $t4, $t4, $t2
        sb    $t6, 0($t4)
        sb    $zero, 1($t4)

#ifdef G4
g4header:
        lbu   $t7, 0($t1)
        li    $t9, 254
        bne   $t7, $t9, g4direct
        addiu $t1, $t1, 1
        lwl   $t8, 3($t1)
        lwr   $t8, 0($t1)
        lhu   $t1, 10($t0)
        andi  $t7, $t8, 65535
        addu  $t1, $t1, $t0
        addu  $t1, $t1, $t7
        b     g4header
        srl   $a0, $t8, 16
g4direct:
#else
        lbu   $t7, 0($t1)
        addiu $t1, $t1, 1
#endif
        xori  $t9, $t7, 255
        bnez  $t9, g3common
#ifdef G4
        sll   $t7, $t7, 1
        lwl   $t8, 3($t1)
        lwr   $t8, 0($t1)
        b     g3head
        addiu $t1, $t1, 4
g3common:
        addu  $t7, $t7, $t0
        lhu   $t8, 656($t7)
g3head:
#else
        sll   $t7, $t7, 2
        move  $t7, $t1
        b     g3head
        addiu $t1, $t1, 4
g3common:
        addu  $t7, $t7, $t0
        addiu $t7, $t7, 656
g3head:
        lwl   $t8, 3($t7)
        lwr   $t8, 0($t7)
#endif
        addiu $t4, $t4, 6
        swl   $t8, -1($t4)
        swr   $t8, -4($t4)
#ifdef G4
        addiu $t1, $t1, -4
        li    $t2, 32
#else
        move  $t2, $zero
#endif
        move  $t5, $t6
        move  $t6, $zero
        move  $a2, $zero
        beqz  $t5, g2done
        move  $v0, $zero
#ifdef G4
/* t2 counts consumed bits in t3. Leave room for the longest suffix
 * and, for X and Y, an optional high byte. */
        .macro field offset, threshold
        sltiu $t7, $t2, \threshold
        bnez  $t7, 1f
        srl   $t7, $t2, 3
        addu  $t1, $t1, $t7
        lwl   $t3, 3($t1)
        lwr   $t3, 0($t1)
        andi  $t2, $t2, 7
1:      srlv  $t9, $t3, $t2
        andi  $t7, $t9, 63
        sll   $t7, $t7, 1
        addu  $t7, $t7, $t0
        lh    $v1, \offset($t7)
        nop
        srl   $t7, $v1, 12
        andi  $t7, $t7, 7
        addu  $t2, $t2, $t7
        bgez  $v1, 2f
        andi  $v1, $v1, 4095
        .if \offset == 144
        beqz  $v1, g4fresh
        .endif
        andi  $t7, $v1, 15
        srlv  $t9, $t3, $t2
        addu  $t2, $t2, $t7
        subu  $t7, $zero, $t7
        sllv  $t9, $t9, $t7
        srlv  $t9, $t9, $t7
        andi  $v1, $v1, 0xff0
        or    $v1, $v1, $t9
2:
        .endm
        .macro coord offset, prev
        field \offset, 11
        addu  \prev, \prev, $v1
        sb    \prev, 0($t4)
        andi  $t7, $t8, 3
        xori  $t7, $t7, 3
        addiu $t4, $t4, 1
        bnez  $t7, 3f
        srl   $t8, $t8, 2
        srlv  $t9, $t3, $t2
        sb    $t9, 0($t4)
        addiu $t2, $t2, 8
        addiu $t4, $t4, 1
3:
        .endm
g2part:
        field 16, 15
        sb    $v1, 0($t4)
        srl   $t8, $v1, 8
        field 144, 15
        addu  $t6, $t6, $v1
        andi  $t6, $t6, 4095
g4tile:
        sb    $t6, 1($t4)
        srl   $t7, $t6, 8
        sll   $t9, $t8, 4
        or    $t7, $t7, $t9
        sb    $t7, 2($t4)
        field 272, 19
        sb    $v1, 3($t4)
        addiu $t4, $t4, 4
        coord 400, $a2
        coord 528, $v0
        addiu $t5, $t5, -1
        bnez  $t5, g2part
        nop
        b     g2done
        nop
g4fresh:
        move  $t6, $a0
        b     g4tile
        addiu $a0, $a0, 1
#else
g2part:

        lwl   $t3, 3($t1)
        lwr   $t3, 0($t1)
        nop
        srlv  $t3, $t3, $t2
        andi  $t7, $t3, 63
        sll   $t7, $t7, 1
        addu  $t7, $t7, $t0
        lhu   $v1, 16($t7)
        nop
        srl   $t7, $v1, 12
        andi  $t9, $t7, 7
        andi  $t7, $t7, 8
        addu  $t2, $t2, $t9
        beqz  $t7, g3short0
        andi  $v1, $v1, 4095
        srlv  $v1, $t3, $t9
        andi  $v1, $v1, 4095
        addiu $t2, $t2, 12
g3short0:
        srl   $t7, $t2, 3
        addu  $t1, $t1, $t7
        andi  $t2, $t2, 7

        sb    $v1, 0($t4)
        srl   $t8, $v1, 8

        lwl   $t3, 3($t1)
        lwr   $t3, 0($t1)
        nop
        srlv  $t3, $t3, $t2
        andi  $t7, $t3, 63
        sll   $t7, $t7, 1
        addu  $t7, $t7, $t0
        lhu   $v1, 144($t7)
        nop
        srl   $t7, $v1, 12
        andi  $t9, $t7, 7
        andi  $t7, $t7, 8
        addu  $t2, $t2, $t9
        beqz  $t7, g3short1
        andi  $v1, $v1, 4095
        srlv  $v1, $t3, $t9
        andi  $v1, $v1, 4095
        addiu $t2, $t2, 12
g3short1:
        srl   $t7, $t2, 3
        addu  $t1, $t1, $t7
        andi  $t2, $t2, 7

        addu  $t6, $t6, $v1
        andi  $t6, $t6, 4095
        sb    $t6, 1($t4)
        srl   $t7, $t6, 8
        sll   $t9, $t8, 4
        or    $t7, $t7, $t9
        sb    $t7, 2($t4)

        lwl   $t3, 3($t1)
        lwr   $t3, 0($t1)
        nop
        srlv  $t3, $t3, $t2
        andi  $t7, $t3, 63
        sll   $t7, $t7, 1
        addu  $t7, $t7, $t0
        lhu   $v1, 272($t7)
        nop
        srl   $t7, $v1, 12
        andi  $t9, $t7, 7
        andi  $t7, $t7, 8
        addu  $t2, $t2, $t9
        beqz  $t7, g3short2
        andi  $v1, $v1, 4095
        srlv  $v1, $t3, $t9
        andi  $v1, $v1, 255
        addiu $t2, $t2, 8
g3short2:
        srl   $t7, $t2, 3
        addu  $t1, $t1, $t7
        andi  $t2, $t2, 7

        sb    $v1, 3($t4)
        addiu $t4, $t4, 4

        lwl   $t3, 3($t1)
        lwr   $t3, 0($t1)
        nop
        srlv  $t3, $t3, $t2
        andi  $t7, $t3, 63
        sll   $t7, $t7, 1
        addu  $t7, $t7, $t0
        lhu   $v1, 400($t7)
        nop
        srl   $t7, $v1, 12
        andi  $t9, $t7, 7
        andi  $t7, $t7, 8
        addu  $t2, $t2, $t9
        beqz  $t7, g3short3
        andi  $v1, $v1, 4095
        srlv  $v1, $t3, $t9
        andi  $v1, $v1, 255
        addiu $t2, $t2, 8
g3short3:
        srl   $t7, $t2, 3
        addu  $t1, $t1, $t7
        andi  $t2, $t2, 7

        addu  $a2, $a2, $v1
        sb    $a2, 0($t4)
        andi  $t7, $t8, 3
        xori  $t7, $t7, 3
        addiu $t4, $t4, 1
        bnez  $t7, g3small3
        srl   $t8, $t8, 2
        lbu   $t3, 0($t1)
        lbu   $t7, 1($t1)
        addiu $t1, $t1, 1
        sll   $t7, $t7, 8
        or    $t3, $t3, $t7
        srlv  $t3, $t3, $t2
        sb    $t3, 0($t4)
        addiu $t4, $t4, 1
g3small3:

        lwl   $t3, 3($t1)
        lwr   $t3, 0($t1)
        nop
        srlv  $t3, $t3, $t2
        andi  $t7, $t3, 63
        sll   $t7, $t7, 1
        addu  $t7, $t7, $t0
        lhu   $v1, 528($t7)
        nop
        srl   $t7, $v1, 12
        andi  $t9, $t7, 7
        andi  $t7, $t7, 8
        addu  $t2, $t2, $t9
        beqz  $t7, g3short4
        andi  $v1, $v1, 4095
        srlv  $v1, $t3, $t9
        andi  $v1, $v1, 255
        addiu $t2, $t2, 8
g3short4:
        srl   $t7, $t2, 3
        addu  $t1, $t1, $t7
        andi  $t2, $t2, 7

        addu  $v0, $v0, $v1
        sb    $v0, 0($t4)
        andi  $t7, $t8, 3
        xori  $t7, $t7, 3
        addiu $t4, $t4, 1
        bnez  $t7, g3small4
        srl   $t8, $t8, 2
        lbu   $t3, 0($t1)
        lbu   $t7, 1($t1)
        addiu $t1, $t1, 1
        sll   $t7, $t7, 8
        or    $t3, $t3, $t7
        srlv  $t3, $t3, $t2
        sb    $t3, 0($t4)
        addiu $t4, $t4, 1
g3small4:

        addiu $t5, $t5, -1
        bnez  $t5, g2part
        nop
#endif
g2done: lw    $t2, 60($sp)
        addiu $t3, $a1, 336
        subu  $t3, $t4, $t3
        lw    $t8, 72($sp)
        lw    $t7, 324($a1)
        lw    $t5, 64($sp)
        addiu $t7, $t7, 1
        sw    $t7, 324($a1)
        sw    $a3, 0($t8)
        sh    $t2, 4($t8)
        sh    $t3, 6($t8)
        sw    $t7, 8($t8)
        sw    $a3, 192($t5)
        sw    $t8, 192 + 4($t5)
        addiu $t3, $t3, 3
        li    $t7, -4
        and   $t3, $t3, $t7
        sw    $t3, 320($a1)
        addiu $v0, $a1, 336
        b     g2out
        addu  $v0, $v0, $t2
g2out:  lw    $ra, 0($sp)
        lw    $a0, 4($sp)
        lw    $a1, 8($sp)
        lw    $a2, 12($sp)
        lw    $a3, 16($sp)
        lw    $t2, 28($sp)
        lw    $t3, 32($sp)
        lw    $t4, 36($sp)
        lw    $t5, 40($sp)
        lw    $t6, 44($sp)
        lw    $t7, 48($sp)
        lw    $t8, 52($sp)
        lw    $t9, 56($sp)
g2stock: lw   $t0, 20($sp)
        lw    $t1, 24($sp)
        jr    $ra
        addiu $sp, $sp, 96

#ifdef G4
g2rec:  lbu   $t8, 0($t1)
        lbu   $t6, 1($t1)
        srl   $t9, $t8, 7
        srl   $v1, $t6, 4
        andi  $t8, $t8, 127
        sll   $t6, $t6, 1
        beqz  $t8, 3f
        or    $t6, $t6, $t9
        andi  $t6, $t6, 31
        sll   $t9, $t6, 1
        addu  $t9, $t9, $t6
        sll   $t9, $t9, 1
        li    $t7, 127
        bne   $t8, $t7, 2f
        addiu $t1, $t1, 2
        lbu   $t8, 0($t1)
        addiu $t1, $t1, 1
        srl   $t7, $t8, 5
        andi  $t8, $t8, 31
        addiu $t9, $t9, 1
        addu  $t9, $t9, $t7
2:      jr    $ra
        addiu $t9, $t9, 6
3:      lbu   $t8, 1($t1)
        lbu   $t7, 2($t1)
        lbu   $t6, 3($t1)
        sll   $t7, $t7, 8
        or    $t8, $t8, $t7
        lbu   $v1, 4($t1)
        lbu   $t9, 5($t1)
        lbu   $t7, 6($t1)
        addiu $t1, $t1, 7
        sll   $t7, $t7, 8
        jr    $ra
        or    $t9, $t9, $t7
#else
g2rec:  lbu   $t8, 0($t1)
        li    $t7, 255
        bne   $t8, $t7, 1f
        addiu $t1, $t1, 1
        lbu   $t8, 0($t1)
        lbu   $t7, 1($t1)
        addiu $t1, $t1, 2
        sll   $t7, $t7, 8
        or    $t8, $t8, $t7
1:      lbu   $t9, 0($t1)
        li    $t7, 255
        bne   $t9, $t7, 2f
        addiu $t1, $t1, 1
        lbu   $t9, 0($t1)
        lbu   $t7, 1($t1)
        addiu $t1, $t1, 2
        sll   $t7, $t7, 8
        jr    $ra
        or    $t9, $t9, $t7
2:      jr    $ra
        addiu $t9, $t9, 6
#endif
        .align 7
G2RAM:
