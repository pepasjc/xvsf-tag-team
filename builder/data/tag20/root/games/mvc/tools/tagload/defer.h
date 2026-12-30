/* common/tagload/defer.c <-> tagload.c, dpost.c, mktag.py.
 *
 * The image is a disc item among the reads after the characters (mktag.py MG_TAIL).  tagload.c reads that whole group with
 * one command into the RAM of the first deferred sprite file, fills in the image's struct darg there and leaves the image's
 * entry (dpost.c) as the post routine.  It copies the part before the entry to DEFER_AT: the part of the tile decode arena's tail that
 * no pair of SPVC portrait files uses (the first one starts at PA_LO, the second one ends at PA_HI, mktag.py checks), free
 * as soon as the loader blob is done. */
#ifndef DEFER_H
#define DEFER_H
#ifndef __ASSEMBLER__
#ifdef DEFER_TYPES
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
#endif
struct djob { u32 msf, words; u8 *dst; u32 ov; };       /* ov 0: sprites; < 0x100: a SPVC portrait file, the set it goes to;
                                                           else a sound level file: SPU address | samples' offset << 19;
                                                           a RAM address: his code file, the words behind the sprites
                                                           change its animation records (late_frames) */
struct dfr {
    u32 st, words, lba, t0;                             /* (the callback runs only while st == D_READ) */
    u8 *dst;
    int unused;
    void *cb;
    u32 up;                                             /* bytes of the samples that are in sound RAM */
    struct djob *j, job[7];                             /* the last one is empty */
};
/* the arcade frames of a one-fighter set (soloarc.py split): 0, words {place in the code file, frame << 18} up to end */
static inline void late_frames(u8 *a0, const u32 *end)
{
    u32 w;
    while ((w = *--end)) {
        u8 *r = a0 + (w & 0x3ffff);
        r[0] = (u8)(w >> 18);
        r[3] ^= w >> 22 & 0x70;                         /* (bits 8-10: what changes, 4 bytes of code less) */
    }
}
struct darg {                                           /* filled in by tagload.c */
    u32 entry;                                          /* the entry's linked address */
    struct dfr d;
};
#endif
#define DEFER_AT    0x80097f38                          /* PA_LO + the largest SPVC file, 8-aligned */
#define DEFER_END   0x800985b0                          /* PA_HI - the largest one */
#define DFR         (&((struct darg *)DEFER_AT)->d)
enum { D_IDLE, D_ARMED, D_MODE, D_SEEK, D_READ, D_PAUSE };

/* the game's libcd, libetc and XA driver */
#define A_CDSYNC        0x800147dc
#define A_CDFLUSH       0x80015d60                      /* CD_flush: what the blocking CdSync does after its time limit */
#define A_CDREADYCB     0x80014830
#define A_CDCONTROLF    0x80014980
#define A_CDGETSECTOR   0x80014c20
#define A_INTTOPOS      0x80014ca4
#define A_POSTOINT      0x80014da8
#define A_VCOUNT        0x8001e214
#define A_XATICK        0x80087bac
#define DFR_TICKAT      0x80022f8cu                     /* its call, every frame */
#define A_XACMD         0x80087608
#define CMD_W0          0x3c028008u                     /* its first two instructions, and the jump behind them */
#define CMD_W1          (0x84420000u | (0x8007b71au & 0xffffu))
#define CMD_HEAD        "lui $v0, 0x8008\n j 0x80087610\n lh $v0, %lo(0x8007b71a)($v0)"
#define A_ASK           0x80087fec
#define A_DRV           0x80089b94u                     /* the driver's command, its track at + 6 */
#define A_PEND          0x8008a0e2u
#define DFR_GATE_SEC
#define DFR_LATE                                        /* arcade frames with TAG OFF (tagload.c solo_late) */
#define DFR_SND                                         /* jobs for sound RAM and portraits */
#define A_SPUW          0x80087534                      /* (SPU address, source, bytes): waits for the transfer */
#define A_REG           0x80091e74                      /* registers a DSP file: (set, file, 0) */
#endif
