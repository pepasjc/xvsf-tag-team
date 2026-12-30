# XvSF 1.5 speed engine: deferred pre-decode queue (design: tools/speed15/draw15.c).  Assembled by s15.py behind
# draw15.c's code inside the old 0x80059e60 range (ulib.gas: .set noreorder / noat; every load delay explicit).
# Defines: DQDATA (queue, end of the arena), DQN (entries), DECODE (0x8001b5b0), EXIDLE (the previous idle callback),
#          POPS_FORCE, NOIDLE (test builds).
# Queue: +0 magic, +4 head, +8 tail, +12 counters [invalid, use, drained, idle] (dq_walk mode k counts in [k]),
#        (non-DIAG builds: +44 = dq_ok's cached platform tag, PRid read once),
#        +48 entries of 16 bytes: +0 node, +4 tile node q, +8 src, +0xc u16 bytes, +0xe u8 cost (hblank lines), +0xf u8 live
        .equ QH, DQDATA
        .equ QE, 48
        .equ QEND, 48 + 16 * DQN
        .equ MAGHI, 0x3151
        .equ MAGLO, 0x4451              # 'QDQ1'
        .equ TPS1HI, 0x3153             # dq_ok's platform tags at QH + 44: 'PS1' (any PRid but 0x200) ...
        .equ TPS1LO, 0x5050
        .equ TPOPHI, 0x5350             # ... and 'POPS' (PRid 0x200)
        .equ TPOPLO, 0x4f50
        .globl dq_push, dq_walk, dq_idle, dq_ok, dq_run, dq_cost
# PART 1 = dq_run + dq_walk (behind helpers.S), PART 2 = the rest (behind draw15.c; dq_walk given as an absolute symbol)
        .if PART == 1

# dq_run(a0 = entry): live = 0; valid (q still in the node's chain, its arena block not uploaded yet) -> decode, else
# counter [0]
dq_run: lw      $t0, 0($a0)
        lw      $t1, 4($a0)
        lw      $t0, 0x30($t0)          # chain head
        sb      $zero, 0xf($a0)
        ori     $t3, $zero, 128
1:      beqz    $t0, rbad
        addiu   $t3, $t3, -1
        beq     $t0, $t1, 2f
        nop
        lw      $t0, 4($t0)             # next
        bnez    $t3, 1b
        nop
        b       rbad
2:      lw      $t2, 8($t1)             # its block
        nop
        beqz    $t2, rbad
        nop
        lbu     $t3, 8($t2)
        ori     $t4, $zero, 1
        bne     $t3, $t4, rbad          # flag 1 = holds data not uploaded yet
        lh      $t3, 0xa($t2)           # start
        lui     $t4, 0x8006
        lw      $t4, 0xaf0($t4)         # arena base
        lhu     $a2, 0xc($a0)
        lw      $a0, 8($a0)
        j       DECODE
        addu    $a1, $t4, $t3
rbad:   lui     $t0, %hi(QH)
        lw      $t1, %lo(QH + 12)($t0)
        nop
        addiu   $t1, $t1, 1
        jr      $ra
        sw      $t1, %lo(QH + 12)($t0)

# dq_walk(a0 = k, a1 = mode, a2 = deadline): mode 0 kill the entries of tile node k, 1 run node k's entries (use),
# 2 run all (drain), 3 idle (k = 0): run every entry whose cost still fits before the deadline; head = first one left
dq_walk:
        addiu   $sp, $sp, -32
        sw      $ra, 28($sp)
        sw      $s0, 24($sp)
        sw      $s1, 20($sp)
        sw      $s2, 16($sp)
        sw      $s3, 12($sp)
        sw      $s4, 8($sp)
        move    $s1, $a0
        move    $s2, $a1
        move    $s4, $a2
        lui     $s3, %hi(QH)
        addiu   $s3, $s3, %lo(QH)
        lw      $s0, 4($s3)             # e = head
