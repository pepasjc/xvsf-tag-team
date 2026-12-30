/* Load time (mktag.py --defer; docs/LOADTIME.md section 18): the partners' sprite files are read while the fight intro
 * runs.  MSHvSF and MvC (the same XA driver at other addresses, each game's tools/tagload/defer.h); XvSF has its own
 * tools/tagload/defer.c, with the samples.
 *
 * Only the point characters are on the screen before the fight phase and the drive is idle until the first note of the
 * stage music, so the loader (tagload.c) reads of a partner only what it needs to register him.  It notes the rest in
 * DFR->job and writes the hooks after its last read:
 *   step   (instead of the driver's per-frame tick) runs the reads: whole sectors with their headers (mode 0xa0), taken in
 *          the data-ready callback, never a word more than the file has;
 *   gate   the driver's command 2 (seek to the music, the intro's first frame) is left to its tick, which sends it when
 *          everything is in; any other command and the question "is XA playing?" (the first step of every file read of the
 *          game) wait for what is left.  The music's start (command 6, "from where the drive stands") does not wait for the
 *          seek: the tick sends command 1, seek and play, instead.  Waiting held the picture for up to 56 frames at the
 *          start of the round.
 * An answer that never comes (a command's end, a sector) must not hold the fight: libcd's CdSync counts its time limit from
 * every call anew, so asking once per frame never ends by itself.  After LOST vblanks its CD_flush clears the
 * controller's flags, as in the blocking CdSync, and the reader goes on; a read starts again with the drive's mode.
 * Then the three hooks are gone and nothing of this is used until the next load. */
#define DEFER_TYPES
#include "defer.h"
#define GAME_(ret, name, args, addr) extern ret name args; __asm__(".globl " #name "\n.set " #name ", " #addr)
#define GAME(...) GAME_(__VA_ARGS__)
GAME(int, CDSYNC, (int, u8 *), A_CDSYNC);
GAME(void, CDFLUSH, (void), A_CDFLUSH);
GAME(void *, CDREADYCB, (void *), A_CDREADYCB);
GAME(int, CDCONTROLF, (int, u8 *, u8 *), A_CDCONTROLF);
GAME(int, CDGETSECTOR, (void *, int), A_CDGETSECTOR);
GAME(u8 *, INTTOPOS, (int, u8 *), A_INTTOPOS);
GAME(int, POSTOINT, (u8 *), A_POSTOINT);
#define NOSECT      90                                  /* vblanks without a sector: the read starts again */
#define LOST        120                                 /* vblanks for the answer to a command */
#define EXT(name, addr) EXT_(name, addr)
#define EXT_(name, addr) extern volatile int name; __asm__(".globl " #name "\n.set " #name ", " #addr)
EXT(VCOUNT, A_VCOUNT);                                  /* libetc's vblank counter (a symbol: one word less per access) */
GAME(void, XATICK, (void), A_XATICK);
#ifdef FLUSHCACHE
GAME(void, flushcache, (void), FLUSHCACHE);      /* glue.S (resident) */
#else
void flushcache(void);
#endif
#ifdef DFR_SND
GAME(int, SPUW, (u32, void *, u32), A_SPUW);
GAME(void, REG, (int, void *, int), A_REG);
#endif
#define DRV_CMD     (*(volatile u16 *)A_DRV)
#define DRV_TRACK   (*(volatile u16 *)(A_DRV + 6))
#define DRV_PEND    (*(volatile u16 *)A_PEND)           /* the tick sends DRV_CMD again */
#define STR_(x) #x
#define STR(x) STR_(x)

static inline struct dfr *state(void)           /* (kept in a register: the compiler does not see the constant) */
{
    struct dfr *d = DFR;
    __asm__("" : "+r"(d));
    return d;
}

