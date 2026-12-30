/* MvC --defer: the entry of the deferred-read image (defer.h, common/tagload/defer.c), called in the loader's place when the
 * loader is done (glue.S tl_wrap: `jr $t0` with the entry's address, a0 unused).  The image is anywhere in RAM then: copy the
 * part before the entry to its place (the tile decode arena's tail, the RAM of the loader blob) and write the hooks.  Runs
 * where it was read, so nothing in it depends on its address.  Returns 1 to glue.S. */
#define DEFER_TYPES
#include "defer.h"
#define STR_(x) #x
#define STR(x) STR_(x)
extern u32 dfr_entry[];
struct darg darg __attribute__((section(".darg"))) = { (u32)dfr_entry };

__asm__(".section .entry,\"ax\"\n.globl dfr_entry\n.set noreorder\ndfr_entry:\n"
    " addiu $t4, $t0, 9f - dfr_entry\n"
    " li $t1, " STR(DEFER_AT) "\n lui $t2, %hi(dfr_entry)\n addiu $t2, $t2, %lo(dfr_entry)\n"
    " subu $t3, $t2, $t1\n subu $t0, $t0, $t3\n"                      /* the image's start */
    "1: lw $t3, 0($t0)\n addiu $t0, $t0, 4\n sw $t3, 0($t1)\n addiu $t1, $t1, 4\n bne $t1, $t2, 1b\n nop\n"
    " lui $t1, %hi(dfr_stock)\n addiu $t1, $t1, %lo(dfr_stock)\n addiu $t2, $t1, 40\n"      /* the hooked words' addresses */
    "2: lw $t3, 0($t4)\n lw $t0, 0($t1)\n addiu $t4, $t4, 4\n addiu $t1, $t1, 8\n bne $t1, $t2, 2b\n sw $t3, 0($t0)\n"
    " addiu $sp, $sp, -24\n sw $ra, 16($sp)\n li $v0, " STR(FLUSHCACHE) "\n jalr $v0\n nop\n lw $ra, 16($sp)\n addiu $sp, $sp, 24\n"
    " jr $ra\n li $v0, 1\n"
    "9: jal dfr_tick\n j dfr_cmd\n nop\n j dfr_ask\n nop\n"             /* what is written there (data) */
    ".set reorder\n.previous");
