/* dsm2_dec(a0 = tile stream, a1 = dst, a2 = bytes (> 0), a3 = model).  The model is the start of the pixel section
 * (one model per file) or the global model (one per game); only a3 differs.
 * Caller-saved registers only, no stack, no $gp; every load-delay slot is respected (R3000).
 * Scratchpad 0x1f800300-0x1f8003ff: row ring (clobbered per call).
 * a2 model + subtables   t5 end of output
 * t0 bit buffer (MSB first)   t1 bits available - 16
 * t2 x = &rb[column]   t6 &rb[W]   rb[column] = byte above
 * t3 model + ((P >> 4) << 8), model + 0x1000 at a row start   t4 P = previous output byte */
        .set    noreorder
        .set    noat
        .globl  dsm2_dec, dsm2_end

#define RB 0x0300
#ifdef DSM3
#define O_LUT   4364
#else
#define O_LUT   4428                    /* 76 + 4352-entry map */
#endif
#define CTX0    0x1000                  /* map row 16: first byte of a row */


        .text
dsm2_dec:
#ifdef DSM3
        xori    $t3, $a0, 1
        lb      $t3, 0($t3)             /* negative: scan bottom to top */
        addiu   $a0, $a0, 1
        addu    $t5, $a1, $a2
        bgtz    $t3, 2f
        move    $at, $zero              /* adjustment at each row end */
        bltz    $t3, 1f
        xori    $v0, $a0, 1
        lbu     $t3, 0($v0)             /* zero: full width follows */
        b       2f
        addiu   $a0, $a0, 1
1:      andi    $t3, $t3, 127
        subu    $t8, $t5, $t3
        subu    $t5, $a1, $t3
        move    $a1, $t8
        sll     $at, $t3, 1
2:
        andi    $v1, $a0, 1
        subu    $a0, $a0, $v1
        lhu     $v0, 0($a0)
        lhu     $t8, 2($a0)
        sll     $v0, $v0, 16
        or      $t0, $v0, $t8
        sll     $v1, $v1, 3
        sllv    $t0, $t0, $v1
        ori     $t1, $zero, 16
        subu    $t1, $t1, $v1
        lhu     $t9, 8($a3)
        addiu   $a0, $a0, 4
#else
        lbu     $t3, 0($a0)             /* W bytes */
        lbu     $v0, 1($a0)             /* first 32 stream bits, big endian */
        lbu     $v1, 2($a0)
        lbu     $t8, 3($a0)
        lbu     $t9, 4($a0)
        sll     $v0, $v0, 24
        sll     $v1, $v1, 16
        sll     $t8, $t8, 8
        or      $v0, $v0, $v1
        or      $t8, $t8, $t9
        lhu     $t9, 8($a3)             /* subtables */
        or      $t0, $v0, $t8
        addiu   $a0, $a0, 5
        addu    $t5, $a1, $a2           /* end of output */
#endif
        addu    $a2, $t9, $a3
        lui     $t2, 0x1f80
        ori     $t2, $t2, RB
        addu    $t6, $t2, $t3           /* &rb[W] */
        addiu   $v0, $zero, -1
        move    $t8, $t2
1:      sw      $v0, 0($t8)             /* row 0: the row above is all 0xff */
        addiu   $t8, $t8, 4
#ifdef DSM3
        sltu    $v1, $t8, $t6
        bnez    $v1, 1b
#else
        sltu    $at, $t8, $t6
        bnez    $at, 1b
#endif
        nop
#ifndef DSM3
        ori     $t1, $zero, 16
#endif
        ori     $t4, $zero, 0xff
        b       msym
        addiu   $t3, $a3, CTX0
mesc:   srl     $v0, $t0, 24            /* escape: 8 raw bits, then the literal path with length 0 */
        sll     $t0, $t0, 8
        addiu   $t1, $t1, -8
        b       mgot + 4
        sll     $v0, $v0, 4

/* ================================================================ main loop */
msym:   lbu     $v0, 0($t2)             /* U = byte above (scratchpad) */
msym1:  srl     $t8, $t0, 25
        addu    $v0, $v0, $t3
        lbu     $t7, O_LUT-4352($v0)
        andi    $t8, $t8, 0x7e
        addu    $t8, $t8, $a3
        addiu   $a1, $a1, 1
        sll     $v0, $t7, 7
        addu    $v0, $v0, $t8
        lh      $v0, O_LUT($v0)         /* LUT entry */
        addiu   $t2, $t2, 1
mgot:   bltz    $v0, mspecial
        andi    $v1, $v0, 15            /* code length */
        srl     $t4, $v0, 4             /* literal byte */
        sllv    $t0, $t0, $v1
        subu    $t1, $t1, $v1
        andi    $t3, $v0, 0xf00
        sb      $t4, -1($a1)
        sb      $t4, -1($t2)
        bltz    $t1, mrefill
        addu    $t3, $t3, $a3
mchk:   bne     $t2, $t6, msym1
        lbu     $v0, 0($t2)
mrow:   lui     $t2, 0x1f80             /* end of a row */
#ifdef DSM3
        subu    $a1, $a1, $at
#endif

        addiu   $t3, $a3, CTX0          /* the next row starts in the row-start context */

        bne     $a1, $t5, msym
        ori     $t2, $t2, RB
dret:   jr      $ra
        nop
mrefill:
#ifdef DSM3
        lhu     $v0, 0($a0)
        subu    $t9, $zero, $t1
