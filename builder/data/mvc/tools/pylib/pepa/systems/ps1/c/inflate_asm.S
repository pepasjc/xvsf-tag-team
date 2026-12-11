# Hand-tuned MIPS R3000A raw DEFLATE symbol/match inner loop.
# Scratchpad (0x1F800000) layout:
#   +0x000: u16 lfast[256]  (lfb = 8, entry = (len << 9) | sym)
#   +0x200: u16 dfast[64]   (dfb = 6, entry = (len << 9) | sym)
#   +0x280: u32 ltab[29]    (u16 lbase, u8 lext, u8 lmask)
#   +0x2F4: u32 dtab[30]    (u16 dbase, u8 dext, u8 0)
# InflateSm at INFLATE_SM_ADDR (inflate.h; 0x80033200 in Chrono Trigger):
#   +0x00: u16 lcnt[16]
#   +0x20: u16 dcnt[16]
#   +0x40: u16 dsym[32]
#
# int inflate_block_asm(InfState *st)
#   0x00: out, 0x04: in, 0x08: lim, 0x0C: bb, 0x10: bc, 0x14: lsym
# Returns 0 on EOB (sym == 256), -1 on error.

#include "inflate_cfg.h"

    .set noreorder
    .set noat
    .text
    .globl inflate_block_asm

inflate_block_asm:
    addiu   $sp, $sp, -0x40
    sw      $ra, 0x34($sp)
    sw      $fp, 0x30($sp)
    sw      $s7, 0x2C($sp)
    sw      $s6, 0x28($sp)
    sw      $s5, 0x24($sp)
    sw      $s4, 0x20($sp)
    sw      $s3, 0x1C($sp)
    sw      $s2, 0x18($sp)
    sw      $s1, 0x14($sp)
    sw      $s0, 0x10($sp)
    sw      $a0, 0x38($sp)

    lw      $s0, 0x00($a0)          # out
    lw      $s1, 0x04($a0)          # in
    lw      $s2, 0x08($a0)          # lim
    lw      $s3, 0x0C($a0)          # bb
    lw      $s4, 0x10($a0)          # bc
    lw      $s6, 0x14($a0)          # lsym
    lui     $s5, 0x1F80             # Scratchpad base 0x1F800000
    lui     $s7, (INFLATE_SM_ADDR >> 16) & 0xFFFF
    ori     $s7, $s7, INFLATE_SM_ADDR & 0xFFFF  # &sm

# --- Main symbol decode loop -------------------------------------------------
.Lloop:
    slti    $t1, $s4, 16
    bnez    $t1, .Lrefill_lit
    andi    $t2, $s3, 0xFF          # delay slot: bb & 255
.Ldec_lit:
    sll     $t2, $t2, 1
    addu    $t2, $t2, $s5
    lh      $t3, 0($t2)             # signed 16-bit Scratchpad load (>0 hit, <0 subtable, 0 err)
    nop                             # R3000A load delay slot
    blez    $t3, .Lsub_lit
    andi    $t4, $t3, 0x1FF         # delay slot: sym
    srl     $t5, $t3, 9             # len = e >> 9
    srlv    $s3, $s3, $t5
    sltiu   $t6, $t4, 256
    beqz    $t6, .Lnot_lit
    subu    $s4, $s4, $t5           # delay slot: bc -= len
    sb      $t4, 0($s0)
    b       .Lloop
    addiu   $s0, $s0, 1             # delay slot: out++

.Lrefill_lit:
    sltu    $t0, $s1, $s2
    beqz    $t0, .Lmore_lit
    addiu   $t9, $s4, 16
.Lrefill_lit2:
    lhu     $t0, 0($s1)
    addiu   $s1, $s1, 2             # load delay slot
    sllv    $t0, $t0, $s4
    or      $s3, $s3, $t0
    move    $s4, $t9
    b       .Ldec_lit
    andi    $t2, $s3, 0xFF

.Lmore_lit:
    jal     in_more
    move    $a0, $s1
    move    $s2, $v0
    b       .Lrefill_lit2
    addiu   $t9, $s4, 16

