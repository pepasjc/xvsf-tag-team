/* dsm5_dec(a0 = tile stream, a1 = dst, a2 = decoded bytes, a3 = model).  Format: dsm5.py.
 * a2 must be the size the tile was encoded with: the loop ends only at the exact end of the last row.
 * 4bpp tiles of any even row width, decoded in strips of 8 bytes, left to right.  Rows of a strip are built in the
 * scratchpad and stored whole.  dst: 4-byte aligned (2-byte with DSM5_ANYW, which also takes widths that are no multiple of 8).
 * Caller-saved registers only, no stack, no $gp; every load-delay slot is respected (R3000).
 * Scratchpad: 28 bytes at DSM5_RB: a spare word, row, first-strip flag, bytes of a strip that needs halfword
 * stores, bytes right of the strip, its first row.
 * Loads from main memory are followed by work that does not need them: it runs while the bus is busy.
 * t0 bit buffer (LSB first, from bit 1: bit 0 is junk)   t1 valid bits - 16 (0..15 between symbols)   a3 row step   a1 row   t5 end of the strip
 * t2 &row   t3 op table   t4 context map   t6 literal tables   t9 op base = first op table
 * t7 mask of the row, the column in bit 31   t8 &row[column]
 * a2 context map + left key of the column, v1 byte above the column, at the byte to its left (literal path).
 * A literal is stored at the start of the next one, or when a run of changed columns ends. */
        .set    noreorder
        .set    noat
        .globl  dsm5_dec, dsm5_end
#ifndef DSM5_RB
#define DSM5_RB 0x0300
#endif
#define FLAG 8
#define HALF 12
#define REST 16
#define TOP  20
        .text
dsm5_dec:
        lbu     $v0, 0($a0)             /* row bytes / 2, bit 7: bottom to top */
        lui     $t2, 0x1f80
        ori     $t2, $t2, DSM5_RB + 4
        lw      $t4, 8($a3)             /* context map */
        lw      $t6, 12($a3)            /* literal tables */
        lw      $t9, 16($a3)            /* op base */
        addu    $t4, $t4, $a3
        addu    $t6, $t6, $a3
        addu    $t9, $t9, $a3
        andi    $a3, $v0, 127
        sll     $a3, $a3, 1             /* row bytes */
        addiu   $a0, $a0, 1
        andi    $v0, $v0, 128
        addiu   $v1, $a3, -8
        sw      $v1, REST($t2)
        beqz    $v0, 1f
        addu    $t5, $a1, $a2
        subu    $v0, $t5, $a3           /* bottom to top: last row first */
        subu    $t5, $a1, $a3
        move    $a1, $v0
        subu    $a3, $zero, $a3
1:      sw      $zero, FLAG($t2)
        sw      $a1, TOP($t2)           /* first row of the strip */
#ifdef DSM5_ANYW
        sw      $zero, HALF($t2)
#endif
        andi    $v0, $a0, 1
        move    $t0, $zero
        beqz    $v0, 1f
        move    $t1, $zero
        lbu     $t0, 0($a0)
        addiu   $a0, $a0, 1
        ori     $t1, $zero, 8
        sll     $t0, $t0, 1
1:      lhu     $v0, 0($a0)
        addiu   $a0, $a0, 2
        sll     $v0, $v0, 1
        sllv    $v0, $v0, $t1
        or      $t0, $t0, $v0
strip:  addiu   $at, $zero, -1          /* the row above a tile is transparent (15) */
        sw      $at, 0($t2)
        sw      $at, 4($t2)
#ifdef DSM5_ANYW
        lw      $v1, REST($t2)
        or      $v0, $a3, $a1           /* rows off word alignment, or a last strip under 8 bytes */
        andi    $v0, $v0, 3
        bnez    $v0, 2f
        addiu   $v0, $v1, 8
        bgez    $v1, 3f
2:      sltiu   $at, $v0, 8
        bnez    $at, 4f
        nop
        ori     $v0, $zero, 8
4:      sw      $v0, HALF($t2)
3:
#endif
        andi    $v0, $t0, 126
        addu    $v0, $v0, $t9
        lh      $v0, 0($v0)
        b       op_dec
        andi    $v1, $v0, 15

/* ------------------------------------------- store the row, then the next row op */
#ifdef DSM5_ANYW
whalf:  move    $t8, $t2
        move    $v1, $a1
1:      lhu     $at, 0($t8)
        addiu   $a2, $a2, -2
        addiu   $t8, $t8, 2
        sh      $at, 0($v1)
        bnez    $a2, 1b
        addiu   $v1, $v1, 2
        b       wnext
        addu    $a1, $a1, $a3
#endif
write:  andi    $v0, $t0, 126
        addu    $v0, $v0, $t3
#ifdef DSM5_ANYW
        lw      $a2, HALF($t2)
#endif
        lw      $at, 0($t2)
        lw      $v1, 4($t2)
        lh      $v0, 0($v0)             /* read even after the last row: inside the op table */
#ifdef DSM5_ANYW
        bnez    $a2, whalf
        nop
#endif
        sw      $at, 0($a1)
        sw      $v1, 4($a1)
        addu    $a1, $a1, $a3
wnext:  beq     $a1, $t5, sdone
        andi    $v1, $v0, 15
op_dec: bltz    $v0, op_special
op_state:
        andi    $t3, $v0, 0x70          /* next state << 4 */
