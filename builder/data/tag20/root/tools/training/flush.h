/* psx_flush_cache: the BIOS call, with interrupts off, because it isolates the cache. The game's
 * programs have no such function at a fixed address in every build. */
extern void psx_flush_cache(void);
__asm__(
"   .section .text.psx_flush_cache,\"ax\"\n   .set push\n   .set noreorder\n   .set noat\n"
"   .globl psx_flush_cache\n"
"psx_flush_cache:\n"
"   addiu $sp, $sp, -32\n"
"   sw    $ra, 28($sp)\n"
"   sw    $s0, 24($sp)\n"
"   mfc0  $s0, $12\n"
"   li    $t0, -2\n"
"   and   $t0, $s0, $t0\n"
"   mtc0  $t0, $12\n"
"   nop\n"
"   li    $t2, 0xA0\n"
"   jalr  $t2\n"
"   li    $t1, 0x44\n"
"   mtc0  $s0, $12\n"
"   lw    $ra, 28($sp)\n"
"   lw    $s0, 24($sp)\n"
"   jr    $ra\n"
"   addiu $sp, $sp, 32\n"
"   .set pop\n   .previous\n"
);