/* the hooks: fixed places DFR_TICK, DFR_CMD, DFR_ASK (defer.h) */
__asm__(".section .first,\"ax\"\n.globl dfr_tick, dfr_cmd, dfr_ask\n.set noreorder\n"
    "dfr_tick: sw $ra, -8($sp)\n jal dfr_step\n addiu $sp, $sp, -24\n lw $ra, 16($sp)\n bnez $v0, 1f\n addiu $sp, $sp, 24\n"
    " jr $ra\n nop\n1: j XATICK\n nop\n"
    "dfr_cmd: addiu $sp, $sp, -32\n sw $ra, 16($sp)\n sw $a0, 20($sp)\n jal dfr_gate\n sw $a1, 24($sp)\n lw $a0, 20($sp)\n"
    " lw $a1, 24($sp)\n lw $ra, 16($sp)\n bnez $v0, 2f\n addiu $sp, $sp, 32\n " CMD_HEAD "\n"
    "2: jr $ra\n nop\n"
    "dfr_ask: addiu $sp, $sp, -24\n sw $ra, 16($sp)\n jal dfr_gate\n li $a0, -1\n lw $ra, 16($sp)\n"
    " j " STR(A_ASK) " + 8\n li $a0, 1\n"       /* (the stack frame is the replaced instruction's) */
    ".set reorder\n.previous");

#ifndef DFR_AFTER
#define DFR_AFTER A_XATICK                      /* what stays in the place of the driver's tick (tools/calls) */
#endif
/* the hooked words of the driver as they were (tagload.c dfr_hooks writes the jumps) */
#ifndef DFR_STOCK_SEC
#define DFR_STOCK_SEC
#endif
DFR_STOCK_SEC const struct { u32 *at, word; } dfr_stock[5] = {
    { (u32 *)DFR_TICKAT, 0x0c000000u | (DFR_AFTER >> 2 & 0x3ffffffu) }, { (u32 *)A_XACMD, CMD_W0 }, { (u32 *)(A_XACMD + 4), CMD_W1 },
    { (u32 *)A_ASK, 0x27bdffe8u }, { (u32 *)(A_ASK + 4), 0x24040001u },
};

static void ready(int intr, u8 *res)           /* libcd's data-ready callback */
{
    struct dfr *d = state();
    u32 h[3], n;
    int at;
    (void)res;
    if (d->st != D_READ) return;
    if (intr != 1) goto again;
    CDGETSECTOR(h, 3);
    at = POSTOINT((u8 *)h) - (int)d->lba;
#ifdef DFR_LIST
    if (!at && h[1] & 0x40000) { d->lba++; return; }    /* between the music's sectors: one of those */
#endif
    if (at) {                                   /* before the first sector: wait for it; one was missed: again from there */
        if (at < 0) return;
again:
        d->t0 -= NOSECT;
        return;
    }
    n = d->words < 512 ? d->words : 512;
    CDGETSECTOR(d->dst, n);
    d->t0 = VCOUNT;
    d->dst += 2048;
    d->lba++;
    if (d->words -= n) return;
#ifdef DFR_LAST
    d->last(d);                                 /* the same, or on to the next file when it is close (tools/calls) */
#else
    d->st = D_PAUSE;
    CDCONTROLF(9, 0, 0);
    CDREADYCB(d->cb);
#endif
}

#ifdef DFR_FRAMES
/* the arcade frames of a tag set (tagload.c solo_anim: table pointer, frame bits of the animation records) */
static void frames(u8 *a0, u8 *sprites, const u32 *end)
{
    const u32 *tail = end - 3, *rp = tail - 2 * tail[2];
    u32 *blob = (u32 *)(a0 + tail[0]);
    blob[2] = (u32)(sprites + tail[1]) - (u32)blob;
    for (; rp < tail; rp += 2) {
        u8 *r = a0 + rp[0];
        r[0] = (u8)rp[1];
        r[3] = (r[3] & 0x8f) | ((rp[1] >> 4) & 0x70);
    }
}
#endif

#ifdef DFR_SND
/* A partner's samples go to sound RAM while their file still comes in: up to 6 KB per frame (the drive gives 5), more held a
 * frame of the intro.  The DMA has to be over before the game goes on: the sprite store of an assist battle (tools/spustore)
 * fetches with the same channel.  have: bytes of the file that are in.  1: all of them are in sound RAM */
