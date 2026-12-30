/* common/tagload/defer.c <-> tagload.c, mktag.py.  Linked at DEFER_AT, the strong decoder's place (no DSH1 file in --dsm5
 * builds), and copied there with the strong payload; dfr_gate() goes behind the speed meter, 0x801fe900 (defer.ld). */
#ifndef DEFER_H
#define DEFER_H
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
struct djob { u32 msf, words; u8 *dst, *ov; };          /* ov: the overlay the frame patches of a tag set go to */
struct dfr {
    u32 st, words, lba, t0;                             /* (the callback runs only while st == D_READ) */
    u8 *dst;
    void (*last)(struct dfr *);                         /* --calls: what the callback does with a file's last sector */
    void *cb;
#ifdef CALLS_ON
    struct djob *j, job[5];                             /* words 0: msf = a routine to go on with (tools/calls), 0: the end */
#else
    struct djob *j, job[3];                             /* the last one is empty */
#endif
};
#define DEFER_AT    0x801fe200u
#define DFR_TICK    DEFER_AT                            /* defer.c: the code behind the three hooks */
#define DFR_CMD     (DEFER_AT + 0x28)
#define DFR_ASK     (DEFER_AT + 0x64)
enum { D_IDLE, D_ARMED, D_MODE, D_SEEK, D_READ, D_PAUSE };
#define DFR         ((struct dfr *)0x801fea00u)

/* the game's libcd, libetc and XA driver */
#define A_CDSYNC        0x80014acc
#define A_CDFLUSH       0x80016050                      /* CD_flush: what the blocking CdSync does after its time limit */
#define A_CDREADYCB     0x80014b20
#define A_CDCONTROLF    0x80014c70
#define A_CDGETSECTOR   0x80014f10
#define A_INTTOPOS      0x80014f94
#define A_POSTOINT      0x80015098
#define A_VCOUNT        0x8001e364
#define A_XATICK        0x8007c934
#define DFR_TICKAT      0x80020c94u                     /* its call, every frame */
#define A_XACMD         0x8007c380
#define CMD_W0          0x27bdffd8u                     /* its first two instructions, and the jump behind them */
#define CMD_W1          0xafb00010u
#define CMD_HEAD        "addiu $sp, $sp, -40\n j 0x8007c388\n sw $s0, 16($sp)"
#define A_ASK           0x8007ccec
#define A_DRV           0x8007fb2cu                     /* the driver's command, its track at + 6 */
#define A_PEND          0x8007fc92u
#ifdef CALLS_ON
#define DFR_LIST
#define DFR_STOCK_SEC   __attribute__((section(".stock")))      /* the 40 bytes in front of 0x801fe900 (defer.ld) */
#define DFR_AFTER       0x801ff300u                     /* tools/calls/calls.h CALLS_GATE */
#define DFR_LAST        0x80007664u                     /* tools/calls/calls.h CALLS_LAST: dfr.last on 2 MB (8 MB: ap8.c last8) */
#define DFR_STOCK       0x801fe8d8u                     /* defer.ld .stock */
#endif
#define DFR_FRAMES                                      /* arcade frames of a tag set, tagload.c solo_anim */
#define DFR_GATE_SEC    __attribute__((section(".behind")))
#endif
