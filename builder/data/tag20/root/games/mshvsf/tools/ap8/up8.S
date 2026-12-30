/* Blob side of an 8 MB build whose 8 MB loader is not in the blob (mkap8.py --l2g; ap8.c -DUPPER): the 2 MB loader with
 * the TAG option and the restored animations needs the blob's 32 KB.  ap8.c is a disc file at CODE8 in upper RAM, its
 * words add up to -1.
 *
 * Both blob entries (tl_main's and rdz's place) come here.  8 MB found (tl_dbg[15]: ap8menu.S, first main-menu frame)
 * and the code intact at CODE8, or read again: it runs.  Else the 2 MB loader.  With 8MB MODE OFF nothing is read or
 * written up there; code that is still intact runs, takes its EXE hooks out and calls the 2 MB loader itself. */
        .set noreorder
        .set noat
        .section .entry8, "ax"
        .globl  up8_main, up8_rdz, up8_ent
#ifndef FT_SPARE                 /* (a region build: tools/regiongame.py) */
#define FT_SPARE     0x10f
#define FT_SPARE_AT  (0x800247dc + 8 * 0x10f)
#endif
        .equ    FSP, FT_SPARE_AT     /* the spare file table entry */
up8_main:
        j       1f
        li      $t9, 0
up8_rdz:
        lui     $t8, %hi(rdz)
        b       2f
        li      $t9, 8
        .org    0x14
1:      lui     $t8, %hi(tl_main)
        b       3f
        addiu   $t8, $t8, %lo(tl_main)
2:      addiu   $t8, $t8, %lo(rdz)
3:      addiu   $sp, $sp, -32
        sw      $a1, 36($sp)
        lui     $a1, %hi(CODE8)
        addiu   $a1, $a1, %lo(CODE8)
        lui     $v0, %hi(tl_dbg + 15)
        lbu     $v0, %lo(tl_dbg + 15)($v0)
        addu    $t9, $t9, $a1
        sw      $ra, 28($sp)
        beqz    $v0, 9f
        sw      $a0, 32($sp)
        addiu   $t1, $a1, CODE8N
        move    $t2, $a1
        li      $v1, 1                          /* (RAM full of zeros is not the code) */
4:      lw      $t3, 0($t2)
        addiu   $t2, $t2, 4
        bne     $t2, $t1, 4b
        addu    $v1, $v1, $t3
        beqz    $v1, 8f
        lui     $t4, %hi(RAM8OPT)
        lbu     $t4, %lo(RAM8OPT)($t4)
        lui     $t3, %hi(FSP)
        bnez    $t4, 9f
        sw      $t9, 16($sp)
        lui     $t2, %hi(up8_ent)
        lw      $t2, %lo(up8_ent)($t2)
        li      $t1, CODE8N
        sw      $t1, %lo(FSP + 4)($t3)
        sw      $t2, %lo(FSP)($t3)
        jal     0x80024554                      /* RD(0x10f, CODE8): reads until it is right */
        li      $a0, FT_SPARE
        jal     flushcache
        nop
        lw      $t9, 16($sp)
        nop
8:      move    $t8, $t9
9:      lw      $ra, 28($sp)
        lw      $a0, 32($sp)
        lw      $a1, 36($sp)
        jr      $t8
        addiu   $sp, $sp, 32
up8_ent:
        .word   0x44385055                      /* its CD position (mkap8.py add_content) */
