/* The sprite dispatch of the DSM5 images. It replaces the game's RLE decoder in place (a0 = src, a1 = dst,
 * a2 = bytes): a source inside a loaded 'DSM5' section goes to the decoder at the address in the RAM word
 * DSHPTR (a3 = the section), every other source to the game's byte RLE (sprite5.py appends it from dsm2dec.S).
 * TAB = the game's pixel section pointer per slot, NSLOT entries. */
        .set    noreorder
        .set    noat
        .globl  dec_entry, rle, dret
        .section .u_entry, "ax"
dec_entry:
        blez    $a2, dret
        lui     $t1, %hi(TAB)
        addiu   $t1, $t1, %lo(TAB)
        addiu   $t2, $t1, NSLOT*4
        lui     $t4, 0x354d
        ori     $t4, $t4, 0x5344        /* 'DSM5' */
        move    $a3, $zero
1:      lw      $v0, 0($t1)
        addiu   $t1, $t1, 4
        bgez    $v0, 2f                 /* not a KSEG0 pointer (stream position, 0) */
        sltu    $v1, $a0, $v0           /* src below this section? */
        bnez    $v1, 2f
        sltu    $v1, $v0, $a3           /* below the best match so far? */
        bnez    $v1, 2f
        nop
        lw      $v1, 0($v0)             /* magic */
        lw      $t3, 4($v0)             /* bytes of the section */
        bne     $v1, $t4, 2f
        addu    $t3, $v0, $t3
        sltu    $v1, $a0, $t3
        beqz    $v1, 2f
        nop
        move    $a3, $v0
2:      bne     $t1, $t2, 1b
        nop
        beqz    $a3, rle
        lui     $t9, %hi(DSHPTR)
        lw      $t9, %lo(DSHPTR)($t9)
        nop
        jr      $t9
        nop
