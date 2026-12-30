/* Fast records for large effects (fxrec.py has the format).  The routine travels at the end of the sprite file's section;
 * the check in front of the DSM5 decoder jumps to it.  It runs at any address.
 * a0 = record, a1 = dst (2-byte aligned), a2 = decoded bytes.
 * Any even row width, in strips of up to 16 bytes from left to right.  One mask bit per halfword: 1 = a literal
 * follows, 0 = as the row before.  The row lives in the scratchpad and goes to dst in words.
 * Caller-saved registers only, no stack; every load-delay slot is respected (R3000).
 * t0 mask   t1 store: 1 four words, 0 two, -1 halfwords   t2 row   t3 mask bits left   t4 row - the halfwords left out
 * t5 literals   t6 entry of the unrolled row   t7 first row of the strip   t8 halfwords from the strip on
 * t9 halfwords of the strip   a0 masks   a1 row in dst   a2 end of the strip   a3 row step */
        .set    noreorder
        .set    noat
        .text
        .globl  fxrec_dec, fxrec_end
#define RB   0x0300
#define RASAVE 16
fxrec_dec:
        lui     $t2, 0x1f80
        ori     $t2, $t2, RB
        lbu     $t9, 1($a0)             /* row bytes / 2, bit 7: bottom to top */
        lhu     $t5, 2($a0)             /* offset of the literals */
        andi    $t8, $t9, 127
        andi    $t9, $t9, 128
        sll     $a3, $t8, 1
        addu    $t5, $t5, $a0
        addiu   $a0, $a0, 4
        addu    $a2, $a1, $a2
        beqz    $t9, 1f
        sw      $ra, RASAVE($t2)
        subu    $v0, $a2, $a3
        subu    $a2, $a1, $a3
        move    $a1, $v0
        subu    $a3, $zero, $a3
1:      move    $t7, $a1
fstrip: addiu   $at, $zero, -1          /* the row before the first one is transparent */
        sw      $at, 0($t2)
        sw      $at, 4($t2)
        sw      $at, 8($t2)
        sw      $at, 12($t2)
        sltiu   $at, $t8, 9
        bnez    $at, 1f
        move    $t9, $t8
        ori     $t9, $zero, 8
1:      sll     $v0, $t9, 1
        addu    $t4, $t2, $v0
        addiu   $t4, $t4, -16
        sll     $v1, $v0, 3             /* 20 bytes of code per halfword */
        sll     $v0, $v0, 1
        addu    $v1, $v1, $v0
        bal     1f
        nop
1:      addiu   $t6, $ra, frowe - 1b
        subu    $t6, $t6, $v1
        or      $at, $a1, $a3
        andi    $at, $at, 3
        bnez    $at, 2f
        addiu   $t1, $zero, -1
        srl     $t1, $t9, 3             /* 8 halfwords: 1, 4: 0 */
        andi    $at, $t9, 3
        beqz    $at, 2f
        nop
        addiu   $t1, $zero, -1
2:
fmask:  lhu     $t0, 0($a0)
        lhu     $at, 2($a0)
        addiu   $a0, $a0, 4
        sll     $at, $at, 16
        or      $t0, $t0, $at
        ori     $t3, $zero, 32
frow:   jr      $t6
        subu    $t3, $t3, $t9
        .irp    pos, 0, 2, 4, 6, 8, 10, 12, 14
        bgez    $t0, 1f
        sll     $t0, $t0, 1
        lhu     $v0, 0($t5)
        addiu   $t5, $t5, 2
        sh      $v0, \pos($t4)
1:
        .endr
frowe:  bltz    $t1, fhalf
        lw      $v0, 0($t2)
        lw      $v1, 4($t2)
        sw      $v0, 0($a1)
        beqz    $t1, fnext
        sw      $v1, 4($a1)
        lw      $v0, 8($t2)
        lw      $v1, 12($t2)
        sw      $v0, 8($a1)
        sw      $v1, 12($a1)
fnext:  addu    $a1, $a1, $a3
        beq     $a1, $a2, fdone
        sltu    $at, $t3, $t9
        beqz    $at, frow
        nop
        b       fmask
        nop
fhalf:  move    $at, $t2
        addiu   $v1, $t4, 16
1:      lhu     $v0, 0($at)
        addiu   $at, $at, 2
        sh      $v0, 0($a1)
        bne     $at, $v1, 1b
        addiu   $a1, $a1, 2
        sll     $v0, $t9, 1
        b       fnext
        subu    $a1, $a1, $v0
fdone:  addiu   $t8, $t8, -8
        addiu   $a1, $t7, 16
        move    $t7, $a1
        bgtz    $t8, fstrip
        addiu   $a2, $a2, 16
        lw      $ra, RASAVE($t2)
        nop
        jr      $ra
        nop
fxrec_end:
