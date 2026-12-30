/* Resident part of the MSHvSF tag loader (dead EXE range 0x80013580-0x80013748, see docs/CODESPACE.md).
 *
 * Hook in the stock battle loader 0x8002ac98 (slot loop at 0x8002af50):
 *     8002af50  jal   glue                (was move s0,zero)
 *     8002af54  addiu a0, sp, 0x18        (was move s2,v0)        a0 = &list
 *     8002af58  bnez  v0, 0x8002afe0      (was lui v0,0x8007)     handled: skip the stock slot loop
 *     8002af5c  nop                       (was addiu s1,v0,0x538)
 * glue reads the loader blob (tagload.c) into the sprite decode arena, checks its word sum, flushes the
 * I-cache and calls it.  When the blob is bad or declines (0), glue sets s0 / s1 / s2 the way the stock
 * loop expects them and returns to it (stock loading: cut-down partners).
 */
        .set noreorder
        .set noat
        .section .glue, "ax"
        .globl glue, flushcache, tl_dbg, blobent, blobld

#ifndef FT_SPARE                 /* (a region build: tools/regiongame.py) */
#define FT_SPARE     0x10f
#define FT_SPARE_AT  (0x800247dc + 8 * 0x10f)
#endif
#define FTAB_SPARE  FT_SPARE_AT
#define ARENA       0x80087e10
#define RD          0x80024554

glue:
        addiu   $sp, $sp, -0x20
        sw      $ra, 0x18($sp)
        sw      $a0, 0x10($sp)
        lui     $t1, %hi(tl_dbg)
        sb      $zero, %lo(tl_dbg)($t1)
#ifdef L2G
        lui     $t0, %hi(G2AT)          /* (mshvsf 1.1, mshspeed) --l2g: every battle load invalidates the L2 image; */
        sw      $zero, %lo(G2AT)($t0)   /* only tl_main's success path writes its magic again (last)             */
#endif
        jal     blobld                  /* (1.2 load time) the blob may already be there: read at the battle's */
        nop                             /* first compressed file (rdz below), untouched since (word sum)       */
        lui     $t1, %hi(tl_dbg)
        bnez    $v0, 8f
        lui     $t0, %hi(ARENA)
        addiu   $t0, $t0, %lo(ARENA)
        jalr    $t0
        lw      $a0, 0x10($sp)
        b       9f
        nop
8:      sb      $v0, %lo(tl_dbg)($t1)   /* no blob / bad blob (it never ran: tl_dbg[0] is still 0) */
        move    $v0, $zero
9:      lw      $ra, 0x18($sp)
        beqz    $v0, 10f
        addiu   $sp, $sp, 0x20
        jr      $ra
        nop
10:     move    $s0, $zero              /* registers of the stock slot loop */
        lui     $s2, 0x8002
        addiu   $s2, $s2, 0x5040
        lui     $s1, 0x8007
        jr      $ra
        addiu   $s1, $s1, 0x538

/* blobld: the loader blob valid in the arena -> v0 0; else read it (stock RD, up to 3 tries; I-cache flushed after
 * each read) -> v0 0, or 0xfa (no blob on this disc) / 0xfb (bad word sum).  A blob that ran has changed its own data
 * (word sum) and is read again: a blob that is valid is the disc's bytes. */
blobld:
        addiu   $sp, $sp, -0x18
        sw      $ra, 0x10($sp)
        sw      $s0, 0x14($sp)
        li      $s0, 4
1:      lui     $t0, %hi(blobent)
        lw      $t2, %lo(blobent+4)($t0)
        lui     $t1, %hi(ARENA)
        beqz    $t2, 9f
        li      $v0, 0xfa
        addiu   $t1, $t1, %lo(ARENA)
        addu    $t2, $t2, $t1
        move    $t3, $zero
2:      lw      $t4, 0($t1)
        addiu   $t1, $t1, 4
        bne     $t1, $t2, 2b
        addu    $t3, $t3, $t4
        beqz    $t3, 9f
        move    $v0, $zero
        addiu   $s0, $s0, -1
        beqz    $s0, 9f
        li      $v0, 0xfb
        lw      $t1, %lo(blobent)($t0)
        lw      $t2, %lo(blobent+4)($t0)
        lui     $t3, %hi(FTAB_SPARE)
        sw      $t1, %lo(FTAB_SPARE)($t3)
        sw      $t2, %lo(FTAB_SPARE+4)($t3)
        lui     $a1, %hi(ARENA)
        addiu   $a1, $a1, %lo(ARENA)
        jal     RD
        li      $a0, FT_SPARE
        jal     flushcache
        nop
        b       1b
        nop
9:      lw      $ra, 0x10($sp)
        lw      $s0, 0x14($sp)
        jr      $ra
        addiu   $sp, $sp, 0x18

/* BIOS FlushCache inside a critical section (an interrupt in the isolated-cache window hangs: XvSF tag14) */
flushcache:
        addiu   $sp, $sp, -0x18
        sw      $ra, 0x10($sp)
        li      $a0, 1
        syscall
        li      $t2, 0xa0
        jalr    $t2
        li      $t1, 0x44
        li      $a0, 2
        syscall
        lw      $ra, 0x10($sp)
        nop
        jr      $ra
        addiu   $sp, $sp, 0x18

        .org    0x148                   /* fixed addresses (tests, dualm.py): blobent 0x800136c8, tl_dbg 0x800136d0 */
