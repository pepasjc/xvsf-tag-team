/* 8 MB: what the first battle of a boot reads once, read while the main menu is up (docs/LOADTIME.md 27).
 *
 * The drive has nothing to do in the main menu: its music is not on the disc.  This code sits behind the achievements'
 * menu module (tools/ach/mshach.py TAIL_SECTORS), comes in with OPE.ARC and is called in every frame of the menu with 8MB MODE ON
 * (ap8menu.S), once the last word of its sector is there (ahead.S ah_pre8).  It reads, one after the other on the disc: the voice engine, the 8 MB loader, COMMON.SN8 and its far part,
 * to their places in upper RAM.  Nothing depends on it: the VS sequence and the load check each piece by its word sum and
 * read what is not there, as they did before.
 *
 * The reader is the one of the battle's list (s8/list8.c), with the list at the same place.  This page goes with the next file
 * the game reads, so two of the game's functions stop the list and take the hooks out first: the file read (l_gate) and
 * the XA player's command (x_gate).  Back in the menu it goes on, when no XA plays. */
#define PRE8
#include "s8/s8.h"
#include "s8/list8.h"
/* one sector has to do: the list's place in a register, and the game's functions by name (jal) */
static inline __attribute__((always_inline)) struct lst *lst_at(void)
{
    struct lst *v = L;
    __asm__("" : "+r"(v));
    return v;
}
#undef L
#define L lst_at()
__asm__(".globl g_sync\ng_sync = 0x80014acc\n.globl g_readycb\ng_readycb = 0x80014b20\n.globl g_control\ng_control = 0x80014c70\n"
    ".globl g_sector\ng_sector = 0x80014f10\n.globl g_topos\ng_topos = 0x80014f94\n.globl g_toint\ng_toint = 0x80015098\n"
    ".globl g_flush\ng_flush = 0x80016050\n.globl g_ask\ng_ask = 0x8007ccec\n");
extern int g_sync(int, u8 *), g_control(int, u8 *, u8 *), g_sector(void *, int), g_toint(u8 *), g_ask(void);
extern u8 *g_topos(int, u8 *);
extern void *g_readycb(void *), g_flush(void);

static void l_hook(struct lst *v, int on);
#include "s8/list8.c"

/* the hooks: what stands there against what is to stand there, in and out the same way */
void x_gate(void);
static u32 *const hat[6] = { (u32 *)0x8007ccecu, (u32 *)0x8007ccf0u, (u32 *)0x80024554u, (u32 *)0x80024558u, (u32 *)0x8007c380u, (u32 *)0x8007c384u };
static u32 hw[6] = { 0x03e00008u, 0x00001021u, 0, 0, 0, 0 };           /* jr ra ; move v0,zero ; pre8(): the two jumps */
static __attribute__((noinline)) void l_hook(struct lst *v, int on)
{
    int i;
    (void)v; (void)on;
    for (i = 0; i < 6; i++) { u32 *p = hat[i], w = *p; *p = hw[i]; hw[i] = w; }
    l_flush();
}

__asm__(".section .text.start, \"ax\"\n.set push\n.set noreorder\n"
    " b pre8_in\n nop\n.globl pre8_tab\npre8_tab: .word 0x38455250\n .space 56\n"
    "pre8_in: addiu $sp, $sp, -24\n sw $ra, 16($sp)\n jal pre8\n nop\n lw $ra, 16($sp)\n lw $v0, pre8_tab + 52\n"
    " addiu $sp, $sp, 24\n jr $v0\n nop\n.set pop\n");       /* (from ap8menu.S ap8mark, on to MENUHOOK) */
#define PN 4
extern struct { u32 magic; struct ljob f[PN]; u32 menuhook, sum; } pre8_tab;       /* mkap8.py; sum + the words of the last file = 0 */

__asm__(".section .text\n.set push\n.set noreorder\n"
    "x_gate: addiu $sp, $sp, -32\n sw $ra, 28($sp)\n sw $a0, 16($sp)\n jal l_stop\n sw $a1, 20($sp)\n lw $ra, 28($sp)\n"
    " lw $a0, 16($sp)\n lw $a1, 20($sp)\n j 0x8007c380\n addiu $sp, $sp, 32\n.set pop\n");

static u32 state;

static int intact(void)                         /* the file that is read last: this boot has them all */
{
    const u32 *w = (const u32 *)pre8_tab.f[PN - 1].dst, *e = w + pre8_tab.f[PN - 1].n * 512;
    u32 s = pre8_tab.sum;
    do s += *w++; while (w != e);
    return !s;
}

void pre8(void)
{
    struct lst *v = L;
    int i;
    if (!state) {
        state = 2;
        if (intact()) return;
        state = 1;
        v->st = L_OFF; v->cur = v->left = 0; v->nj = PN;
        for (i = 0; i < PN; i++) v->j[i] = pre8_tab.f[i];
        hw[2] = 0x08000000u | ((u32)l_gate >> 2 & 0x3ffffffu);
        hw[4] = 0x08000000u | ((u32)x_gate >> 2 & 0x3ffffffu);
    }
    if (state != 1) return;
    if (v->st == L_OFF) {
        if (v->cur >= v->nj) { state = 2; return; }
        if (g_ask()) return;     /* the title's voice still plays */
    }
    l_pump();
}