.Lsub_lit:
    beqz    $t3, .Lerr
    srl     $t0, $s3, 8             # delay slot: bb >> 8 (>= 8 valid bits)
    srl     $t1, $t3, 12
    andi    $t1, $t1, 7             # sub_bits (1..7)
    addiu   $t2, $zero, 1
    sllv    $t2, $t2, $t1
    addiu   $t2, $t2, -1            # mask = (1 << sub_bits) - 1
    and     $t0, $t0, $t2           # idx = (bb >> 8) & mask
    andi    $t1, $t3, 0x0FFF        # sub_off (u16 index)
    addu    $t0, $t0, $t1
    sll     $t0, $t0, 1
    addu    $t0, $t0, $s6           # &lsub[sub_off + idx]
    lhu     $t3, 0($t0)             # 1 Main RAM load -> (len << 9) | sym
    nop                             # R3000A load delay slot
    beqz    $t3, .Lerr
    andi    $t4, $t3, 0x1FF         # delay slot: sym
    srl     $t5, $t3, 9             # len (9..15)
    srlv    $s3, $s3, $t5
    sltiu   $t6, $t4, 256
    beqz    $t6, .Lnot_lit
    subu    $s4, $s4, $t5           # delay slot: bc -= len
    sb      $t4, 0($s0)
    b       .Lloop
    addiu   $s0, $s0, 1

# --- EOB or Match ------------------------------------------------------------
.Lnot_lit:
    addiu   $t4, $t4, -256
    beqz    $t4, .Ldone_ok
    addiu   $fp, $t4, -1            # delay slot: $fp = sym - 257
    sltiu   $t0, $fp, 29
    beqz    $t0, .Lerr
    slti    $t1, $s4, 16            # delay slot: bc < 16?
    bnez    $t1, .Lrefill_lext
    sll     $t4, $fp, 2             # delay slot: (sym-257)*4
.Ldo_lext:
    addu    $t4, $t4, $s5
    lhu     $t6, 0x280($t4)         # lbase
    lbu     $t7, 0x282($t4)         # lext
    lbu     $t8, 0x283($t4)         # lmask
    slti    $t1, $s4, 16            # load delay slot (pre-check? wait: bc changes below!)
    and     $t0, $s3, $t8           # bb & lmask
    addu    $fp, $t6, $t0           # $fp = len = lbase + extra
    srlv    $s3, $s3, $t7
    subu    $s4, $s4, $t7

    # Refill before distance Huffman decode
    slti    $t1, $s4, 16
    bnez    $t1, .Lrefill_dist
    andi    $t2, $s3, 0x3F          # delay slot: bb & 63
.Ldec_dist:
    sll     $t2, $t2, 1
    addu    $t2, $t2, $s5
    lhu     $t3, 0x200($t2)         # dfast[bb & 63]
    nop                             # load delay slot
    beqz    $t3, .Lslow_dist
    andi    $t4, $t3, 0x1FF         # delay slot: ds
    srl     $t5, $t3, 9
    srlv    $s3, $s3, $t5
    subu    $s4, $s4, $t5
.Lgot_ds:
    sltiu   $t0, $t4, 30
    beqz    $t0, .Lerr
    slti    $t1, $s4, 16            # delay slot: bc < 16?
    bnez    $t1, .Lrefill_dext
    sll     $t2, $t4, 2             # delay slot: ds * 4
.Ldo_dext:
    addu    $t2, $t2, $s5
    lhu     $t7, 0x2F4($t2)         # dbase
    lbu     $t8, 0x2F6($t2)         # dext
    addiu   $t0, $zero, 1           # load delay slot for lbu $t8
    sllv    $t0, $t0, $t8           # 1 << dext
    addiu   $t0, $t0, -1            # (1 << dext) - 1
    and     $t0, $s3, $t0           # bb & mask
    addu    $t7, $t7, $t0           # dist = dbase + extra
    srlv    $s3, $s3, $t8
    subu    $s4, $s4, $t8

# --- Match copy: $s0 = out, $fp = len (>=3), $t7 = dist (>=1) ----------------
    subu    $t2, $s0, $t7           # from = out - dist
    sltiu   $t0, $t7, 4             # dist < 4?
    bnez    $t0, .Lcopy_small_dist
    sltiu   $t1, $fp, 4             # delay slot: len < 4?
    bnez    $t1, .Lcopy_byte
    xor     $t3, $s0, $t2           # delay slot: check alignment match
    andi    $t3, $t3, 3
    bnez    $t3, .Lcopy_u4
    sltiu   $t1, $fp, 8             # delay slot: len < 8?
    bnez    $t1, .Lcopy_u4
    andi    $t3, $s0, 3             # delay slot: out & 3
    # Aligned 4-byte copy: align out to 4 bytes first
    beqz    $t3, .Lcopy_a4
    nop
.Lalign_a4:
    lbu     $t0, 0($t2)
    addiu   $t2, $t2, 1
    addiu   $fp, $fp, -1
    sb      $t0, 0($s0)
    addiu   $s0, $s0, 1
    andi    $t3, $s0, 3
    bnez    $t3, .Lalign_a4
    nop