blobent: .word 0, 0                     /* MSF + size of the blob (disc builder) */
tl_dbg:  .space 16                      /* [0] 1 loaded / 0xfe no fit / 0xfc char 0 / 0xfd bad dir / 0xfb bad blob / 0xfa no blob / 0xf9 mode
                                           [1] tier of P1 main | P1 partner << 4  [2] same for P2
                                               (0 DSH1, 1 DSH1+hot32, 2 DSM1, 3-5 DSM1 + hot 16/32/64 KB RLE, 6 stock RLE)
                                           [4..7] end of the loaded data  [8..11] end of the GPU pool (heapcap) */

/* GPU primitive pool cap.  0x8002a9b4 (after the stage data) inits the pool with all the space up to
 * 0x800bbfd8: 16-54 KB by stage.  Hook: 8002aa38 `move a0,s1` -> `jal heapcap`, 8002aa3c `jal 0x80020fe4` -> nop;
 * heapcap caps the size (s0) at 16 KB (stage 8's stock pool is 16084 bytes), records the pool end for the loader,
 * and tail-calls the pool init (returns to 8002aa40, the old delay slot `move a1,s0`: harmless). */
        .section .heapcap, "ax"
        .globl heapcap
heapcap:
        sltiu   $t0, $s0, 16385
        bnez    $t0, 1f
        nop
        li      $s0, 16384
1:      addu    $t1, $s1, $s0
        la      $t2, tl_dbg
        sw      $t1, 8($t2)
        move    $a0, $s1
        j       0x80020fe4
        move    $a1, $s0

        .section .entry, "ax"
        j       tl_main                 /* ARENA + 0: the battle loader (glue) */
        nop
        j       rdz                     /* ARENA + 8: a compressed file (RD below, rdz.c) */
        nop

/* (1.2 load time, docs/LOADTIME12.md) stock RD 0x80024554 (DrawSync(0), then the read loop 0x80024444, which only RD
 * calls) rewritten in place, same libcd calls in the same order: a file whose game file-table entry has a non-zero
 * byte 3 (stock: 0 everywhere; mktag.py sets it) has a compressed copy on the disc -> the loader blob's rdz(idx, dst)
 * (blob entry + 8: reads it and decodes it in place, the destination ends up as after the stock read). */
        .section .rdloop, "ax"
rdloop:                                 /* 0x80024444: s1 idx, 0x28(sp) dst, s0 result buffer */
        jal     0x8007c0e0
        nop
1:      addiu   $a0, $sp, 0x10
        jal     0x80024404              /* CdlLOC + size of entry idx -> 0x10(sp) */
        move    $a1, $s1
        li      $a0, 2
        addiu   $a1, $sp, 0x10
        jal     0x80014b34              /* CdControl(CdlSetloc) */
        move    $a2, $s0
        beqz    $v0, 1b
        move    $a0, $zero
        jal     0x80014acc              /* CdSync(0) */
        move    $a1, $s0
        li      $v1, 5
        beq     $v0, $v1, 1b
        lw      $v0, 0x14($sp)
        lw      $a1, 0x28($sp)
        addiu   $a0, $v0, 0x7ff
        srl     $a0, $a0, 11
        jal     0x80016f78              /* CdRead(sectors, dst, 0x80) */
        li      $a2, 0x80
        beqz    $v0, 1b
        move    $a0, $zero
        jal     0x80017114              /* CdReadSync(0) */
        move    $a1, $s0
        bgez    $v0, rdret
        lw      $v0, 0x14($sp)          /* -> the file size (stock) */
        jal     0x80016dd8              /* given up: CdReadBreak (rdz.c), then */
2:      addiu   $ra, $ra, 1b - 2b - 4   /* it returns to 1: the read starts again */
rdret:  lw      $ra, 0x2c($sp)
        lw      $s1, 0x24($sp)
        lw      $s0, 0x20($sp)
        jr      $ra
        addiu   $sp, $sp, 0x30
rdz0:   jal     blobld
        nop
        move    $a0, $s1
        bnez    $v0, rdloop             /* no blob: the raw file, stock */
        addiu   $s0, $sp, 0x18
        lw      $a1, 0x28($sp)
        lui     $t0, %hi(ARENA + 8)
        addiu   $t0, $t0, %lo(ARENA + 8)
        jalr    $t0
        nop
        b       rdret
        nop

        .section .rdent, "ax"
rdent:                                  /* 0x80024554 RD(idx, dst) */
        addiu   $sp, $sp, -0x30
        sw      $ra, 0x2c($sp)
        sw      $s1, 0x24($sp)
        sw      $s0, 0x20($sp)
        lui     $t0, 0x8002
        sll     $t1, $a0, 3
        addu    $t0, $t0, $t1
        lbu     $s0, 0x47df($t0)        /* byte 3 of FTAB[idx] (0x800247dc) */
        move    $s1, $a0
        sw      $a1, 0x28($sp)
        jal     0x80010be4              /* DrawSync(0) */
        move    $a0, $zero
        bnez    $s0, rdz0
        nop
        j       rdloop
        addiu   $s0, $sp, 0x18