static int samples(struct dfr *d, const struct djob *j, u32 have)
{
    u32 at = (j->ov >> 19) + d->up, n = 4 * j->words;
    if (at >= n) return 1;
    if (have >= n) have = n + 63;               /* the last piece is rounded up */
    if (have < at) return 0;
    n = (have - at) & ~63u;
    if (n > 0x1800) n = 0x1800;
    if (n) {
        SPUW((j->ov & 0x7ffff) + d->up, j->dst + at, n);
        while (*(volatile int *)0x1f8010c8 << 7 < 0) ;         /* (bit 24) */
        d->up += n;
    }
    return 0;
}
#endif

int dfr_step(void)                              /* 1: nothing left */
{
    struct dfr *d = state();
    struct djob *j = d->j;
    u8 loc[4];
    int cmd, late = VCOUNT - (int)d->t0;
    if (d->st == D_IDLE) return 1;
    if (d->st == D_READ) {
#ifdef DFR_SND
        if ((int)j->ov >= 0x100) samples(d, j, d->dst - j->dst);
#endif
        if (late < NOSECT) return 0;
        CDREADYCB(d->cb);
        d->st = D_MODE;                         /* again, from the first sector that is missing */
        cmd = 9;
        goto send;
    }
    if (!CDSYNC(1, 0)) {
        if (!d->t0) d->t0 = VCOUNT;
        else if (late >= LOST) CDFLUSH();
        return 0;
    }
    if (d->st <= D_MODE) {
        loc[0] = 0xa0;
        d->st = D_SEEK;
        cmd = 0x0e;
        goto send;
    }
    if (d->st == D_PAUSE) {
#ifdef DFR_FRAMES
        if (j->ov) frames(j->ov, j->dst, (u32 *)j->dst + j->words);
#endif
#ifdef DFR_SND
#ifdef DFR_LATE
        if ((int)j->ov < 0) late_frames((u8 *)j->ov, (u32 *)j->dst + j->words);
        else
#endif
        if (j->ov >= 0x100) {
            if (!samples(d, j, ~0u)) return 0;
            d->up = 0;
        } else if (j->ov) REG((int)j->ov, j->dst, 0);
#endif
        d->j = ++j;
    }
    if (!d->words) {
        if (!j->words) {
#ifdef DFR_LIST
            if (j->msf) {                       /* its routine: 0 = once more in the next frame, else d->j is set */
                d->st = D_SEEK;
                if (!((int (*)(struct dfr *))j->msf)(d)) return 0;
                j = d->j;
                if (j->words) goto next;
            }
#endif
            const u32 *w;
            for (w = &dfr_stock[0].word; w < &dfr_stock[5].word; w += 2) *(u32 *)w[-1] = *w;
            flushcache();
            d->st = D_IDLE;
            return 1;
        }
#ifdef DFR_LIST
    next:
#endif
        d->lba = POSTOINT((u8 *)&j->msf); d->words = j->words; d->dst = j->dst;
    }
    INTTOPOS(d->lba, loc);
    d->st = D_READ;
    d->cb = CDREADYCB(ready);
    cmd = 6;
send:
    d->t0 = VCOUNT;
    CDCONTROLF(cmd, loc, 0);
    return 0;
}

/* cmd: the driver's command, -1 = its question.  1: the command is left to the tick */
DFR_GATE_SEC __attribute__((optimize("no-shrink-wrap"))) int dfr_gate(int cmd, int track)
{
    if (DFR->st == D_IDLE) return 0;
#ifdef DFR_LIST
    if (cmd == 2 || cmd == 1) {                 /* (1: the theme after a hand-over) */
        ((u16 *)A_DRV)[0] = cmd;                /* (not volatile: 8 bytes less, the routine has 256) */
        ((u16 *)A_DRV)[3] = track;
#else
    if (cmd == 2) {
        DRV_CMD = 2;
        DRV_TRACK = track;
#endif
        DRV_PEND = 1;
        return 1;
    }
    if (cmd < 0 && DFR->st == D_ARMED) return 0;        /* still loading */
    while (!dfr_step()) ;
    if (cmd == 6 && DRV_PEND) {                 /* the seek to the music is still to be sent */
        DRV_CMD = 1;
        return 1;
    }
    return 0;
}