.Lcopy_a4:
    sltiu   $t0, $t7, 8             # dist < 8? (dist==4..7 cannot unroll 8B!)
    bnez    $t0, .Lcopy_a4_lp
    sltiu   $t1, $fp, 8
    bnez    $t1, .Lcopy_a4_tail
    nop
.Lcopy_a8_lp:
    lw      $t0, 0($t2)
    lw      $t4, 4($t2)
    addiu   $t2, $t2, 8
    addiu   $fp, $fp, -8
    sw      $t0, 0($s0)
    sw      $t4, 4($s0)
    sltiu   $t1, $fp, 8
    beqz    $t1, .Lcopy_a8_lp
    addiu   $s0, $s0, 8
.Lcopy_a4_tail:
    sltiu   $t1, $fp, 4
    bnez    $t1, .Lcopy_rem
    nop
.Lcopy_a4_lp:
    lw      $t0, 0($t2)
    addiu   $t2, $t2, 4
    addiu   $fp, $fp, -4
    sw      $t0, 0($s0)
    sltiu   $t1, $fp, 4
    beqz    $t1, .Lcopy_a4_lp
    addiu   $s0, $s0, 4
.Lcopy_rem:
    bnez    $fp, .Lcopy_byte
    nop
    b       .Lloop
    nop

# Unaligned 4-byte copy (dist >= 4, len >= 4)
.Lcopy_u4:
    lwl     $t0, 3($t2)
    lwr     $t0, 0($t2)
    addiu   $t2, $t2, 4
    addiu   $fp, $fp, -4
    swl     $t0, 3($s0)
    swr     $t0, 0($s0)
    sltiu   $t1, $fp, 4
    beqz    $t1, .Lcopy_u4
    addiu   $s0, $s0, 4
    bnez    $fp, .Lcopy_byte
    nop
    b       .Lloop
    nop

# Small dist (< 4): optimize dist == 1 RLE fill when len >= 8
.Lcopy_small_dist:
    addiu   $t0, $t7, -1
    bnez    $t0, .Lcopy_byte
    sltiu   $t1, $fp, 8
    bnez    $t1, .Lcopy_byte
    lbu     $t0, 0($t2)             # load byte to repeat
    nop
    sll     $t4, $t0, 8
    or      $t0, $t0, $t4
    sll     $t4, $t0, 16
    or      $t0, $t0, $t4           # $t0 = 0xBBBBBBBB
    andi    $t3, $s0, 3
    beqz    $t3, .Lrle_w
    nop
.Lrle_align:
    sb      $t0, 0($s0)
    addiu   $s0, $s0, 1
    addiu   $fp, $fp, -1
    andi    $t3, $s0, 3
    bnez    $t3, .Lrle_align
    nop
.Lrle_w:
    sltiu   $t1, $fp, 16
    bnez    $t1, .Lrle_w4
    nop
.Lrle_w16:
    sw      $t0, 0($s0)
    sw      $t0, 4($s0)
    sw      $t0, 8($s0)
    sw      $t0, 12($s0)
    addiu   $fp, $fp, -16
    sltiu   $t1, $fp, 16
    beqz    $t1, .Lrle_w16
    addiu   $s0, $s0, 16
.Lrle_w4:
    sltiu   $t1, $fp, 4
    bnez    $t1, .Lrle_b
    nop
.Lrle_w4_lp:
    sw      $t0, 0($s0)
    addiu   $fp, $fp, -4
    sltiu   $t1, $fp, 4
    beqz    $t1, .Lrle_w4_lp
    addiu   $s0, $s0, 4
.Lrle_b:
    beqz    $fp, .Lloop
    nop
.Lrle_b_lp:
    sb      $t0, 0($s0)
    addiu   $fp, $fp, -1
    bnez    $fp, .Lrle_b_lp
    addiu   $s0, $s0, 1
    b       .Lloop
    nop

# Generic byte copy ($fp >= 1)
.Lcopy_byte:
    lbu     $t0, 0($t2)
    addiu   $t2, $t2, 1
    addiu   $fp, $fp, -1
    sb      $t0, 0($s0)
    bnez    $fp, .Lcopy_byte
    addiu   $s0, $s0, 1
    b       .Lloop
    nop

# --- Cold refill / slow-decode handlers --------------------------------------
.Lrefill_lext:
    sltu    $t0, $s1, $s2
    beqz    $t0, .Lmore_lext
    addiu   $t9, $s4, 16
.Lrefill_lext2:
    lhu     $t0, 0($s1)
    addiu   $s1, $s1, 2
    sllv    $t0, $t0, $s4
    or      $s3, $s3, $t0
    move    $s4, $t9
    b       .Ldo_lext
    sll     $t4, $fp, 2