wloop:  lw      $t0, 8($s3)             # tail
        nop
        beq     $s0, $t0, wend
        lbu     $t1, 0xf($s0)           # live
        ori     $t2, $zero, 1
        beqz    $t1, wnext
        lw      $t0, 4($s0)             # q
        beqz    $s2, wkill
        lw      $t3, 0($s0)             # node
        beq     $s2, $t2, wnode
        ori     $t2, $zero, 2
        beq     $s2, $t2, wrun
        nop
        jal     dq_cost                 # mode 3: t2 = hblank lines this entry needs, t3 = root counter 1
        nop
        subu    $t3, $s4, $t3
        sll     $t3, $t3, 16
        sra     $t3, $t3, 16            # lines left
        slt     $t3, $t3, $t2
        beqz    $t3, wrun
        nop
        bnez    $s1, wnext              # does not fit: keep it (s1 = the first one kept), try the smaller ones behind
        nop
        b       wnext
        move    $s1, $s0
wnode:  bne     $t3, $s1, wnext
        nop
wrun:   jal     dq_run
        move    $a0, $s0
        sll     $t0, $s2, 2
        addu    $t0, $t0, $s3
        lw      $t1, 12($t0)            # counter [mode]
        nop
        addiu   $t1, $t1, 1
        b       wnext
        sw      $t1, 12($t0)
wkill:  bne     $t0, $s1, wnext
        nop
        sb      $zero, 0xf($s0)
wnext:  addiu   $s0, $s0, 16
        addiu   $t0, $s3, QEND
        bne     $s0, $t0, wloop
        nop
        b       wloop
        addiu   $s0, $s3, QE
wend:   ori     $t0, $zero, 3
        bne     $s2, $t0, 1f
        lw      $ra, 28($sp)
        bnez    $s1, 2f
        nop
        move    $s1, $s0
2:      sw      $s1, 4($s3)             # idle: new head = the first entry kept (else the tail)
1:      lw      $s0, 24($sp)
        lw      $s1, 20($sp)
        lw      $s2, 16($sp)
        lw      $s3, 12($sp)
        lw      $s4, 8($sp)
        jr      $ra
        addiu   $sp, $sp, 32

        .else
# dq_ok() -> v0 = 1 when the queue is usable: the battle scene (8) of the game proper (0x800421ad == 1), not PS2 POPS.  Otherwise, while the magic word is
# still ours: drain the queue (decode every valid entry) and clear it
dq_ok:  lui     $t9, %hi(QH)
        lw      $t3, %lo(QH)($t9)       # magic
        lui     $t5, MAGHI
        ori     $t5, $t5, MAGLO
        .if POPS_FORCE
        b       okout
        nop
        .else
        .if DIAG == 0
# PRid once (x15_tv5): PS2 POPS traps COP0 reads, and dq_ok runs per pre-decode + per frame.  QH + 44 (a DIAG-only
# counter) caches the answer as a tag; anything else there (0 at boot, the round init's zeroing) -> read PRid again
        lw      $v0, %lo(QH + 44)($t9)  # cached platform tag
        lui     $t0, TPS1HI
        ori     $t0, $t0, TPS1LO
        beq     $v0, $t0, okps1
        lui     $t1, TPOPHI
        ori     $t1, $t1, TPOPLO
        beq     $v0, $t1, okout
        nop
        mfc0    $v0, $15                # PRid: 0x200 = PS2 POPS
        nop
        xori    $v0, $v0, 0x200
        bnez    $v0, 2f
        nop
        b       okout
        sw      $t1, %lo(QH + 44)($t9)  # POPS
2:      sw      $t0, %lo(QH + 44)($t9)  # not POPS
okps1:  lui     $t0, 0x8004
        lh      $t1, 0x2774($t0)        # scene
        lb      $t2, 0x21ad($t0)        # 1 = the game proper (2 title / menu / intro, 3 attract demo): x15_tv6
        xori    $t1, $t1, 8             # (the scene word stays 8 after TRAINING QUIT / the demo / ARCADE: #24)
        xori    $t2, $t2, 1
        or      $t1, $t1, $t2
        .else
        mfc0    $v0, $15                # PRid: 0x200 = PS2 POPS (DIAG test builds: +44 is a counter, no cache)
        lui     $t0, 0x8004
        lh      $t1, 0x2774($t0)        # scene
        lb      $t2, 0x21ad($t0)        # 1 = the game proper (x15_tv6, as above)
        xori    $v0, $v0, 0x200
        xori    $t1, $t1, 8
        beqz    $v0, okout
        xori    $t2, $t2, 1
        or      $t1, $t1, $t2
        .endif
        bnez    $t1, okout
        addiu   $t0, $t9, %lo(QH + QE)
        beq     $t3, $t5, 1f
        nop
        sw      $t0, %lo(QH + 4)($t9)   # (re)start empty
        sw      $t0, %lo(QH + 8)($t9)
        sw      $t5, %lo(QH)($t9)
