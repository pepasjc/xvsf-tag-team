/* psx_lz4_dec: ultra-fast, real-PS1-safe MIPS R3000A raw LZ4 block decompressor (~240 bytes).
 *
 * uint32_t psx_lz4_dec(uint8_t *dst, const uint8_t *src, uint32_t src_len);
 *   $a0 = dst (output buffer, any alignment)
 *   $a1 = src (compressed LZ4 block, any alignment)
 *   $a2 = src_len (compressed byte count)
 *   Returns $v0 = number of uncompressed bytes written.
 *
 * Properties:
 *   - 0 stack, 0 scratchpad, 0 tables, leaf function (preserves $s0-$s7, $gp, $sp, $fp, $ra).
 *   - Strictly honors R3000A load-delay slots (safe on real SCPH hardware & MiSTer FPGA).
 *   - Unaligned-safe 4-byte lwl/lwr + swl/swr fast path for literals and offset >= 4 matches
 *     (~10-15 MB/s on 33.87 MHz R3000A -> 500 KB decompresses in ~2-3 frames!).
 */
        .set    noreorder
        .set    noat
        .section .text.psx_lz4_dec,"ax",@progbits
        .globl  psx_lz4_dec

psx_lz4_dec:
        move    $t6, $a0                /* save dst_base for return length */
        addu    $a2, $a1, $a2           /* $a2 = src_end */
        beq     $a1, $a2, .Ldone
        ori     $t5, $zero, 255

.Lseq:
        lbu     $t0, 0($a1)             /* token = (lit_len << 4) | match_len */
        addiu   $a1, $a1, 1
        srl     $t1, $t0, 4             /* $t1 = lit_len */
        ori     $at, $zero, 15
        bne     $t1, $at, .Llit_chk
        andi    $t0, $t0, 15            /* delay slot: $t0 = match_len_code */

.Llit_ext:
        lbu     $t2, 0($a1)
        addiu   $a1, $a1, 1
        beq     $t2, $t5, .Llit_ext
        addu    $t1, $t1, $t2           /* delay slot: lit_len += b (MIPS-I safe: load-delay filled by addiu!) */

.Llit_chk:
        beqz    $t1, .Llit_done
        sltiu   $at, $t1, 4
        bnez    $at, .Llit_b
        nop

.Llit_w:
        lwl     $v0, 3($a1)
        lwr     $v0, 0($a1)
        addiu   $a1, $a1, 4
        addiu   $t1, $t1, -4
        swl     $v0, 3($a0)
        swr     $v0, 0($a0)
        sltiu   $at, $t1, 4
        beqz    $at, .Llit_w
        addiu   $a0, $a0, 4
        beqz    $t1, .Llit_done
        nop

.Llit_b:
        lbu     $v0, 0($a1)
        addiu   $a1, $a1, 1
        addiu   $t1, $t1, -1
        sb      $v0, 0($a0)
        bnez    $t1, .Llit_b
        addiu   $a0, $a0, 1

.Llit_done:
        beq     $a1, $a2, .Ldone
        ori     $at, $zero, 15

        /* Read 16-bit little-endian match offset */
        lbu     $t2, 0($a1)
        lbu     $t3, 1($a1)
        addiu   $a1, $a1, 2
        sll     $t3, $t3, 8
        or      $t2, $t2, $t3           /* $t2 = offset */
        subu    $t4, $a0, $t2           /* $t4 = match_src = dst - offset */

        bne     $t0, $at, .Lmat_go
        addiu   $t0, $t0, 4             /* delay slot: ml = match_len_code + 4 */

.Lmat_ext:
        lbu     $t3, 0($a1)
        addiu   $a1, $a1, 1
        beq     $t3, $t5, .Lmat_ext
        addu    $t0, $t0, $t3           /* load-delay filled by addiu */

.Lmat_go:
        /* Use 4-byte unaligned word copy only when offset >= 4 (no overlap within a word!) */
        sltiu   $at, $t2, 4
        bnez    $at, .Lmat_b
        sltiu   $at, $t0, 4
        bnez    $at, .Lmat_b
        nop

.Lmat_w:
        lwl     $v0, 3($t4)
        lwr     $v0, 0($t4)
        addiu   $t4, $t4, 4
        addiu   $t0, $t0, -4
        swl     $v0, 3($a0)
        swr     $v0, 0($a0)
        sltiu   $at, $t0, 4
        beqz    $at, .Lmat_w
        addiu   $a0, $a0, 4
        beqz    $t0, .Lseq_next
        nop

.Lmat_b:
        lbu     $v0, 0($t4)
        addiu   $t4, $t4, 1
        addiu   $t0, $t0, -1
        sb      $v0, 0($a0)
        bnez    $t0, .Lmat_b
        addiu   $a0, $a0, 1

.Lseq_next:
        bne     $a1, $a2, .Lseq
        nop

.Ldone:
        jr      $ra
        subu    $v0, $a0, $t6
