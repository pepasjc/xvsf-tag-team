/* Beetle micro-benchmark driver (tools/speed/decode/dlib.py bench()).
 * Entered from the VSync hook; never returns.  Interrupts off, I-cache flushed, root counter 1 = hblank,
 * root counter 2 = sysclk/8.  For every tile record (src, nbytes) in LIST: call FUNC(src, DST, nbytes, MODEL)
 * and store (counter2 delta, counter1 delta) as two u16 in RES.  Writes 1 to DONE at the end. */
        .set    noreorder
        .set    noat
        .text
        .globl  bench, CFG
bench:
        mfc0    $t0, $12
        addiu   $t1, $zero, -2
        and     $t0, $t0, $t1
        mtc0    $t0, $12                /* IEc = 0 */
        nop
        nop
        ori     $t2, $zero, 0xa0
        jalr    $t2                     /* BIOS FlushCache */
        ori     $t1, $zero, 0x44
        la      $t0, CFG
        lw      $s0, 0($t0)             /* LIST: u32 count, then (src, n) */
        lw      $s2, 4($t0)             /* RES */
        lw      $s3, 8($t0)             /* FUNC */
        lw      $s4, 12($t0)            /* MODEL (a3) */
        lw      $s7, 16($t0)            /* DST */
        lw      $s1, 0($s0)
        addiu   $s0, $s0, 4
        lui     $t9, 0x1f80
        ori     $t8, $zero, 0x100
        sh      $t8, 0x1114($t9)
        ori     $t8, $zero, 0x200
        sh      $t8, 0x1124($t9)
1:      lw      $a0, 0($s0)
        lw      $a2, 4($s0)
        move    $a1, $s7
        move    $a3, $s4
        lui     $t9, 0x1f80
        lhu     $s5, 0x1120($t9)
        lhu     $s6, 0x1110($t9)
        jalr    $s3
        nop
        lui     $t9, 0x1f80
        lhu     $t8, 0x1120($t9)
        lhu     $t7, 0x1110($t9)
        subu    $t8, $t8, $s5
        andi    $t8, $t8, 0xffff
        subu    $t7, $t7, $s6
        andi    $t7, $t7, 0xffff
        sh      $t8, 0($s2)
        sh      $t7, 2($s2)
        addiu   $s2, $s2, 4
        addiu   $s1, $s1, -1
        bnez    $s1, 1b
        addiu   $s0, $s0, 8
        la      $t0, CFG
        ori     $t1, $zero, 1
        sw      $t1, 20($t0)            /* DONE */
2:      b       2b
        nop
        .align  2
CFG:    .word   0, 0, 0, 0, 0, 0