#else
        lbu     $v0, 0($a0)             /* 16 more bits */
        lbu     $v1, 1($a0)
        subu    $t9, $zero, $t1
        sll     $v0, $v0, 8
        or      $v0, $v0, $v1
#endif
        sllv    $v0, $v0, $t9
        or      $t0, $t0, $v0
        addiu   $a0, $a0, 2
        bne     $t2, $t6, msym
        addiu   $t1, $t1, 16
        b       mrow
        nop
mspecial:
        sll     $t9, $v0, 17
        bltz    $t9, mlong              /* bit 14: code longer than 6 bits */
        sll     $t9, $v0, 19
        sllv    $t0, $t0, $v1
        bltz    $t9, mesc               /* bit 12: escape */
        subu    $t1, $t1, $v1
#ifdef DSM3
        srl     $t8, $v0, 4
        andi    $t8, $t8, 255
        addiu   $t8, $t8, 1
#else
        srl     $t8, $v0, 3
        andi    $t8, $t8, 0x3e
        addu    $t8, $t8, $a3
        lhu     $t8, 12($t8)            /* run length */
#endif
        addiu   $a1, $a1, -1            /* undo the literal pre-increments */
        addiu   $t2, $t2, -1
#ifdef DSM3
        sll     $v1, $v0, 18            /* save repeat flag in sign of P */
#else
        andi    $at, $v0, 0x2000
#endif
        sll     $t3, $t4, 8
        or      $t3, $t3, $t4
        sll     $v0, $t3, 16
        or      $t3, $t3, $v0           /* P in all four bytes (repeat) */

#ifdef DSM3
        or      $t4, $t4, $v1
#endif
/* ================================================================ runs: one segment = the part of the run in this row */
mseg:   subu    $v1, $t6, $t2           /* room left in this row */
        sltu    $v0, $t8, $v1
        beqz    $v0, 1f
        subu    $t9, $t8, $v1           /* left for the next row */
        move    $v1, $t8
        move    $t9, $zero
1:      addu    $t7, $t2, $v1           /* end of this segment in rb */
        srl     $v0, $v1, 2
        sll     $v0, $v0, 2
#ifdef DSM3
        bltz    $t4, mfill
#else
        bnez    $at, mfill
#endif
        addu    $v0, $t2, $v0           /* end of the whole words */
        beq     $t2, $v0, 3f
        nop
2:      lwl     $t8, 3($t2)             /* copy from the row above: rb -> dst, rb unchanged */
        lwr     $t8, 0($t2)
        addiu   $t2, $t2, 4
        swl     $t8, 3($a1)
        swr     $t8, 0($a1)
        bne     $t2, $v0, 2b
        addiu   $a1, $a1, 4
3:      beq     $t2, $t7, 5f
        nop
4:      lbu     $t8, 0($t2)
        addiu   $t2, $t2, 1
        sb      $t8, 0($a1)
        bne     $t2, $t7, 4b
        addiu   $a1, $a1, 1
5:      b       mwrap
        lbu     $t4, -1($t2)            /* P = last byte copied */

/* repeat segment: P to rb and dst */
mfill:  beq     $t2, $v0, 3f
        nop
2:      swl     $t3, 3($t2)
        swr     $t3, 0($t2)
        addiu   $t2, $t2, 4
        swl     $t3, 3($a1)
        swr     $t3, 0($a1)
        bne     $t2, $v0, 2b
        addiu   $a1, $a1, 4
3:      beq     $t2, $t7, mwrap
        nop
4:      sb      $t4, 0($t2)
        addiu   $t2, $t2, 1
        sb      $t4, 0($a1)
        bne     $t2, $t7, 4b
        addiu   $a1, $a1, 1
mwrap:  bne     $t2, $t6, 6f            /* end of the segment: row end? (if not, the run is over) */
        move    $t8, $t9
        lui     $t2, 0x1f80
#ifdef DSM3
        subu    $a1, $a1, $at
#endif
        beq     $a1, $t5, dret          /* (a run never passes the tile end) */
        ori     $t2, $t2, RB
        bnez    $t8, mseg               /* the run goes on in the next row */
        nop
#ifdef DSM3
        andi    $t4, $t4, 255
#endif
        bltz    $t1, mrefill            /* the run ended with the row: row-start context */
        addiu   $t3, $a3, CTX0
        b       msym
        nop
6:      andi    $t3, $t4, 0xf0          /* context from P */
#ifdef DSM3
        andi    $t4, $t4, 255
#endif
        sll     $t3, $t3, 4
        bltz    $t1, mrefill
        addu    $t3, $t3, $a3
        b       msym
        nop


/* ================================================================ DSM2 codes longer than 6 bits: LUT entry
 * 0xC000 | (8 - b) << 11 | j -> the next b bits behind the 6 index the subtable at model + sub + 8 * j */
mlong:  srl     $t8, $v0, 11
        andi    $t8, $t8, 7
        addiu   $t8, $t8, 24            /* 32 - b */
        sll     $t9, $t0, 6
        srlv    $t9, $t9, $t8           /* the b bits */
        andi    $v0, $v0, 0x7ff
#ifdef DSM3
        sll     $v0, $v0, 1
#else
        sll     $v0, $v0, 2
#endif
        addu    $v0, $v0, $t9
        sll     $v0, $v0, 1
        addu    $v0, $v0, $a2
        lh      $v0, 0($v0)             /* entry (its length field is the full code length) */
        b       mgot
        nop

dsm2_end:
