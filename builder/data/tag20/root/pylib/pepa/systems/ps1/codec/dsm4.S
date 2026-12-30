/* dsm4_dec(a0 = tile stream, a1 = dst (4-byte aligned), a3 = model).  Fixed 8-byte rows,
 * DSM4_BYTES bytes out (default 128).  Format: pepa/codec/sprite/dsm4.py.
 * Caller-saved registers only, no stack, no $gp; every load-delay slot is respected (R3000).
 * Clobbers a0-a2, v0-v1, t0-t9, at; reads a3 only on entry.  Scratchpad: the row at
 * DSM4_RB .. DSM4_RB+7; the byte at DSM4_RB+8 is read and ignored.
 * t0 bit buffer (LSB first)   t1 valid bits - 16 (0..15 between symbols)
 * t2 &row   t3 op table   t4 context map   t5 end of output   t6 literal tables
 * t7 mask of the row, next column in bit 31   t8 &row[column]   t9 op base
 * a2 context map + left key of the column, v1 byte above the column (literal path).
 * Scheduled for the R3000 load timing: work that does not need a main RAM load's result
 * follows it, the byte above the next column is read right before the table load, and a
 * finished row is stored after the next row's op load.
 * Provenance: X-Men COTA codec work (DSM4), 2026. */
        .set    noreorder
        .set    noat
        .globl  dsm4_dec, dsm4_end

#ifndef DSM4_RB
#define DSM4_RB 0x0304                  /* scratchpad offset, word aligned */
#endif
#ifndef DSM4_BYTES
#define DSM4_BYTES 128
#endif

#define REFILL(lbl)                     \
        bgez    $t1, lbl;               \
        addiu   $v1, $t1, 16;           \
        lhu     $at, 0($a0);            \
        addiu   $a0, $a0, 2;            \
        sllv    $at, $at, $v1;          \
        or      $t0, $t0, $at;          \
        move    $t1, $v1

        .text
dsm4_dec:
        lui     $t2, 0x1f80
        ori     $t2, $t2, DSM4_RB
        lw      $t4, 8($a3)             /* context map */
        lw      $t6, 12($a3)            /* literal tables */
        lw      $t9, 16($a3)            /* op base = first op table */
        sw      $zero, 0($t2)           /* row above row 0 */
        sw      $zero, 4($t2)
        addu    $t4, $t4, $a3
        addu    $t6, $t6, $a3
        addu    $t9, $t9, $a3
        move    $t3, $t9
        addiu   $t5, $a1, DSM4_BYTES
        andi    $v0, $a0, 1
        move    $t0, $zero
        beqz    $v0, 1f
        move    $t1, $zero
        lbu     $t0, 0($a0)             /* odd start: one byte, then halfwords */
        addiu   $a0, $a0, 1
        ori     $t1, $zero, 8
1:      lhu     $v0, 0($a0)
        addiu   $a0, $a0, 2
        sllv    $v0, $v0, $t1
        or      $t0, $t0, $v0
        andi    $v0, $t0, 63            /* row 0 op: nothing to write yet */
        sll     $v0, $v0, 1
        addu    $v0, $v0, $t3
        lh      $v0, 0($v0)
        b       op_dec
        nop

/* ------------------------------------------- write the row, then the next row op */
write:  andi    $v0, $t0, 63
        sll     $v0, $v0, 1
        addu    $v0, $v0, $t3
        lw      $at, 0($t2)
        lw      $v1, 4($t2)
        lh      $v0, 0($v0)             /* read even after the last row: inside the op table */
        sw      $at, 0($a1)
        sw      $v1, 4($a1)
        addiu   $a1, $a1, 8
        beq     $a1, $t5, done
        nop
op_dec: bltz    $v0, op_special
        andi    $v1, $v0, 15
op_got: srlv    $t0, $t0, $v1
        subu    $t1, $t1, $v1
        andi    $t3, $v0, 0x70          /* next state << 4 */
        sll     $t3, $t3, 3
        addu    $t3, $t3, $t9           /* next op table */
        bgez    $t1, op_mask
        srl     $t7, $v0, 7             /* mask */
        addiu   $v1, $t1, 16
        lhu     $at, 0($a0)
        addiu   $a0, $a0, 2
        sllv    $at, $at, $v1
        or      $t0, $t0, $at
        move    $t1, $v1