.Lmore_lext:
    jal     in_more
    move    $a0, $s1
    move    $s2, $v0
    b       .Lrefill_lext2
    addiu   $t9, $s4, 16

.Lrefill_dist:
    sltu    $t0, $s1, $s2
    beqz    $t0, .Lmore_dist
    addiu   $t9, $s4, 16
.Lrefill_dist2:
    lhu     $t0, 0($s1)
    addiu   $s1, $s1, 2
    sllv    $t0, $t0, $s4
    or      $s3, $s3, $t0
    move    $s4, $t9
    b       .Ldec_dist
    andi    $t2, $s3, 0x3F

.Lmore_dist:
    jal     in_more
    move    $a0, $s1
    move    $s2, $v0
    b       .Lrefill_dist2
    addiu   $t9, $s4, 16

.Lslow_dist:
    addiu   $a0, $s7, 0x20          # sm.dcnt
    bal     .Lslow_decode
    addiu   $a1, $s7, 0x40          # sm.dsym
    beqz    $v1, .Lerr
    move    $t4, $v0                # ds
    srlv    $s3, $s3, $v1
    b       .Lgot_ds
    subu    $s4, $s4, $v1

.Lrefill_dext:
    sltu    $t0, $s1, $s2
    beqz    $t0, .Lmore_dext
    addiu   $t9, $s4, 16
.Lrefill_dext2:
    lhu     $t0, 0($s1)
    addiu   $s1, $s1, 2
    sllv    $t0, $t0, $s4
    or      $s3, $s3, $t0
    move    $s4, $t9
    b       .Ldo_dext
    sll     $t2, $t4, 2

.Lmore_dext:
    sw      $t4, 0x3C($sp)          # save ds across in_more
    jal     in_more
    move    $a0, $s1
    lw      $t4, 0x3C($sp)
    move    $s2, $v0
    b       .Lrefill_dext2
    addiu   $t9, $s4, 16

# Slow bit-by-bit canonical Huffman decoder (>fb bits).
# Args: $a0 = cnt ptr, $a1 = sym ptr, $s3 = bb (>= 16 valid bits)
# Returns: $v0 = sym, $v1 = len (0 on error). Preserves $s0..$s7, $fp.
.Lslow_decode:
    move    $t0, $zero              # code = 0
    move    $t1, $zero              # first = 0
    move    $t2, $zero              # index = 0
    move    $t3, $s3                # tmp_bb = bb
    addiu   $t4, $zero, 1           # l = 1
.Lslow_lp:
    andi    $t5, $t3, 1
    or      $t0, $t0, $t5
    srl     $t3, $t3, 1
    sll     $t5, $t4, 1
    addu    $t5, $t5, $a0
    lhu     $t5, 0($t5)             # c = cnt[l]
    subu    $t8, $t0, $t1           # load delay slot: code - first
    sltu    $t9, $t8, $t5
    bnez    $t9, .Lslow_hit
    addu    $t8, $t8, $t2           # delay slot: index + code - first
    addu    $t2, $t2, $t5           # index += c
    addu    $t1, $t1, $t5           # first += c
    sll     $t1, $t1, 1             # first <<= 1
    addiu   $t4, $t4, 1
    slti    $t9, $t4, 16
    bnez    $t9, .Lslow_lp
    sll     $t0, $t0, 1             # delay slot: code <<= 1
    jr      $ra
    move    $v1, $zero
.Lslow_hit:
    sll     $t8, $t8, 1
    addu    $t8, $t8, $a1
    lhu     $v0, 0($t8)             # sym
    move    $v1, $t4                # load delay slot: len
    jr      $ra
    nop

# --- Epilogue ----------------------------------------------------------------
.Ldone_ok:
    move    $v0, $zero
    b       .Lret
    nop
.Lerr:
    addiu   $v0, $zero, -1
.Lret:
    lw      $a0, 0x38($sp)
    nop
    sw      $s0, 0x00($a0)
    sw      $s1, 0x04($a0)
    sw      $s2, 0x08($a0)
    sw      $s3, 0x0C($a0)
    sw      $s4, 0x10($a0)
    lw      $ra, 0x34($sp)
    lw      $fp, 0x30($sp)
    lw      $s7, 0x2C($sp)
    lw      $s6, 0x28($sp)
    lw      $s5, 0x24($sp)
    lw      $s4, 0x20($sp)
    lw      $s3, 0x1C($sp)
    lw      $s2, 0x18($sp)
    lw      $s1, 0x14($sp)
    lw      $s0, 0x10($sp)
    jr      $ra
    addiu   $sp, $sp, 0x40