1:      jr      $ra
        ori     $v0, $zero, 1
        .endif
okout:  bne     $t3, $t5, okno
        addiu   $sp, $sp, -24
        sw      $ra, 20($sp)
        move    $a0, $zero
        jal     dq_walk
        ori     $a1, $zero, 2
        lw      $ra, 20($sp)
        lui     $t9, %hi(QH)
        sw      $zero, %lo(QH)($t9)
okno:   addiu   $sp, $sp, 24            # (also on the okno branch: its delay slot took 24)
        jr      $ra
        move    $v0, $zero

# dq_push(a0 = src, a1 = dst, a2 = bytes): predloop's decode of tile node S[0x98] of node S[0x90]
dq_push:
        addiu   $sp, $sp, -40
        sw      $ra, 36($sp)
        sw      $s0, 32($sp)
        sw      $s1, 28($sp)
        sw      $s2, 24($sp)
        sw      $s3, 20($sp)
        sw      $s4, 16($sp)
        move    $s0, $a0
        move    $s1, $a1
        jal     dq_ok
        move    $s2, $a2
        beqz    $v0, psync
        lui     $s3, 0x1f80
        lw      $s4, 0x98($s3)          # q
        lw      $s3, 0x90($s3)          # node
        move    $a0, $s4
        jal     dq_walk                 # the tile node is being reused: its older entries die
        move    $a1, $zero
        lbu     $t0, 0x11($s3)          # set
        lui     $t9, %hi(QH)
        sltiu   $t1, $t0, 0x13
        bnez    $t1, 1f
        xori    $t1, $t0, 0x26
        bnez    $t1, psync              # not a character set: decode now
1:      lw      $t1, %lo(QH + 8)($t9)   # tail
        lw      $t2, %lo(QH + 4)($t9)   # head
        addiu   $t1, $t1, 16            # next tail
        addiu   $t3, $t9, %lo(QH + QEND)
        bne     $t1, $t3, 2f
        sll     $t0, $t0, 2
        addiu   $t1, $t9, %lo(QH + QE)
2:      beq     $t1, $t2, psync         # full: decode now
        lui     $t4, 0x8006
        addu    $t4, $t4, $t0
        lw      $t4, -0x37d0($t4)       # the set's sec2 (0x8005c830[set])
        ori     $t5, $zero, 9           # cycles per byte: RLE ~7.4 (stock files; hot tiles behind the coded part)
        beqz    $t4, 5f
        subu    $t6, $s0, $t4
        lw      $t7, 4($t4)             # coded part size
        lw      $t8, 0($t4)             # magic
        sltu    $t7, $t6, $t7
        beqz    $t7, 5f
        lui     $t6, 0x3148
        ori     $t6, $t6, 0x5658        # 'XVH1' ~82
        beq     $t8, $t6, 5f
        ori     $t5, $zero, 100
        .if DSM5                        # DSM5 images: 'DSM5' ~21, no XVM1 file
        lui     $t6, 0x354d
        ori     $t6, $t6, 0x5344
        .else
        lui     $t6, 0x314d
        ori     $t6, $t6, 0x5658        # 'XVM1' ~26
        .endif
        .if DSR                         # (--dsr1 images) + 'XVR1' = DSR1, ~25-30: differs from 'XVM1' in bits 16-20
        xor     $t8, $t8, $t6
        srl     $t8, $t8, 21
        bnez    $t8, 5f
        .else
        bne     $t8, $t6, 5f
        .endif
        ori     $t5, $zero, 9
        ori     $t5, $zero, 30 - 5 * DSM5
