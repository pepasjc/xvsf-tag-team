# Head of a training mode image (common/training/trnlib.py), at the address the port reads it to:
# magic, word count, entry. The entry copies the pieces of the module to their places, flushes the
# instruction cache and jumps to the module's init, so the init may overwrite this image.
# Behind the code: {destination, copy end, zero end, data} ..., 0, init address.
        .set noreorder
        .set noat
        .text
        .word   0x314E5254              # "TRN1"
        .word   0                       # words, sealed
        .word   unpack
unpack: la      $t0, table
1:      lw      $t2, 0($t0)
        lw      $t3, 4($t0)
        beqz    $t2, 5f
        lw      $t4, 8($t0)
        addiu   $t0, $t0, 12
2:      beq     $t2, $t3, 3f
        nop
        lw      $t5, 0($t0)
        addiu   $t0, $t0, 4
        sw      $t5, 0($t2)
        b       2b
        addiu   $t2, $t2, 4
3:      beq     $t2, $t4, 1b
        nop
        sw      $zero, 0($t2)
        b       3b
        addiu   $t2, $t2, 4
5:      addiu   $sp, $sp, -24
        sw      $ra, 20($sp)
        sw      $t3, 16($sp)
        li      $t2, 0xA0               # FlushCache
        jalr    $t2
        li      $t1, 0x44
        lw      $t3, 16($sp)
        lw      $ra, 20($sp)
        jr      $t3
        addiu   $sp, $sp, 24