op_mask:
        beqz    $t7, write              /* same as the row above */
        sll     $t7, $t7, 24            /* column 0 in bit 31 */
        move    $t8, $t2
        addiu   $a2, $t4, 0x1000        /* column 0: row-start context */
        lbu     $v1, 0($t2)             /* above column 0 */
        bgez    $t7, skip
        sll     $t7, $t7, 1

/* ---------------------------------------------------------------- columns */
lit:    addu    $v0, $a2, $v1
        lbu     $v0, 0($v0)             /* table */
        andi    $at, $t0, 63
        sll     $at, $at, 1
        addu    $at, $at, $t6
        addiu   $t8, $t8, 1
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
        srl     $at, $v0, 4
        sb      $at, -1($t8)
        andi    $a2, $v0, 0xf00         /* left key of the next column: (byte >> 4) << 8 */
        bgez    $t1, chain
        addu    $a2, $a2, $t4
        addiu   $v0, $t1, 16
        lhu     $at, 0($a0)
        addiu   $a0, $a0, 2
        sllv    $at, $at, $v0
        or      $t0, $t0, $at
        move    $t1, $v0
chain:  bltz    $t7, lit                /* the next column changed too */
        sll     $t7, $t7, 1
skip:   beqz    $t7, write              /* no changed column left */
        addiu   $t8, $t8, 1
        bgez    $t7, skip
        sll     $t7, $t7, 1
        lbu     $a2, -1($t8)            /* left */
        lbu     $v1, 0($t8)             /* above */
        andi    $a2, $a2, 0xf0
        sll     $a2, $a2, 4
        b       lit
        addu    $a2, $a2, $t4
done:   jr      $ra
        nop

/* ---------------------------------------------------------------- rare paths */
op_special:                             /* v0 entry, low 3 bits = subtable bits */
        andi    $v1, $v0, 7
        beqz    $v1, op_short
        srl     $a2, $t0, 6
        subu    $v1, $zero, $v1         /* 32 - subtable bits */
        sllv    $a2, $a2, $v1
        srlv    $a2, $a2, $v1
        sll     $a2, $a2, 1
        andi    $v0, $v0, 0x7ff8        /* subtable offset from the op base */
        addu    $v0, $v0, $t9
        addu    $v0, $v0, $a2
        lh      $v0, 0($v0)
        nop
        bgez    $v0, op_got
        andi    $v1, $v0, 15
op_short:                               /* escape or zero row: [7:4] length, [10:8] state */
        srl     $v1, $v0, 4
        andi    $v1, $v1, 15
        srlv    $t0, $t0, $v1
        subu    $t1, $t1, $v1
        andi    $at, $v0, 8
        srl     $v0, $v0, 4
        bnez    $at, op_zero
        andi    $v0, $v0, 0x70          /* next state << 4 */
        REFILL(2f)
2:      andi    $at, $t0, 255           /* plain mask, taken as an 8-bit code */
        sll     $at, $at, 7
        or      $v0, $v0, $at
        b       op_got
        ori     $v1, $zero, 8
op_zero:
        sw      $zero, 0($t2)
        sw      $zero, 4($t2)
        b       op_got                  /* mask 0: write the zeroed row */
        move    $v1, $zero

lit_special:                            /* v0 entry, low 3 bits = subtable bits (0: escape) */
        andi    $v1, $v0, 7
        beqz    $v1, lit_esc
        srl     $a2, $t0, 6
        subu    $v1, $zero, $v1         /* 32 - subtable bits */
        sllv    $a2, $a2, $v1
        srlv    $a2, $a2, $v1
        sll     $a2, $a2, 1
        andi    $v0, $v0, 0x7ff8        /* subtable offset from the literal tables */
        addu    $v0, $v0, $t6
        addu    $v0, $v0, $a2
        lh      $v0, 0($v0)
        lbu     $v1, 0($t8)             /* above the next column again */
        bgez    $v0, lit_got
        andi    $at, $v0, 15
lit_esc:
        srl     $v1, $v0, 4
        andi    $v1, $v1, 15
        srlv    $t0, $t0, $v1
        subu    $t1, $t1, $v1
        REFILL(4f)
4:      andi    $v0, $t0, 255
        sll     $v0, $v0, 4             /* as an entry: byte, 8-bit code */
        lbu     $v1, 0($t8)             /* above the next column again */
        b       lit_got
        ori     $at, $zero, 8
dsm4_end:
