/* Decoded tiles kept in RAM a battle leaves free (tilecache.py).
 *
 * The dispatch of the sprite decoder (dsm5entry.S) enters here through gate: while the word below CODE holds the address
 * of CODE.  a0 = src, a1 = dst, a2 = bytes, t1 / t2 = as the dispatch needs them at PLAIN.  A tile found is copied to
 * dst; every other tile is decoded by the game's path and then copied into the ring.
 *
 * TABLE: 1024 chains of records.  Record: src, next in the chain, bytes | table offset << 16, pixels.  The ring overwrites
 * its oldest records; new ones enter their chain at the front, so the oldest record of a chain is its last.
 * Once the ring has gone round, a new tile enters only when the line counter is even: animations that need more than the
 * ring holds would otherwise push out each tile right before its next use, and strictly every second one could pass over
 * the same tile each time a move is repeated.
 * OUT (optional): halfword that is 8 while a battle is on, where SCENE keeps its 8 after a fight that was left through the
 * pause.  The first tile of another scene switches the cache off (the word below CODE): the scenes load over the table.
 * START: holds the start of the ring (the loader); STATE: W next record, L oldest record left, E end of the old records
 * (= the start of the ring in the first round). */
        .set    noreorder
        .set    noat
        .text
#ifdef MBX
CODE:   lui     $t9, %hi(OPTION)                /* TAG OFF: in a tag battle a source can be a buffer of the sprite store */
        lbu     $t9, %lo(OPTION)($t9)
        lui     $t4, %hi(LOADED)
        beqz    $t9, plain
        lbu     $t4, %lo(LOADED)($t4)           /* 1: the loader placed this battle's files */
        lui     $t3, %hi(SCENE)
        lbu     $t3, %lo(SCENE)($t3)
        addiu   $t9, $t4, -1
        addiu   $t3, $t3, -8
        sll     $t4, $a1, 1
#else
CODE:   lui     $t3, %hi(SCENE)
        lbu     $t3, %lo(SCENE)($t3)
#ifdef OUT
        lui     $t9, %hi(OUT)
        lhu     $t9, %lo(OUT)($t9)
#endif
        sll     $t4, $a1, 1
        addiu   $t3, $t3, -8                    /* fights only: other scenes load over the sprites */
#ifdef OUT
        addiu   $t9, $t9, -8
        bnez    $t9, out
#endif
        srl     $t9, $a0, 17                    /* sltiu extends the sign: 0x4000... stays positive */
        sltiu   $t9, $t9, LOW                   /* a tile read from the disc into a buffer: other pixels next time */
#endif
        or      $t3, $t3, $t9
        bnez    $t3, plain
        or      $t4, $t4, $a2
        andi    $t4, $t4, 7                     /* whole pairs of words, to any word: a small tile shifts all that follow */
        bnez    $t4, plain
#ifndef MBX                                     /* MvC: at least 36 KB */
        sltiu   $t4, $a2, LARGEST + 1           /* the ring can be as small as 16 KB */
        beqz    $t4, plain
#endif
        lui     $t8, %hi(STATE)
        addiu   $t8, $t8, %lo(STATE)
        lw      $t7, 0($t8)
        lui     $t6, %hi(TABLE)
        bnez    $t7, 2f
        addiu   $t6, $t6, %lo(TABLE)
#ifdef MBX
        lui     $t4, %hi(MBX)                   /* first tile of the fight: free RAM from here, up to the end of the table */
        lw      $t7, %lo(MBX)($t4)
        addiu   $t5, $t6, 4096
        beqz    $t7, plain
        subu    $t5, $t5, $t7
        srl     $t5, $t5, 14
        sltiu   $t5, $t5, LEAST >> 14
        bnez    $t5, plain
        ori     $t5, $zero, STASH
        addu    $t7, $t7, $t5
        sw      $t7, 12($t8)
        sw      $t6, 16($t8)                    /* for the lookup of the tile path (vcache2/vc4.py) */
#else
        lui     $t7, %hi(START)              /* first tile of the fight */
        lw      $t7, %lo(START)($t7)
#endif
        addiu   $t5, $t6, 4096
        sw      $t7, 0($t8)
        sw      $t7, 4($t8)
        sw      $t7, 8($t8)
1:      addiu   $t5, $t5, -4
        bne     $t5, $t6, 1b
        sw      $zero, 0($t5)
2:      srl     $t3, $a0, 4
        srl     $t4, $a0, 14
        xor     $t3, $t3, $t4
        andi    $t3, $t3, 1023
        sll     $t3, $t3, 2
        addu    $t5, $t6, $t3                   /* chain */
        lw      $t6, 0($t5)
        addu    $t9, $a1, $a2
3:      beqz    $t6, miss
        move    $t3, $t6
        lw      $t7, 0($t3)
        lw      $t6, 4($t3)
        lhu     $t0, 8($t3)
        bne     $t7, $a0, 3b
        nop
        bne     $t0, $a2, 3b
        nop
1:      lw      $v0, 12($t3)
        lw      $v1, 16($t3)
        addiu   $a1, $a1, 8
        addiu   $t3, $t3, 8
        sw      $v0, -8($a1)
        bne     $a1, $t9, 1b
        sw      $v1, -4($a1)
        jr      $ra
        nop

#ifdef MBX
miss:   lui     $t3, 0x801f                     /* tiles the decode-ahead asks for (its code is at 0x801fe000) take idle */
        sltu    $t3, $t3, $ra                   /* time and would push out the ones the game waits for: not kept */
        bnez    $t3, plain
        lw      $t3, 8($t8)                     /* E */
#else
miss:   lw      $t3, 8($t8)                     /* E */
#endif
        lui     $t4, %hi(START)
        lw      $t4, %lo(START)($t4)
        lui     $t7, 0x1f80
        beq     $t3, $t4, 1f                    /* first round: every tile */
        lhu     $t7, 0x1110($t7)                /* horizontal blanks counted */
        nop
        andi    $t7, $t7, 1
        bnez    $t7, plain
        nop
1:      addiu   $sp, $sp, -40
        sw      $ra, 36($sp)
        sw      $a0, 32($sp)
        sw      $a1, 28($sp)
        sw      $a2, 24($sp)
        jal     PLAIN
        sw      $t5, 20($sp)
        lw      $a0, 32($sp)
        lw      $a1, 28($sp)
        lw      $a2, 24($sp)
        lw      $t5, 20($sp)
        lui     $t8, %hi(STATE)
        addiu   $t8, $t8, %lo(STATE)
        lw      $t6, 0($t8)                     /* W */
        lw      $t7, 4($t8)                     /* L */
        lw      $t9, 8($t8)                     /* E */
        lui     $t2, %hi(TABLE)
        addiu   $t2, $t2, %lo(TABLE)            /* = the end of the ring */
        addiu   $t0, $a2, 12                    /* size of a record */
#ifdef MBX
        lui     $t3, 0x1f80                     /* the tile path uploads straight from a record (vc4.py): that one may be */
4:      lw      $v0, 0x10a8($t3)                /* the next to go.  An image transfer (0x200) ends first */
        lui     $v1, 0x0100
        and     $v1, $v0, $v1
        beqz    $v1, 5f
        andi    $v0, $v0, 0x200
        bnez    $v0, 4b
        nop
5:
#endif
        addu    $t3, $t6, $t0
        sltu    $at, $t2, $t3
        beqz    $at, 3f
        nop
        jal     drop                            /* round: the old records up to E go, those before W are the old ones now */
        move    $t4, $t9
        move    $t9, $t6
        lui     $t7, %hi(START)
        lw      $t7, %lo(START)($t7)
        nop
        move    $t6, $t7
        addu    $t3, $t6, $t0
3:      jal     drop
        move    $t4, $t3
        lw      $v1, 0($t5)                     /* after drop: it may have emptied this chain */
        subu    $v0, $t5, $t2
        sll     $v0, $v0, 16
        or      $v0, $v0, $a2
        sw      $a0, 0($t6)
        sw      $v1, 4($t6)
        sw      $v0, 8($t6)
        sw      $t6, 0($t5)
        sw      $t3, 0($t8)
        sw      $t7, 4($t8)
        sw      $t9, 8($t8)
        lw      $ra, 36($sp)
        addiu   $sp, $sp, 40
1:      lw      $v0, 0($a1)
        lw      $v1, 4($a1)
        addiu   $t6, $t6, 8
        addiu   $a1, $a1, 8
        sw      $v0, 4($t6)
        addiu   $at, $t6, 12
        bne     $at, $t3, 1b
        sw      $v1, 8($t6)
        jr      $ra
        nop

#ifdef OUT
out:    lui     $t9, %hi(CODE - 4)
        sw      $zero, %lo(CODE - 4)($t9)
#endif
plain:  j       PLAIN
        nop

drop:   sltu    $at, $t7, $t9                   /* the records from L that begin before t4 (and E) leave their chains */
        beqz    $at, 2f
        sltu    $at, $t7, $t4
        beqz    $at, 2f
        lhu     $v0, 10($t7)
        nop
        addu    $v0, $v0, $t2
1:      lw      $at, 0($v0)
        move    $v1, $v0
        bne     $at, $t7, 1b
        addiu   $v0, $at, 4
        sw      $zero, 0($v1)
        lhu     $v1, 8($t7)
        nop
        addiu   $v1, $v1, 12
        b       drop
        addu    $t7, $t7, $v1
2:      jr      $ra
        nop
STATE:  .word   0, 0, 0
#ifdef MBX
START:  .word   0
        .word   0                               /* the table, once the ring is in use */
#endif