5:      multu   $t5, $s2
        lw      $t2, %lo(QH + 8)($t9)   # the new entry (old tail)
        ori     $t6, $zero, 1
        mflo    $t5
        srl     $t5, $t5, 11
        addiu   $t5, $t5, 2
        sltiu   $t7, $t5, 256
        bnez    $t7, 6f
        sw      $s3, 0($t2)
        ori     $t5, $zero, 255
6:      sw      $s4, 4($t2)
        sw      $s0, 8($t2)
        sh      $s2, 0xc($t2)
        sb      $t5, 0xe($t2)
        sb      $t6, 0xf($t2)
        b       pret
        sw      $t1, %lo(QH + 8)($t9)   # tail = next
psync:  move    $a0, $s0
        move    $a1, $s1
        jal     DECODE
        move    $a2, $s2
pret:   lw      $ra, 36($sp)
        lw      $s0, 32($sp)
        lw      $s1, 28($sp)
        lw      $s2, 24($sp)
        lw      $s3, 20($sp)
        lw      $s4, 16($sp)
        jr      $ra
        addiu   $sp, $sp, 40

# dq_cost (from dq_walk's idle mode, s0 = entry): t2 = lines the entry needs = (cost << COSTSH) + MARGIN, or 0x7fff
# (never fits) with GPUIDLE while the GPU is busy (GPUSTAT bit 26 clear or DMA2 active); t3 = root counter 1 (hblanks)
dq_cost:
        lbu     $t2, 0xe($s0)
        lui     $t3, 0x1f80
        .if GPUIDLE
        lw      $t0, 0x1814($t3)        # GPUSTAT
        lw      $t1, 0x10a8($t3)        # DMA2 CHCR
        srl     $t0, $t0, 26
        andi    $t0, $t0, 1
        srl     $t1, $t1, 24
        andi    $t1, $t1, 1
        sltu    $t0, $t1, $t0           # ready and no DMA
        bnez    $t0, 1f
        nop
        ori     $t2, $zero, 0x7fff - MARGIN
        .endif
1:      sll     $t2, $t2, COSTSH
        addiu   $t2, $t2, MARGIN
        lhu     $t3, 0x1110($t3)
        jr      $ra
        nop                             # (the caller uses t3 at once)

# present's idle callback (EBV+12): a0 = hblank deadline, a1 = vblanks already passed; then the previous callback
dq_idle:
        .if NOIDLE == 0
        addiu   $sp, $sp, -24
        sw      $ra, 20($sp)
        sw      $a0, 16($sp)
        jal     dq_ok
        sw      $a1, 12($sp)
        beqz    $v0, 1f
        lw      $t0, 12($sp)
        lw      $a2, 16($sp)
        sll     $t1, $t0, 8             # late * 263 = late * 256 + late * 7
        sll     $t2, $t0, 3
        subu    $t2, $t2, $t0
        addu    $t1, $t1, $t2
        addu    $a2, $a2, $t1
        .if DIAG                        # test builds: +28 sum of lines left at entry (> 0), +32 last late, +36 last lines
        lui     $t3, 0x1f80             # left, +40 calls with none left, +44 calls in a late frame
        lhu     $t3, 0x1110($t3)
        lui     $t9, %hi(QH)
        subu    $t3, $a2, $t3
        sll     $t3, $t3, 16
        sra     $t3, $t3, 16
        sw      $t0, %lo(QH + 32)($t9)
        sw      $t3, %lo(QH + 36)($t9)
        blez    $t3, 3f
        lw      $t4, %lo(QH + 40)($t9)
        lw      $t4, %lo(QH + 28)($t9)
        nop
        addu    $t4, $t4, $t3
        b       4f
        sw      $t4, %lo(QH + 28)($t9)
3:      nop
        addiu   $t4, $t4, 1
        sw      $t4, %lo(QH + 40)($t9)
4:      beqz    $t0, 5f
        lw      $t4, %lo(QH + 44)($t9)
        nop
        addiu   $t4, $t4, 1
        sw      $t4, %lo(QH + 44)($t9)
5:
        .endif
        move    $a0, $zero
        jal     dq_walk
        ori     $a1, $zero, 3
1:      lw      $ra, 20($sp)
        addiu   $sp, $sp, 24
        .endif
        j       EXIDLE
        nop
        .endif
