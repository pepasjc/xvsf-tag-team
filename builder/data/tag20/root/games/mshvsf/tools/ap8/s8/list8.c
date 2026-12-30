/* The reader and the decoder of list8.h.
 *  - l_cb, libcd's data-ready callback: whole sectors with their headers (mode 0xa0); one that is not the expected one is
 *    waited for or read again.  The next job follows in the same command when it is next on the disc.
 *  - l_pump: commands only from the main program: the VS sequence's ticks, the loader's waits.  It never gives up, as the
 *    game's own file read.  An answer of the drive that does not come: CdSync(1) starts its own time limit again at every
 *    call, so LTIME vblanks after the command the library is told to forget it, and the drive gets pause, mode and read again.
 *  - While the list runs two functions of the game are hooked.  0x8007ccec "is XA playing?" says no: it asks the drive, and
 *    the first step of every file read (0x8007c0e0) would stop the list's read.  0x80024554, the file read: a file that has
 *    to come from the disc now stops the list first.  The compressed files (rdz8) are looked for in RAM before. */
#ifndef PRE8                                    /* pre8.c has its own includes, and the reader only */
#include "s8.h"
#include "list8.h"
#include <inflate.h>                            /* pepa.systems.ps1 c/ */
#endif

#ifndef PRE8
#define JUMPS       1
#define CDSYNC      ((int (*)(int, u8 *))0x80014acc)
#define CDREADYCB   ((void *(*)(void *))0x80014b20)
#define CDCONTROLF  ((int (*)(int, u8 *, u8 *))0x80014c70)
#define CDGETSECTOR ((int (*)(void *, int))0x80014f10)
#define INTTOPOS    ((u8 *(*)(int, u8 *))0x80014f94)
#define POSTOINT    ((int (*)(u8 *))0x80015098)
#define CDFLUSH     ((void (*)(void))0x80016050)
#else
#define JUMPS       0                           /* its files are one behind the other */
#define CDSYNC      g_sync
#define CDREADYCB   g_readycb
#define CDCONTROLF  g_control
#define CDGETSECTOR g_sector
#define INTTOPOS    g_topos
#define POSTOINT    g_toint
#define CDFLUSH     g_flush
#endif
#define CDBUSY      (*(volatile u8 *)0x8001e748u == 3)      /* libcd Intr.sync: the last command is not answered */
#define VCOUNT      (*(volatile u32 *)0x8001e364u)
#define FTAB        ((const u32 *)0x800247dcu)
#define ASK         ((volatile u32 *)0x8007ccecu)
#define RDAT        ((volatile u32 *)0x80024554u)
#ifndef PRE8
#define L_FILE      " jal l_file\n sw $a1, 20($sp)\n"
#else                                           /* the game reads a file: the menu's reader is not called again until its sector comes in anew */
#define L_FILE      " jal l_stop\n sw $a1, 20($sp)\n lui $t0, 0x801f\n sw $zero, 0x3fc8($t0)\n"
#endif
void l_gate(void);
void l_flush(void);

/* the file read's entry: idx, dst as they are; its first two instructions (glue.S rdent), and on */
__asm__(".section .text\n.set push\n.set noreorder\n.globl l_gate\n"
    "l_gate: addiu $sp, $sp, -32\n sw $ra, 28($sp)\n sw $a0, 16($sp)\n" L_FILE " lw $ra, 28($sp)\n"
    " lw $a0, 16($sp)\n lw $a1, 20($sp)\n addiu $sp, $sp, 32 - 0x30\n j 0x8002455c\n sw $ra, 0x2c($sp)\n"
    /* the BIOS FlushCache inside a critical section, as glue.S */
    "l_flush: addiu $sp, $sp, -24\n sw $ra, 16($sp)\n li $a0, 1\n syscall\n li $t2, 0xa0\n jalr $t2\n li $t1, 0x44\n"
    " li $a0, 2\n syscall\n lw $ra, 16($sp)\n nop\n jr $ra\n addiu $sp, $sp, 24\n.set pop\n");

#ifndef PRE8
static void l_hook(struct lst *v, int on)
{
    if (on) {
        v->w[0] = ASK[0]; v->w[1] = ASK[1]; v->w[2] = RDAT[0]; v->w[3] = RDAT[1];
        ASK[0] = 0x03e00008u; ASK[1] = 0x00001021u;                                 /* jr ra ; move v0,zero */
        RDAT[0] = 0x08000000u | ((u32)l_gate >> 2 & 0x3ffffffu); RDAT[1] = 0;
    } else { ASK[0] = v->w[0]; ASK[1] = v->w[1]; RDAT[0] = v->w[2]; RDAT[1] = v->w[3]; }
    l_flush();
}
#endif

static void l_cmd(struct lst *v, int c, u8 *p) { v->t0 = v->tc = VCOUNT; CDCONTROLF(c, p, 0); }