op_got: srlv    $t0, $t0, $v1
        subu    $t1, $t1, $v1
        sll     $t3, $t3, 3
        addu    $t3, $t3, $t9
        bgez    $t1, op_mask
        srl     $t7, $v0, 7             /* mask */
        addiu   $v1, $t1, 17
        lhu     $at, 0($a0)
        addiu   $a0, $a0, 2
        addiu   $t1, $v1, -1
        sllv    $at, $at, $v1
        or      $t0, $t0, $at
op_mask:
        beqz    $t7, write              /* same as the row above */
        sll     $t7, $t7, 24            /* column 0 in bit 31 */
        bgez    $t7, next
        move    $t8, $t2
        lw      $v0, FLAG($t2)          /* column 0: its left byte is in the strip before */
        lbu     $v1, 0($t2)
        beqz    $v0, lit
        addiu   $a2, $t4, 0xf00         /* outside the tile: transparent */
        lbu     $a2, -1($a1)
        nop
        andi    $a2, $a2, 0xf0
        sll     $a2, $a2, 4
        addu    $a2, $a2, $t4

/* ---------------------------------------------------------------- columns */
lit:    addu    $v0, $a2, $v1
lit_next:
        lbu     $v0, 0($v0)             /* table */
        sb      $at, -1($t8)            /* the literal before (or the left byte again, or the spare word) */
        andi    $at, $t0, 126
        addu    $at, $at, $t6
        addiu   $t8, $t8, 1
        sll     $t7, $t7, 1
        sll     $v0, $v0, 7
        addu    $v0, $v0, $at
        lbu     $v1, 0($t8)             /* above the next column */
        lh      $v0, 0($v0)
        nop
        bltz    $v0, lit_special
        andi    $at, $v0, 15
lit_got:
        srlv    $t0, $t0, $at
        subu    $t1, $t1, $at
        srl     $at, $v0, 4             /* the literal */
        andi    $a2, $v0, 0xf00         /* left key of the next column */
        bgez    $t1, chain
        addu    $a2, $a2, $t4
        addiu   $v0, $t1, 17
        lhu     $t1, 0($a0)
        addiu   $a0, $a0, 2
        sllv    $t1, $t1, $v0
        or      $t0, $t0, $t1
        addiu   $t1, $v0, -1
chain:  bltz    $t7, lit_next           /* the next column changed too */
        addu    $v0, $a2, $v1
        sb      $at, -1($t8)
        sll     $t7, $t7, 1
        beqz    $t7, write              /* no changed column left */
        addiu   $t8, $t8, 1
        bltz    $t7, 1f
        lbu     $at, -1($t8)            /* left */
next:   sll     $t7, $t7, 1
        bgez    $t7, next
        addiu   $t8, $t8, 1
        lbu     $at, -1($t8)
1:      lbu     $v1, 0($t8)             /* above */
        andi    $a2, $at, 0xf0
        sll     $a2, $a2, 4
        addu    $a2, $a2, $t4
        b       lit_next
        addu    $v0, $a2, $v1

sdone:  lw      $v0, REST($t2)          /* next strip: 8 bytes to the right, from its first row */
        lw      $a1, TOP($t2)
        blez    $v0, done
        addiu   $v0, $v0, -8
        sw      $v0, REST($t2)
        sw      $t2, FLAG($t2)          /* not the first strip */
        addiu   $a1, $a1, 8
        sw      $a1, TOP($t2)
        b       strip
        addiu   $t5, $t5, 8
done:   jr      $ra
        nop

/* ---------------------------------------------------------------- rare paths
 * Shared by rows and literals. $t8 = 0: a row op. v0 entry, low 3 bits = subtable bits, $at = base of the tables. */
op_special:
        move    $at, $t9
        b       special
        move    $t8, $zero
lit_special:
        move    $at, $t6
special:
        andi    $v1, $v0, 7
        beqz    $v1, short
        srl     $a2, $t0, 7
        subu    $v1, $zero, $v1         /* 32 - subtable bits */
        sllv    $a2, $a2, $v1
        srlv    $a2, $a2, $v1
        sll     $a2, $a2, 1
        andi    $v0, $v0, 0x7ff8        /* subtable offset */
        addu    $v0, $v0, $at
        addu    $v0, $v0, $a2
        lh      $v0, 0($v0)
        nop
        bltz    $v0, short
        andi    $v1, $v0, 15
        beqz    $t8, op_state
        move    $at, $v1
        b       lit_got
        lbu     $v1, 0($t8)             /* above the next column again */
short:                                  /* escape or transparent row: [7:4] length, [10:8] state, [3] transparent */
        srl     $v1, $v0, 4
        andi    $v1, $v1, 15
        srlv    $t0, $t0, $v1
        subu    $t1, $t1, $v1
        andi    $at, $v0, 8
        srl     $v0, $v0, 4
        bnez    $at, op_clear
        andi    $v0, $v0, 0x70
        bgez    $t1, 2f
        addiu   $v1, $t1, 17
        lhu     $at, 0($a0)
        addiu   $a0, $a0, 2
        addiu   $t1, $v1, -1
        sllv    $at, $at, $v1
        or      $t0, $t0, $at
2:      srl     $at, $t0, 1
        andi    $at, $at, 255           /* plain mask or byte, taken as an 8-bit code */
        bnez    $t8, 3f
        sll     $v1, $at, 7
        or      $v0, $v0, $v1
        b       op_state
        ori     $v1, $zero, 8
3:      sll     $v0, $at, 4
        lbu     $v1, 0($t8)
        b       lit_got
        ori     $at, $zero, 8
op_clear:
        addiu   $v1, $zero, -1
        sw      $v1, 0($t2)
        sw      $v1, 4($t2)
        b       op_state                /* mask 0: store the cleared row */
        move    $v1, $zero
dsm5_end:
