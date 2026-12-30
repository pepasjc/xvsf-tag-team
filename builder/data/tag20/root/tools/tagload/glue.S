        .set noreorder
        .section .chunka_head, "ax"
        .globl glue, effglue, flushcache, dirent, tl_dbg
#ifdef DSR
glue:   j       hook2                   /* hook() + the DSR1 block (tagload.c) */
#else
glue:   j       hook
#endif
        addiu   $a1, $sp, 0x38          /* a1 = &list in the battle loader frame */
effglue:
        j       effhook
        addiu   $a2, $sp, 0x38          /* a2 = &list */
/* BIOS FlushCache inside a critical section.  FlushCache isolates the cache; an interrupt taken in
 * that window (the CD drive finishing a read) runs the exception handler from the isolated cache
 * and never comes back.  EnterCriticalSection / ExitCriticalSection = syscall with a0 = 1 / 2. */
flushcache:
        addiu   $sp, $sp, -0x18
        sw      $ra, 0x10($sp)
        li      $a0, 1
        syscall
        li      $t2, 0xa0
        jalr    $t2
        li      $t1, 0x44               /* BIOS A(0x44) FlushCache */
        li      $a0, 2
        syscall
        lw      $ra, 0x10($sp)
        nop
        jr      $ra
        addiu   $sp, $sp, 0x18
        .section .chunkf_data, "aw"
        .balign 8
        .space 4                        /* directory entries must sit at 4 mod 8 (same residue as the game file table) */
        .globl bossdirent, bk
dirent: .space 8                        /* MSF + size of the directory sector (disc builder) */
bossdirent: .space 8                    /* MSF + size of the boss directory sector (disc builder) */
bk:     .space 16                       /* two exchanged file-table entries */
        .byte 0xff, 0xff, 0, 0          /* characters they belong to: none */
        .section .dbg, "aw"
tl_dbg: .space 12
#ifdef APODLG
        .globl apo_ptr, apoent
#ifdef APO8                             /* 8 MB disc: .dbg bytes 12..14 are the 8 MB module's (ap8 / title / effp) */
        .section .chunkf_data, "aw"
#endif
apo_ptr: .space 4                       /* glyph base of the Apocalypse dialogue (tools/apodlg.py APO_PTR) */
        .section .ramb, "ax"
        .balign 8
        .space 4                        /* file entries at 4 mod 8 (the game file table's residue) */
apoent: .space 8 * 19                   /* MSF + size of the 19 dialogue tile files (disc builder) */
#endif
#ifdef DEFER
/* defer.c: the second directory sector.  A hooked function starts with `j dfr_sN; nop`; its own first two instructions are in
 * dfr_hook, followed by the jump behind them. */
        .section .ram2h, "ax"
        .word   dspr
        .globl  dfr_hook
dfr_hook:
k0:     lui     $v0, %hi(0x80053dc2)
        lh      $v0, %lo(0x80053dc2)($v0)
        j       0x8004e954
        nop
        j       dfr_s0
        .word   0x8004e94c
k1:     .word   0x~~~~~~~~, 0x~~~~~~~~
        j       0x8004e498
        nop
        j       dfr_s1
        .word   0x8004e490
k2:     .word   0x~~~~~~~~, 0x~~~~~~~~
        j       0x8004f1d0
        nop
        j       dfr_s2
        .word   0x8004f1c8
dfr_s0: addiu   $sp, $sp, -24           /* the driver's tick: not while the reads run */
        sw      $ra, 16($sp)
        jal     dfr_step
        nop
        lw      $ra, 16($sp)
        bnez    $v0, k0
        addiu   $sp, $sp, 24
        jr      $ra
        nop
dfr_s1: addiu   $sp, $sp, -32           /* a command */
        sw      $ra, 16($sp)
        sw      $a0, 20($sp)
        jal     dfr_gate
        sw      $a1, 24($sp)
        lw      $a0, 20($sp)
        lw      $a1, 24($sp)
        lw      $ra, 16($sp)
        j       k1
        addiu   $sp, $sp, 32
dfr_s2: addiu   $sp, $sp, -24           /* its stop */
        sw      $ra, 16($sp)
        jal     dfr_gate
        li      $a0, -1
        lw      $ra, 16($sp)
        j       k2
        addiu   $sp, $sp, 24
#endif