static void l_cb(int intr, u8 *res)
{
    struct lst *v = L;
    struct ljob *q;
    u32 h[3];
    int at;
    (void)res;
    if (v->st != L_READ || v->bad) return;
    if (intr != 1) { v->bad = 1; return; }
    CDGETSECTOR(h, 3);
    at = POSTOINT((u8 *)h) - (int)v->lba;
    if (at) {                                   /* of the place before the command; read over; or one was lost: again from there */
        if (!v->seek ? at > 0 || at < -LGAP : (u32)at < 16) v->bad = 1;
        return;
    }
    v->seek = 0;
    v->t0 = VCOUNT;
    CDGETSECTOR(v->dst, 512);
    v->lba++;
    if (v->left > 1) { v->dst += 2048; v->left--; return; }
    if (++v->cur < v->nj) {
        q = &v->j[v->cur];
        v->left = q->n; v->dst = q->dst;
        at = (int)(q->lba - v->lba);
        v->lba = q->lba;
        if (JUMPS && (u32)at > LGAP) v->st = L_JUMP;
        return;
    }
    v->left = 0;
    v->st = L_SEEK;
    if (!CDBUSY) l_cmd(v, 9, 0);                /* (else it would wait in here: l_free) */
    CDREADYCB(v->cb);
}

static void l_halt(struct lst *v)               /* the read stops; l_pump goes on from the next sector */
{
    if (v->st != L_READ && !(JUMPS && v->st == L_JUMP)) return;
    v->st = L_SEEK;
    CDREADYCB(v->cb);
    l_cmd(v, 9, 0);
}

static int l_late(struct lst *v)                /* the last command: 0 answered, 1 not yet, 2 not in time and forgotten */
{
    int r = CDSYNC(1, 0);
    if (r > 0) return 0;
    if (!r && VCOUNT - v->tc < LTIME) return 1;                /* (-1: common/cdlimit.py has given it up) */
    CDFLUSH();
    return 2;
}

void l_pump(void)
{
    struct lst *v = L;
    u8 loc[4];
    int k;
    if (v->st == L_OFF) {
        if (v->cur >= v->nj) return;
        l_hook(v, 1);
        v->tc = VCOUNT;
        v->st = L_ARMED;
    }
    if (v->st == L_READ && !v->bad && VCOUNT - v->t0 < 90) return;
    k = l_late(v);
    if (k) {
        if (k == 1) return;
        if (v->st == L_READ || (JUMPS && v->st == L_JUMP)) CDREADYCB(v->cb);
        v->st = L_ARMED;
        l_cmd(v, 9, 0);
        return;
    }
    if (v->st == L_READ) { l_halt(v); return; }
    if (v->cur >= v->nj) { v->st = L_OFF; l_hook(v, 0); return; }
    if (v->st == L_ARMED) {
        v->st = L_SEEK;
        loc[0] = 0xa0;
        l_cmd(v, 0x0e, loc);
        return;
    }
    if (!v->left) { struct ljob *q = &v->j[v->cur]; v->left = q->n; v->dst = q->dst; v->lba = q->lba; }
    INTTOPOS(v->lba, loc);
    v->bad = 0; v->seek = 1;
    if (!JUMPS || v->st != L_JUMP) v->cb = CDREADYCB(l_cb);
    v->st = L_READ;
    l_cmd(v, 6, loc);
}

void l_stop(void)
{
    struct lst *v = L;
    int k;
    if (v->st == L_OFF) return;
    while ((k = l_late(v)) == 1) ;
    if (k && v->st == L_SEEK) l_cmd(v, 9, 0);   /* (the answer to the list's last read: l_cb gave no pause) */
    l_halt(v);
    while (l_late(v) == 1) ;
    v->st = L_OFF;
    l_hook(v, 0);
}

#ifndef PRE8
void l_file(int idx) { if (!((const u8 *)FTAB)[8 * idx + 3]) l_stop(); }

void l_wait(int n)
{
    struct lst *v = L;
    while ((int)v->cur <= n) l_pump();
}

/* what the decoder works with besides the scratchpad */
struct itab { u8 sm[0x1c0]; u16 lsym[288], lsub[640]; u32 sp[220]; int job; };
#define ITAB ((struct itab *)LIST8_TAB)
_Static_assert(INFLATE_SM_ADDR == LIST8_TAB && sizeof(struct itab) <= 0x1000, "decoder tables");

const u8 *in_more(const u8 *p)                  /* input up to p is used: wait -> the new limit (16 bytes behind it are there) */
{
    struct lst *v = L;
    for (;;) {
        u32 c = v->cur;
        const u8 *d = v->dst;
        l_pump();
        if (v->cur > (u32)ITAB->job) return p + 0x4000;                 /* all here (still back now and then: l_pump) */
        if (v->cur != c || c != (u32)ITAB->job || !v->left) continue;   /* (d belonged to another job, or not started) */
        d -= 16;
        if (d > p) return d;
    }
}

int l_unpack(u8 *out, const u8 *in, int job)
{
    struct itab *t = ITAB;
    u32 *sp = (u32 *)0x1f800000u, i;
    Tabs tb;
    int n;
    tb.lfast = (u16 *)sp; tb.dfast = (u16 *)(sp + 128); tb.lsym = t->lsym; tb.lsub = t->lsub; tb.lfb = 8; tb.dfb = 6;
    for (i = 0; i < 220; i++) t->sp[i] = sp[i];
    for (i = 0; i < 59; i++) sp[160 + i] = inflate_ldtabs[i];
    t->job = job;
    n = inflate(out, in, in, &tb);
    for (i = 0; i < 220; i++) sp[i] = t->sp[i];
    return n;
}
#endif
