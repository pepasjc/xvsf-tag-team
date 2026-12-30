/* MvC 8 MB select-screen engine (mkap8.py --sel8; docs/LOADTIME.md 14).  8 MB only: the boot stub copies this image
 * to SEL8_BASE and calls sel8_boot() after its own 8 MB test; a 2 MB console never runs any of it.
 *
 * The select screen's music is CD-XA (BGM.XA track 2: XA player 0x80087608(1, 2)), so stock MvC keeps the drive busy
 * for the whole select and nothing can be read before the confirm.  sel8 plays that track from the SPU instead:
 *   * the stream file (xamus.py, built from the user's disc): the XA samples, pre-equalised for the voices'
 *     interpolation, as SPU-ADPCM, per sector [64 left blocks][64 right blocks] = 1792 samples per channel at 37.8 kHz;
 *   * voices 22 (left) and 23 (right) loop over a ring in SPU RAM (0x68000-0x74000: free in the select, the battle's
 *     kind-6 sets go there later), pitch 0xdb7 (37.8 kHz), refilled every frame from upper RAM;
 *   * upper RAM: the track's first 32 sectors (SEL8_HEAD, read once per boot while the drive is idle outside the
 *     select) and a streaming ring (a gap of the R8 arena, else room made there by evicting earlier opponents' records,
 *     else 8 sectors at SEL8_RAMA) refilled from the disc in a few large reads: the drive is free for the rest of the
 *     select;
 *   * the game's XA command 0x80087608 is hooked: (1, 2) in the select starts the stream (key-on at the stock onset,
 *     the stock XA volume through the CD volume), anything else stops it and goes on to the stock player; RD (the
 *     confirm's stage read) stops it too, at the same frame the stock XA stops;
 *   * the announcer's rotating voice pairs (0x80086ca4) stop at voices 20/21 while the stream plays.
 * The free drive reads the characters picked (and hovered) on the select: block + deflated R8 (rc.c / ap8r.c), the R8
 * decoded in the frame's idle time (a coroutine under a root-counter deadline) into the arena, so the battle's module
 * finds them resident.  Reads use a sector reader of our own (libcd's CdRead loses vblanks in its IRQ path).
 * The confirm's stage read keeps the stock seek length (the stages are copied next to the 8 MB data) and the stock XA
 * pause's hold (sel8d.stall vblanks), so the VS screen keeps its frames.
 * Work runs inside VSync(0) (the game's idle wait): VSync's entry is hooked. */
#include "sel8.h"

struct sel8dir sel8d __attribute__((section(".dir"))) = { SEL8D_MAGIC };

static void pick_abort(void);
static void pick_job_done(int job, int ok);
static void job_done(int ok);
static int can_read(u32 n);

/* ---- hardware ---- */
#define VREG(v, o) (*(volatile u16 *)(0x1f801c00u + 16u * (v) + (o)))
#define KON_HI   (*(volatile u16 *)0x1f801d8au)
#define KOFF_HI  (*(volatile u16 *)0x1f801d8eu)
#define PMON_HI  (*(volatile u16 *)0x1f801d92u)
#define NON_HI   (*(volatile u16 *)0x1f801d96u)
#define EON_HI   (*(volatile u16 *)0x1f801d9au)
#define CDVOL_L  (*(volatile u16 *)0x1f801db0u)
#define ENVX(v)  (*(volatile u16 *)(0x1f801c0cu + 16u * (v)))
#define RC1      (*(volatile u32 *)0x1f801110u & 0xffff)   /* root counter 1: hblanks since the main loop's frame start */
#define VL 22
#define VR 23
#define VBITS 0xc0u                              /* voices 22, 23 in the high halfwords */
#define PITCH 0xdb7u                             /* 44100 * 0xdb7 / 0x1000 = 37801.8 Hz */

/* ---- game ---- */
#define SCENE    (*(volatile u8 *)0x8007bdccu)
#define VCOUNT   (*(volatile u32 *)0x8001e214u)
#define ASYNC    (*(volatile s16 *)0x8007b718u)
#define ABUSY    (*(volatile s16 *)0x8007b71au)
#define LO(w, a) ((w) | ((a) & 0xffffu))         /* a stock load with the lower half of its address */
#define XAS(o)   (*(volatile s16 *)(0x80089b80u + (o)))
#define CDPOS    ((void *)0x8001e4a4u)            /* libcd CdLastPos: CdRead starts there */
#define CDRFLAG  (*(volatile u32 *)0x8001e7c8u)   /* libcd CdRead state (0x8001e7a4): +0x24 flag, +0x28 / +0x2c the sync /
                                                    ready callbacks it saved */
#define CDSTAT   (*(volatile u8 *)0x8001e498u)    /* libcd CdStatus(): last drive status (0x20 read, 0x40 seek, 0x80 play) */
#define CDSCB    (*(volatile u32 *)0x8001e7ccu)
#define CDRCB    (*(volatile u32 *)0x8001e7d0u)
#define ANNC     ((volatile u32 *)0x80086ca4u)    /* sltiu v0, v0, 0xd: announcer voice-pair rotation limit */
#define VWAIT    ((volatile u32 *)0x800870c4u)    /* slti v0, v0, 0x17: "voices 0-22 silent" wait (before the stage read) */
#define VSYNC_AT ((volatile u32 *)0x80010858u)
#define XACMD_AT ((volatile u32 *)0x80087608u)
#define RD_AT    ((volatile u32 *)0x80024800u)

#define CdSync     ((int (*)(int, u8 *))0x800147dcu)
#define CdFlush_   ((void (*)(void))0x80015d60u)  /* libcd CD_flush: forget the command that runs */
#define CdMode_    ((u8 (*)(void))0x800146a8u)
#define CdSyncCB   ((u32 (*)(u32))0x8001481cu)
#define CdReadyCB  ((u32 (*)(u32))0x80014830u)
#define CdControlF ((int (*)(int, const void *))0x80014980u)
#define CdIntToPos ((void *(*)(int, void *))0x80014ca4u)
#define CdRead     ((int (*)(int, void *, int))0x80016c88u)
#define CdReadSync ((int (*)(int, u8 *))0x80016e24u)
#define SPUW       ((int (*)(u32, const void *, u32))0x80087534u)

#define NSC   24u                                /* SPU ring chunks per channel (1 KB = 64 blocks = 1792 samples) */
#define SPUL  0x68000u
#define SPUR  0x6e000u
#define SPS   1792u
#define R8H   0x807df000u                        /* ap8r.c arena header */
#define RCST  0x807df400u                        /* rc.c state */
#define R0LO  0x80220000u
#define R0HI  0x80600000u
#define RINGMAX 192u                             /* streaming ring: at most 192 sectors (384 KB, 9.1 s) */
#define RINGMIN 48u                              /* a gap this large is used before anything is evicted for the ring */

extern void vs_stub(void), xa_stub(void), rd_stub(void);
extern u32 vs_tr[2], xa_tr[2], rd_tr[2];

__asm__(
    ".set noreorder\n"
    ".text\n"
    ".globl vs_stub\n"                           /* VSync(mode): mode 0 -> sel8_vsync() first */
    "vs_stub:\n"
    "  bnez $a0, vs_tr\n"
    "  nop\n"
    "  addiu $sp, $sp, -24\n"
    "  sw $ra, 16($sp)\n"
    "  jal sel8_vsync\n"
    "  sw $a0, 20($sp)\n"
    "  lw $ra, 16($sp)\n"
    "  lw $a0, 20($sp)\n"
    "  addiu $sp, $sp, 24\n"
    ".globl vs_tr\n"
    "vs_tr:\n"
    "  .word 0, 0\n"
    "  j 0x80010860\n"
    "  nop\n"
    ".globl xa_stub\n"                           /* XA command (cmd, track): sel8_xacmd() != 0 -> handled here */
    "xa_stub:\n"
    "  addiu $sp, $sp, -32\n"
    "  sw $ra, 16($sp)\n"
    "  sw $a0, 20($sp)\n"
    "  jal sel8_xacmd\n"
    "  sw $a1, 24($sp)\n"
    "  lw $ra, 16($sp)\n"
    "  lw $a0, 20($sp)\n"
    "  lw $a1, 24($sp)\n"
    "  bnez $v0, 1f\n"
    "  addiu $sp, $sp, 32\n"
    ".globl xa_tr\n"
    "xa_tr:\n"
    "  .word 0, 0\n"
    "  j 0x80087610\n"
    "  nop\n"
    "1:\n"
    "  jr $ra\n"
    "  move $v0, $zero\n"
    ".globl rd_stub\n"                           /* RD(idx, dst): sel8_rd() first (stops the stream, frees the drive) */
    "rd_stub:\n"
    "  addiu $sp, $sp, -32\n"
    "  sw $ra, 16($sp)\n"
    "  sw $a0, 20($sp)\n"
    "  jal sel8_rd\n"
    "  sw $a1, 24($sp)\n"
    "  lw $ra, 16($sp)\n"
    "  lw $a0, 20($sp)\n"
    "  lw $a1, 24($sp)\n"
    "  addiu $sp, $sp, 32\n"
    ".globl rd_tr\n"
    "rd_tr:\n"
    "  .word 0, 0\n"
    "  j 0x80024808\n"
    "  nop\n"
    ".globl rq_stub\n"                           /* 0x80087fec "is the XA stream reading" (a real CdlGetStat):
                                                    while the deferred read runs the drive is ours, and stock would
                                                    answer 0 (the battle music is parked, not playing) */
    "rq_stub:\n"
    "  lui $t0, 0x8080\n"
    "  lw $t0, -0x7bf8($t0)\n"                    /* DJS->state (SEL8_DJ + 8 = 0x807f8408) */
    "  li $t1, 2\n"
    "  beq $t0, $t1, 1f\n"
    "  nop\n"
    ".globl rq_tr\n"
    "rq_tr:\n"
    "  .word 0, 0\n"
    "  j 0x80087ff4\n"
    "  nop\n"
    "1:\n"
    "  jr $ra\n"
    "  move $v0, $zero\n"
    ".globl tk_stub\n"                           /* 0x80087bac the XA player's per-frame tick (main loop): it reads
                                                    libcd's last command (CdLastCom) and, after our CdlReadN, takes
                                                    the parked battle music for playing (its position check then
                                                    stops it).  While the deferred read / the drive's way back run
                                                    (DJS->state 2, 3) it returns: stock does nothing then (last
                                                    command CdlSeekP) */
    "tk_stub:\n"
    "  lui $t0, 0x8080\n"
    "  lw $t0, -0x7bf8($t0)\n"
    "  nop\n"
    "  addiu $t0, $t0, -2\n"
    "  sltiu $t0, $t0, 2\n"
    "  bnez $t0, 1f\n"
    "  nop\n"
    ".globl tk_tr\n"
    "tk_tr:\n"
    "  .word 0, 0\n"
    "  j 0x80087bb4\n"
    "  nop\n"
    "1:\n"
    "  jr $ra\n"
    "  nop\n"
    ".globl ph8_stub\n"                          /* battle phase 8 (fighting) handler: sel8_dgate(1) first */
    "ph8_stub:\n"
    "  addiu $sp, $sp, -24\n"
    "  sw $ra, 16($sp)\n"
    "  sw $a0, 20($sp)\n"
    "  jal sel8_dgate\n"
    "  li $a0, 1\n"
    "  lw $ra, 16($sp)\n"
    "  lw $a0, 20($sp)\n"
    "  j 0x8004b53c\n"
    "  addiu $sp, $sp, 24\n"
    ".set reorder\n"
);
extern void ph8_stub(void), rq_stub(void), tk_stub(void);
extern u32 rq_tr[2], tk_tr[2];
#define TK_AT    ((volatile u32 *)0x80087bacu)  /* XA tick: lui v0, 0x8008; lh v0, -0x48e6(v0) */
#define RQ_AT    ((volatile u32 *)0x80087fecu)  /* XA "reading?" poll: addiu sp, sp, -0x18; addiu a0, zero, 1 */
void sel8_dgate(int why);
void sel8_vsync1(void);
#define PH8_AT   ((volatile u32 *)0x80071904u)  /* battle phase table 0x800718f4 [phase / 2] (dispatcher 0x8004af44) */
#define PH8_FN   0x8004b53cu
#define PHASE    (*(volatile u8 *)0x8007b828u)  /* 4 intro, 6 READY, 8 fighting */
#define CDMODE   (*(volatile u8 *)0x8001e4a8u)  /* libcd CdMode() */
#define XALOC    (*(volatile u32 *)0x8008a0dcu) /* the XA player's position (its CdlSetloc / CdlSeekP parameter) */
_Static_assert(__builtin_offsetof(struct sel8dj, j) == 27 * 4 && sizeof(struct dj1) == 16 * 4, "ap8r.c / rc.c DJ words");
_Static_assert(SEL8_DJ + sizeof(struct sel8dj) <= SEL8_SETS, "sel8dj size");

static void flush(void)
{
    __asm__ volatile(".set noreorder\n li $t2, 0xa0\n jalr $t2\n li $t1, 0x44\n .set reorder\n"
                     ::: "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "v0", "v1", "a0", "a1", "a2", "a3",
                         "ra", "memory");
}

static u32 jw(void *f) { return 0x08000000u | (((u32)f >> 2) & 0x03ffffffu); }
static u32 bcd2(u32 b) { return (b >> 4) * 10 + (b & 15); }
static u32 wsum(const u32 *p, u32 n) { u32 s = 0; n >>= 2; while (n--) s += *p++; return s; }
static u32 r2k(u32 x) { return (x + 2047) & ~2047u; }

/* ---- hooks ---- */
static void rd_hook(void)                        /* RD -> rd_stub (re-done after every battle: rc.c patches RD too) */
{
    u32 w0 = RD_AT[0], w1 = RD_AT[1];
    if (w0 == jw(rd_stub)) return;
    if (w0 >> 26 == 2) {                         /* j X; nop (rc.c's patch): the trampoline jumps there */
        if (w1) return;
    } else if ((w0 >> 26 >= 1 && w0 >> 26 <= 7) || (w1 >> 26 >= 1 && w1 >> 26 <= 7)) {
        return;                                  /* a branch in the first two words: cannot relocate them */
    }
    rd_tr[0] = w0; rd_tr[1] = w1;
    RD_AT[0] = jw(rd_stub); RD_AT[1] = 0;
    flush();
}

void sel8_finish(int drop);
void sel8_menu(void);

#ifdef RAM8OPT
extern u32 s8_hole[], s8_hole_z[];               /* two of the bss arrays (mkap8.py SEL8_HOLE), then m8rows */
#endif

void sel8_boot(void)
{
#ifdef RAM8OPT
    u32 *hz;
    for (hz = s8_hole; hz < s8_hole_z; hz++) *hz = 0;
#endif
    u32 *s = (u32 *)SEL8_ST, k;
    for (k = 0; k < sizeof(struct sel8st) / 4; k++) s[k] = 0;
    if (sel8d.magic != SEL8D_MAGIC || !sel8d.on) return;
    if (VSYNC_AT[0] != 0x3c028002u || VSYNC_AT[1] != LO(0x8c420000u, 0x8001d0dcu)) return;
    if (XACMD_AT[0] != 0x3c028008u || XACMD_AT[1] != LO(0x84420000u, 0x8007b71au)) return;
    vs_tr[0] = VSYNC_AT[0]; vs_tr[1] = VSYNC_AT[1];
    xa_tr[0] = XACMD_AT[0]; xa_tr[1] = XACMD_AT[1];
    VSYNC_AT[0] = jw(vs_stub); VSYNC_AT[1] = 0;
    XACMD_AT[0] = jw(xa_stub); XACMD_AT[1] = 0;
    if (ANNC[0] == 0x2c42000du && VWAIT[0] == 0x28420017u) {   /* voices 22 / 23 are the stream's: the announcer's
                                                    rotating pairs stop at 20/21, the confirm's voice wait checks 0-21 */
        ANNC[0] = 0x2c42000bu; VWAIT[0] = 0x28420016u;
    }
    for (k = 0; k < 10; k++)                     /* the stage files: their copies next to the 8 MB data */
        if (sel8d.stg[k][1] && ((volatile u32 *)0x800255e4u)[2 * k] == sel8d.stg[k][0])
            ((volatile u32 *)0x800255e4u)[2 * k] = sel8d.stg[k][1];
    if ((sel8d.d_flags & 1) && PH8_AT[0] == PH8_FN && RQ_AT[0] == 0x27bdffe8u && RQ_AT[1] == 0x24040001u &&
        TK_AT[0] == 0x3c028008u && TK_AT[1] == LO(0x84420000u, 0x8007b71au)) {
        PH8_AT[0] = (u32)ph8_stub;               /* --defer8: the gate before the fight phase */
        rq_tr[0] = RQ_AT[0]; rq_tr[1] = RQ_AT[1];
        RQ_AT[0] = jw(rq_stub); RQ_AT[1] = 0;
        tk_tr[0] = TK_AT[0]; tk_tr[1] = TK_AT[1];
        TK_AT[0] = jw(tk_stub); TK_AT[1] = 0;
        DJS->magic = DJ_MAGIC;
    }
    ST->magic = SEL8S_MAGIC;
    ST->installed = 1;
    ST->finish = (u32)sel8_finish;
    ST->scene = 0xff;
    ST->minlead = 0xffff;
#ifdef RAM8OPT
    *(volatile u32 *)0x807dff50u = (u32)sel8_menu;
#endif
}

/* ---- CD jobs (one at a time; CdRead async, polled every frame) ---- */
enum { JOB_NONE, JOB_HEAD, JOB_MUSIC, JOB_PARK, JOB_COM, JOB_DJ = 16, JOB_DJPARK };

/* COMMON.SN8 at the menus (docs/LOADTIME.md 15): s8 (the battle module's voice streaming, s8.h) reads it at the first
   battle of a boot unless its state says it is in S8_COM already (msf, size, word sum).  sel8 reads it after the music
   head, while the drive idles outside a battle, and leaves s8's state as s8 would: s8_fresh() (zeroed, voices ~0,
   magic) + commsf / comn / comsum.  Words of struct s8st (s8.h, mkap8.py checks the offsets): magic 0, vspu 13-36,
   commsf 71, comn 72, comsum 73; size 0x17ec. */
#define S8STW  ((volatile u32 *)0x807e0000u)
#define S8MAG  0x53385643u
#define S8SIZE 0x17ecu
#define S8COM  0x80600000u
static u32 s8wsum(const u32 *p, u32 n) { u32 s = 0x5a17u; n = (n + 3) >> 2; while (n--) s += *p++; return s; }
static int com_in(void)                          /* s8's state says COMMON.SN8 is resident (s8 checks its sum itself) */
{
    return !sel8d.com_size || (S8STW[0] == S8MAG && S8STW[71] == sel8d.com_msf && S8STW[72] == sel8d.com_size);
}
static void com_done(void)
{
    u32 k;
    if (S8STW[0] != S8MAG) {                     /* s8_fresh() */
        for (k = 0; k < S8SIZE / 4; k++) S8STW[k] = 0;
        for (k = 0; k < 24; k++) S8STW[13 + k] = ~0u;
        S8STW[0] = S8MAG;
    }
    S8STW[71] = sel8d.com_msf; S8STW[72] = sel8d.com_size; S8STW[73] = s8wsum((const u32 *)S8COM, sel8d.com_size);
}

static int game_cd_busy(void)
{
    u32 b = (ASYNC > 0 ? 1 : 0) | (ABUSY ? 2 : 0) | (XAS(0x18) ? 4 : 0) | (!ST->cdst && (CDSTAT & 0xe0) ? 8 : 0);
    return b != 0;
}

/* the reader: CdlSetmode (double speed, whole sectors) + CdlSetloc + CdlReadN from the main thread; each sector is
   taken in the data-ready callback (CdGetSector: header, then the 2048 data bytes, the header's position checked);
   CdlPause when the last one is in.  (libcd's CdRead blocks in its interrupt path: the game then loses vblanks.) */
#define CdControl   ((int (*)(int, const void *, u8 *))0x80014844u)
#define CdGetSector ((int (*)(void *, int))0x80014c20u)
static volatile u32 rd_dst, rd_left, rd_lba, rd_bad, rd_vc;
static u32 rd_old, rd_hdr[3];

#define CDR0   (*(volatile u8 *)0x1f801800u)
#define CDR2   (*(volatile u8 *)0x1f801802u)
#define CDR3   (*(volatile u8 *)0x1f801803u)
#define D2CHCR (*(volatile u32 *)0x1f8010a8u)
static u32 rd_pio;                               /* this sector by PIO (decided at its header) */
/* nw words of the sector buffer to dst: CdGetSector (DMA 3) when no GPU DMA runs, else by the CPU from the data
   register (as CdGetSector: index 0, BFRD, wait for data; the bytes from 1f801802): no CD DMA while GPU DMA is live */
static void sect_get(void *dst, int nw)
{
    if (!rd_pio) { CdGetSector(dst, nw); return; }
    {
        u8 *d = (u8 *)dst;
        u32 k, n = (u32)nw * 4;
        CDR0 = 0; CDR3 = 0x80;
        for (k = 0; k < 100000 && !(CDR0 & 0x40); k++) ;
        for (k = 0; k < n; k++) d[k] = CDR2;
    }
}

static void rd_cb(u32 intr, u8 *res)
{
    u32 l;
    (void)res;
    if (intr != 1 || !rd_left) return;          /* CdlDataReady */
    rd_pio = (sel8d.d_flags & 4) || (D2CHCR & 0x01000000u);
    sect_get(rd_hdr, 3);
    l = bcd2(rd_hdr[0] & 0xff) * 4500 + bcd2(rd_hdr[0] >> 8 & 0xff) * 75 + bcd2(rd_hdr[0] >> 16 & 0xff) - 150;
    if (l != rd_lba) { rd_bad++; return; }      /* not the next one (before the seek ends, or a skip) */
    sect_get((void *)rd_dst, 512);
    if (rd_pio) DJS->pio++; else DJS->dma++;
    rd_dst += 2048; rd_lba++; rd_left--; rd_vc = VCOUNT;
}

static int rd_go(void)                           /* (re)start ReadN at rd_lba */
{
    static u8 loc[4], mode = 0xa0;
    u8 res[8];
    CdIntToPos((int)rd_lba, loc);
    if (!CdControl(0x0e, &mode, res) || !CdControl(2, loc, res)) return 0;
    rd_bad = 0; rd_vc = VCOUNT;
    rd_old = CdReadyCB((u32)rd_cb);
    if (!CdControl(6, 0, res)) { CdReadyCB(rd_old); return 0; }
    return 1;
}

static void rd_stop(void)                        /* pause, the game's callback back */
{
    CdReadyCB(rd_old);
    rd_left = 0;
    CdControlF(9, 0);
}

static void cd_read(int job, u32 lba, u32 n, u32 dst)
{
    rd_dst = dst; rd_lba = lba; rd_left = n;
    if (!rd_go()) { rd_left = 0; ST->errors++; return; }
    ST->cdst = 1; ST->cdjob = job; ST->cd_lba = lba; ST->cd_n = n; ST->cd_dst = dst; ST->cd_t0 = VCOUNT;
    ST->reads++;
}

static void cd_abort(void)
{
    if (ST->cdst == 1) {
        if (!rd_left) {                          /* already complete: keep it */
            rd_stop(); ST->cdst = 0; ST->sectors += ST->cd_n; job_done(1); return;
        }
        rd_stop();
        ST->aborts++;
        if (ST->cdjob >= 8) pick_abort();
    }
    ST->cdst = 0; ST->cdjob = JOB_NONE;
}

static void job_done(int ok);

static __attribute__((noinline)) int cd_answer(u8 *res)      /* CdSync(1), asked once a frame, with a time limit (its
                                                    own starts again at every call): an answer that never comes is an error */
{
    static u32 none;
    int r = CdSync(1, res);
    if (!r && ++none > 120) { CdFlush_(); r = 5; }
    if (r) none = 0;
    return r;
}

static void cd_poll(void)
{
    u8 res[8];
    int r;
    if (ST->cdst == 1) {
        ST->busy_frames++;
        if (rd_left) {
            if ((int)(VCOUNT - rd_vc) > 90) {    /* no sector for 1.5 s: start again where it stopped (signed: a
                                                    vblank and a sector can come between the two loads) */
                ST->errors++;
                CdReadyCB(rd_old);
                if (!rd_go()) { rd_stop(); ST->cdst = 0; job_done(0); }
            }
            return;
        }
        rd_stop();
        ST->cdst = 0;
        ST->sectors += ST->cd_n;
        job_done(1);
    } else if (ST->cdst == 4) {                  /* the head / COMMON.SN8: the drive's position, then the read */
        r = cd_answer(res);
        if (r == 0) return;
        ST->cdst = 0; ST->cdjob = JOB_NONE;
        if (r == 2) ST->ret_lba = bcd2(res[5]) * 4500 + bcd2(res[6]) * 75 + bcd2(res[7]) - 150;
        if (ST->head_ok) cd_read(JOB_COM, sel8d.com_lba, (sel8d.com_size + 2047) >> 11, S8COM);
        else cd_read(JOB_HEAD, sel8d.mus_lba, SEL8_HEADN, SEL8_HEAD);
    } else if (ST->cdst == 2 || ST->cdst == 3) { /* park: Setloc then SeekL, each checked the next frame */
        r = cd_answer(res);
        if (r == 0) return;                      /* CdlNoIntr: still running */
        if (ST->cdst == 2 && r == 2) {           /* CdlComplete */
            CdControlF(ST->cdjob == JOB_DJPARK ? (int)DJS->seekcmd : 0x15, 0);   /* CdlSeekL (the XA position: the
                                                    game's own CdlSeekP) */
            ST->cdst = 3;
            return;
        }
        if (ST->cdjob == JOB_DJPARK) { ST->cdst = 0; job_done(r == 2); return; }
        ST->cdst = 0; ST->cdjob = JOB_NONE;
    }
}

/* ---- music ---- */
#define tmp ((u8 *)0x807e1800u)               /* music upload staging (2 KB): between s8's state (to 0x807e17ec) and rc.c's cache range 0x807e2000 */

#define SPUCNT   (*(volatile u16 *)0x1f801daau)
#define SPUSTAT  (*(volatile u16 *)0x1f801daeu)
#define SPUTADR  (*(volatile u16 *)0x1f801da6u)
#define SPUFIFO  (*(volatile u16 *)0x1f801da8u)
#define SPUTCTL  (*(volatile u16 *)0x1f801dacu)
#define D4CHCR   (*(volatile u32 *)0x1f8010c8u)

static int spu_idle(void) { return !(SPUSTAT & 0x400) && !(D4CHCR & 0x01000000u) && !(SPUCNT & 0x30); }

/* n bytes to SPU RAM at a, by the data FIFO (manual write, 32 halfwords at a time): no DMA, so libspu's transfer-done
   flag (its DMA4 interrupt) is not touched; only when no transfer runs (spu_idle) */
static void spu_put(u32 a, const u8 *src, u32 n)
{
    const u16 *h = (const u16 *)src;
    u32 i, k, t = SPUTCTL;
    SPUTCTL = 4;
    SPUTADR = (u16)(a >> 3);
    for (i = 0; i < n / 2; i += 32) {
        for (k = 0; k < 32; k++) SPUFIFO = h[i + k];
        SPUCNT = (SPUCNT & ~0x30) | 0x10;        /* manual write */
        for (k = 0; k < 100000 && (SPUSTAT & 0x400); k++) ;
        SPUCNT &= ~0x30;
    }
    SPUTCTL = (u16)t;
}

static u32 sect_addr(u32 s)                      /* stream sector s (absolute) in RAM, 0: not there */
{
    u32 t = s % sel8d.mus_nsect;
    if (t < SEL8_HEADN) return SEL8_HEAD + t * 2048;
    if (s >= ST->fetched || ST->fetched - s > ST->ring_n) return 0;
    return ST->ring_lo + (s % ST->ring_n) * 2048;
}

static void upload(u32 u)                        /* stream sector u -> SPU ring slot u % NSC (both channels) */
{
    if (sel8d.flags & 0x200) { ST->uploaded = u + 1; return; }   /* (dev: bisect) */
    const u32 *s = (const u32 *)sect_addr(u);
    u32 *d = (u32 *)tmp, k, slot = u % NSC;
    for (k = 0; k < 512; k++) d[k] = s[k];
    if (slot == 0) { tmp[1] |= 4; tmp[1024 + 1] |= 4; }                     /* loop start: the ring's first block */
    if (slot == NSC - 1) { tmp[1023 - 14] |= 3; tmp[2047 - 14] |= 3; }      /* last block: end + repeat */
    spu_put(SPUL + slot * 1024, tmp, 1024);
    spu_put(SPUR + slot * 1024, tmp + 1024, 1024);
    ST->uploaded = u + 1;
}

static u32 played(void)                          /* chunks the voices have finished (estimate from the vblanks) */
{
    if (ST->mstate != 2) return 0;
    return (((VCOUNT - ST->t_on) * sel8d.spv_q8) >> 8) / SPS;
}

static void announcer(int on)                    /* (patched once at boot: sel8_boot) */
{
    (void)on;
    return;
    u32 a = 0x2c420000u | (on ? 0xb : 0xd), w = 0x28420000u | (on ? 0x16 : 0x17), f = 0;
    if ((ANNC[0] & 0xffff0000u) == 0x2c420000u && ANNC[0] != a) { ANNC[0] = a; f = 1; }
    if ((VWAIT[0] & 0xffff0000u) == 0x28420000u && VWAIT[0] != w) { VWAIT[0] = w; f = 1; }
    if (f) flush();
}

static void music_stop(void)
{
    if (ST->mstate == 2) {
        VREG(VL, 0) = VREG(VL, 2) = VREG(VR, 0) = VREG(VR, 2) = 0;
        KOFF_HI = VBITS;
    }
    ST->mstate = 0;
    announcer(0);
}

#define RINGEV 128u                              /* ring made by eviction: 128 sectors (6 s) */
static u32 ring_evict(void);
static u32 ring_evn;                             /* its size (RINGEV, else RINGMIN) */

static void ring_pick(void)                      /* streaming ring: the largest gap of R8 arena range 0 (not over a
                                                    record or a cache entry), else the 12 sectors at SEL8_RAMA */
{
    u32 iv[2 * (12 + 80)], n = 0, k, j, a, best = 0, bestn = 0;
    const u32 *h = (const u32 *)R8H, *rc = (const u32 *)RCST;
    if (h[0] == 0x48523852u)
        for (k = 0; k < 12; k++) {
            const u32 *e = h + 7 + 6 * k;
            if (e[0] && e[3] < R0HI && e[3] + r2k(e[2]) > R0LO) { iv[n++] = e[3]; iv[n++] = e[3] + r2k(e[2]); }
        }
    if (rc[0] == 0x33435238u)
        for (k = 0; k < 80; k++) {
            const u32 *e = rc + 16 + 6 * k;
            u32 sz = e[1] & 0x7fffffffu;
            if (sz && e[2] < R0HI && e[2] + r2k(sz) > R0LO) { iv[n++] = e[2]; iv[n++] = e[2] + r2k(sz); }
        }
    for (a = R0LO; a < R0HI; ) {                 /* walk the gaps in address order */
        u32 nx = R0HI, end = a;
        int in = 0;
        for (j = 0; j < n; j += 2) {
            if (iv[j] <= a && iv[j + 1] > a) { in = 1; if (iv[j + 1] > end) end = iv[j + 1]; }
            else if (iv[j] > a && iv[j] < nx) nx = iv[j];
        }
        if (in) { a = end; continue; }
        if (nx - a > bestn || (nx == R0HI && nx - a >= 128u * 2048)) { best = a; bestn = nx - a; }   /* the top gap
                                                    first: the records the select adds pack from the bottom */
        if (nx == R0HI && nx - a >= 128u * 2048) break;
        a = nx;
    }
    if (bestn >= RINGMIN * 2048) {                /* (48 sectors: 2.3 s of music + the SPU ring's 1.1 s; below that,
                                                    eviction: a full arena (four big characters) kept its free 60
                                                    sectors and the cache entries a rematch reads again, l15 pairs) */
        ST->ring_n = bestn / 2048 > RINGMAX ? RINGMAX : bestn / 2048;
        ST->ring_lo = best + bestn - ST->ring_n * 2048;   /* the gap's top end */
    } else if ((a = ring_evict()) != 0) {        /* no gap (ARCADE after a few fights: the arena is full of earlier
                                                    opponents' records): make room, so the drive is free for picks */
        ST->ring_lo = a; ST->ring_n = ring_evn;
    } else {
        ST->ring_lo = SEL8_RAMA; ST->ring_n = SEL8_RAMAN;
    }
}

static void music_want(void)
{
    ST->mstate = 1;
    ST->t_cmd = VCOUNT;
    ST->fetched = SEL8_HEADN;                    /* the head is resident */
    ST->uploaded = 0;
    ST->kon_late = 0;
    ring_pick();
    announcer(1);
}

static void keyon(void)
{
    if (sel8d.flags & 0x100) { ST->mstate = 2; ST->t_on = VCOUNT; return; }   /* (dev: bisect) */
    u32 att = (u32)XAS(0x1e) * 6 / 10, v;        /* the XA player's CD attenuation (0x80 = 1.0): 0.6 x its volume */
    v = ((u32)CDVOL_L * att >> 8) * sel8d.vol_num >> 16;
    if (v > 0x3fff) v = 0x3fff;
    ST->vol = v;
    PMON_HI &= ~VBITS; NON_HI &= ~VBITS; EON_HI &= ~VBITS;
    VREG(VL, 0) = (u16)v; VREG(VL, 2) = 0; VREG(VR, 0) = 0; VREG(VR, 2) = (u16)v;
    VREG(VL, 4) = VREG(VR, 4) = PITCH;
    VREG(VL, 6) = VREG(VL, 0xe) = SPUL >> 3;
    VREG(VR, 6) = VREG(VR, 0xe) = SPUR >> 3;
    VREG(VL, 8) = VREG(VR, 8) = 0x000f;          /* attack at once, sustain level max */
    VREG(VL, 0xa) = VREG(VR, 0xa) = 0x0000;      /* sustain up (stays at max), release at once */
    KON_HI = VBITS;
    ST->mstate = 2;
    ST->t_on = VCOUNT;
}

static void music_frame(void)
{
    u32 p, lead, n;
    if (!ST->mstate) return;
    if (ST->mstate == 1) {                       /* before the key-on: fill the ring from the head */
        for (n = 0; n < 2 && ST->uploaded < NSC - 2 && sect_addr(ST->uploaded); n++) {
            if ((RC1 >= sel8d.inf_line + 20 && ST->uploaded >= 8) || !spu_idle()) break;
            upload(ST->uploaded);
        }
        if (VCOUNT - ST->t_cmd >= sel8d.delay) {
            if (ST->uploaded >= 8) { ST->kon_late = VCOUNT - ST->t_cmd - sel8d.delay; keyon(); }
        }
        return;
    }
    p = played();
    lead = ST->uploaded > p ? ST->uploaded - p : 0;
    if (lead < 1) ST->underrun++;
    if (lead > ST->maxlead) ST->maxlead = lead;
    for (n = 0; n < 2 && ST->uploaded - p < NSC - 3 && sect_addr(ST->uploaded); n++) {   /* at most two a frame
                                                    (the voices use 0.4 a frame), early enough, the SPU idle */
        if ((RC1 >= sel8d.inf_line + 20 && ST->uploaded - p > 4) || !spu_idle()) break;
        upload(ST->uploaded);
    }
    lead = ST->uploaded - p;
    if (lead < ST->minlead) ST->minlead = lead;
    if (lead < 4) ST->starve++;
}

/* ---- picks (phase B): character blocks + R8 records preloaded during the select ----
 * Same result as the module's rc_fetch / r8fill would leave (rc.c, ap8r.c): the block's items as rc block entries,
 * the R8 record decoded in place into R8 arena range 0 and registered in the arena header, both marked as the coming
 * battle's (used = tick + 1: rc_init / r8_prefetch add 1).  The module then finds them resident (sum-checked hits). */
#define R8HMAG 0x48523852u
#define RCMAG  0x33435238u
#define NRC    80
#define BLK    0x80000000u
#define C8BMAG 0x31423843u
#define TEAM   ((volatile s16 *)0x8007b8aau)     /* 4 x id * 2: P1 main, P1 partner, P2 main, P2 partner (cursor) */
#define NPICK1 (*(volatile u8 *)0x8007cfaeu)     /* characters P1 / P2 has confirmed (0..2) */
#define NPICK2 (*(volatile u8 *)0x8007cfc8u)
struct r8e { u32 c, msf, size, base, sum, used; };
struct r8h { u32 magic, tick, hits, reads, fails, patched, nrec; struct r8e e[12]; };
struct rce { u32 msf, size, base, sum, used, own; };
struct rcs { u32 magic, tick, hits, miss, stored, bad, nent, blk, rlo, rhi, inf, dbg[5]; struct rce e[NRC]; };
#define H  ((struct r8h *)R8H)
#define RC ((struct rcs *)RCST)
enum { JOB_BLK = 8, JOB_Z };

static const u32 rlo4[4] = { 0x80740000u, 0x807d2000u, 0x807e2000u, 0x80220000u };
static const u32 rhi4[4] = { 0x807d0000u, 0x807df000u, 0x807f0000u, 0x80600000u };

static u32 msf_lba(u32 m) { return bcd2(m & 0xff) * 4500 + bcd2(m >> 8 & 0xff) * 75 + bcd2(m >> 16 & 0xff) - 150; }
static u32 ovl(u32 a, u32 n, u32 b, u32 m) { u32 lo = a > b ? a : b, hi = a + n < b + m ? a + n : b + m; return hi > lo ? hi - lo : 0; }
static u32 nbe(const struct rce *e) { return r2k(e->size & ~BLK); }

/* TAG OFF, TRAINING or ARCADE FRAMES OFF, one side with a second fighter: the whole battle takes the stock loader and the stock files
 * (tagload.c TYPESEL).  The records are of no use then: the files themselves are read during the select. */
#define TAGOFF (*(volatile u8 *)0x80011768u)
#define STATE1 (*(volatile u8 *)0x8007cfb0u)     /* the sides' steps in the select: 8 = choosing the second fighter */
#define STATE2 (*(volatile u8 *)0x8007cfcau)
#define FTAB   ((volatile u32 *)0x800255e4u)
static u32 pair;                                 /* bit per side */

static void hdrs(void)                           /* r8hdr() / st() of the module: initialised if never set */
{
    u32 k;
    if (H->magic != R8HMAG) { for (k = 0; k < sizeof(struct r8h) / 4; k++) ((u32 *)H)[k] = 0; H->magic = R8HMAG; }
    if (RC->magic != RCMAG || RC->nent != NRC) {
        for (k = 0; k < sizeof(struct rcs) / 4; k++) ((u32 *)RC)[k] = 0;
        RC->magic = RCMAG; RC->nent = NRC;
    }
}

#define NJ 4
enum { RD_NONE, RD_BLK, RD_ZWAIT, RD_Z, RD_ZOK, RD_DONE };
struct pj { u32 c, rd, pa, prs, pblk, pblkn, t0; };
static struct pj jb[NJ];
#define NPEND 8
struct pend { u32 slot, base, n, bytes, pos, sum; };   /* block items whose sums are being taken (n = 0: free) */
static struct pend pd[NPEND];

static int kept(const struct r8e *e)             /* a record this select needs (or made) */
{
    u32 c = e->c - 1;
    if (!e->c) return 0;
    if (e->used == H->tick + 1) return 1;
    return c < 0x17 && (ST->want >> c & 1);
}

static int hot(const struct rce *e) { return e->size && e->used == RC->tick + 1; }

/* [a, a + n) in the allowed ranges (rec: range 0 only): -1 = over something this select keeps, else the bytes of
   other (evictable) records / cache entries it covers */
static int cost(u32 a, u32 n, int rec)
{
    u32 k, c = 0;
    int ok = 0;
    for (k = rec ? 3 : 0; k < 4; k++) if (a >= rlo4[k] && a + n <= rhi4[k]) ok = 1;
    if (!ok) return -1;
    if (ST->mstate && ovl(a, n, ST->ring_lo, ST->ring_n * 2048)) return -1;
    for (k = 0; k < NPEND; k++) if (pd[k].n && ovl(a, n, pd[k].base, pd[k].n)) return -1;
    for (k = 0; k < NJ; k++) {                   /* the select's own records being read / decoded, blocks in flight */
        if (jb[k].rd != RD_NONE && jb[k].rd != RD_DONE && jb[k].pa && ovl(a, n, jb[k].pa, jb[k].prs)) return -1;
        if (jb[k].rd == RD_BLK && ovl(a, n, jb[k].pblk, jb[k].pblkn)) return -1;
    }
    for (k = 0; k < 12; k++) {
        const struct r8e *e = &H->e[k];
        u32 o = e->c ? ovl(a, n, e->base, r2k(e->size)) : 0;
        if (o) { if (kept(e)) return -1; c += o; }
    }
    for (k = 0; k < NRC; k++) {
        const struct rce *e = &RC->e[k];
        u32 o = e->size ? ovl(a, n, e->base, nbe(e)) : 0;
        if (o) { if (hot(e)) return -1; c += o; }
    }
    return (int)c;
}

static u32 place(u32 n, int rec)                 /* least-eviction place for n bytes (lowest address on ties), 0: none */
{
    u32 cand[4 + 12 + NRC + 1 + NJ], m = 0, k, best = 0;
    int bc = -1;
    for (k = rec ? 3 : 0; k < 4; k++) cand[m++] = rlo4[k];
    for (k = 0; k < 12; k++) if (H->e[k].c) cand[m++] = H->e[k].base + r2k(H->e[k].size);
    for (k = 0; k < NRC; k++) if (RC->e[k].size) cand[m++] = RC->e[k].base + nbe(&RC->e[k]);
    if (ST->mstate) cand[m++] = ST->ring_lo + ST->ring_n * 2048;
    for (k = 0; k < NJ; k++) if (jb[k].rd != RD_NONE && jb[k].rd != RD_DONE && jb[k].pa) cand[m++] = jb[k].pa + jb[k].prs;
    for (k = 0; k < m; k++) {
        int c = cost(cand[k], n, rec);
        if (c >= 0 && (bc < 0 || c < bc || (c == bc && cand[k] < best))) { bc = c; best = cand[k]; }
    }
    return bc < 0 ? 0 : best;
}

static void evict(u32 a, u32 n)
{
    u32 k;
    for (k = 0; k < 12; k++)
        if (H->e[k].c && !kept(&H->e[k]) && ovl(a, n, H->e[k].base, r2k(H->e[k].size))) { H->e[k].c = 0; ST->n_evr++; }
    for (k = 0; k < NRC; k++)
        if (RC->e[k].size && !hot(&RC->e[k]) && ovl(a, n, RC->e[k].base, nbe(&RC->e[k]))) { RC->e[k].size = 0; ST->n_evc++; }
}

static u32 ring_evict(void)                      /* the least-eviction place for the ring in range 0, cleared; the
                                                    P1 team's records stay (ARCADE: at XACMD the P2 slots still hold
                                                    the last CPU team): earlier opponents' records and cold cache
                                                    entries go.  0: none */
{
    u32 w = ST->want, s, a, n = RINGEV * 2048;
    for (s = 0; s < 4; s++) {                    /* ARCADE: P1's team (the CPU team changes); VERSUS / TRAINING: all
                                                    four (a rematch reads them again: l16 pairs evicted P2's main) */
        u32 c = (u32)(u16)TEAM[s] >> 1;
        if (s >= 2 && *(volatile signed char *)0x8007b740u == 0) break;
        if (c >= 1 && c <= 0x16) ST->want |= 1u << c;
    }
    ST->ring_n = 0;                              /* (cost: not over the old ring) */
    a = place(n, 1);
    if (!a) { n = RINGMIN * 2048; a = place(n, 1); }   /* (then a smaller one) */
    if (a) evict(a, n);
    ST->want = w;
    ring_evn = n / 2048;
    return a;
}

static int rcslot(void)                          /* a free cache entry slot, else the least recently used cold one */
{
    int k, b = -1;
    for (k = 0; k < NRC; k++) {
        int q, p = 0;
        for (q = 0; q < NPEND; q++) if (pd[q].n && pd[q].slot == (u32)k) p = 1;
        if (p) continue;
        if (!RC->e[k].size) return k;
        if (!hot(&RC->e[k]) && (b < 0 || RC->e[k].used < RC->e[b].used)) b = k;
    }
    if (b >= 0) { RC->e[b].size = 0; ST->n_evc++; }
    return b;
}

static int rec_of(u32 c)                         /* arena slot holding c's current R8 record, -1 none */
{
    int k;
    for (k = 0; k < 12; k++)
        if (H->e[k].c == c + 1 && H->e[k].msf == sel8d.c8[c][1] && H->e[k].size == sel8d.c8[c][4]) return k;
    return -1;
}

static int items_of(u32 c)                       /* bit i: block item i of c cached */
{
    int k, m = 0;
    for (k = 0; k < NRC; k++)
        if (RC->e[k].size && (RC->e[k].size & BLK) && (RC->e[k].own & 0xff) == c) m |= 1 << (RC->e[k].own >> 8 & 0xff);
    return m;
}

/* ---- inflate coroutine (runs in VSync(0)'s idle time, a budget of input bytes per frame) ---- */
#include "inflate.h"
struct co { u32 r[11]; };                        /* s0-s7, fp, sp, ra */
static struct co co_main, co_inf;
static u16 lsub[640];
#define LSYM   ((u16 *)0x807f90f0u)           /* 288 half-words, below the coroutine's stack (sel8.h map) */
#define spinf  ((u32 *)0x807f8a00u)           /* the scratchpad while the decoder runs (0x370 B; sel8.h map) */
#define spgame ((u32 *)0x807f8d80u)           /* the game's scratchpad meanwhile (0x370 B, to 0x807f90f0) */
static const u8 *z0p, *zend;
static u8 *jout;                                 /* the record being decoded, its character, its arena sum */
static u32 jc, jsum;
static u32 znsec, zsent, zbudget;
u32 zab;                                         /* (deferred job: its read failed) */
static u32 line_now = 140;                       /* decode only while root counter 1 is below this line (per scene:
                                                    the select, the VS screen, the fight intro; finish: no limit) */
extern void co_sw(struct co *save, const struct co *load);
__asm__(
    ".set noreorder\n"
    ".globl co_sw\n"
    "co_sw:\n"
    "  sw $s0, 0($a0)\n  sw $s1, 4($a0)\n  sw $s2, 8($a0)\n  sw $s3, 12($a0)\n"
    "  sw $s4, 16($a0)\n  sw $s5, 20($a0)\n  sw $s6, 24($a0)\n  sw $s7, 28($a0)\n"
    "  sw $fp, 32($a0)\n  sw $sp, 36($a0)\n  sw $ra, 40($a0)\n"
    "  lw $s0, 0($a1)\n  lw $s1, 4($a1)\n  lw $s2, 8($a1)\n  lw $s3, 12($a1)\n"
    "  lw $s4, 16($a1)\n  lw $s5, 20($a1)\n  lw $s6, 24($a1)\n  lw $s7, 28($a1)\n"
    "  lw $fp, 32($a1)\n  lw $sp, 36($a1)\n  lw $ra, 40($a1)\n"
    "  nop\n"                                    /* load delay: jr must see the new ra */
    "  jr $ra\n"
    "  nop\n"
    ".set reorder\n"
);

const u8 *in_more(const u8 *p)
{
    for (;;) {
        u32 k = ((u32)(p + 16 - z0p)) >> 11, m;
        if (ST->inf_on == 3 || zab) return p + 0x10000;      /* abandoned (read aborted / failed) */
        u32 got = znsec;                         /* (decoded once its read is complete) */
        if (k >= znsec) k = znsec - 1;
        if (k < got && ((volatile u32 *)z0p)[(k << 9) + 511] != zsent && zbudget &&
            (*(volatile u32 *)0x1f801110u & 0xffff) < line_now) {
            const u8 *lim;
            m = k + 1;
            while (m < got && ((volatile u32 *)z0p)[(m << 9) + 511] != zsent) m++;
            lim = m >= znsec ? zend : z0p + (m << 11) - 16;
            if (lim <= p) {
                if (m < znsec) goto wait;
                lim = p + 16;                    /* the stream's end: its last refill reads the sector padding */
            }
            if ((u32)(lim - p) > zbudget) lim = p + zbudget;
            if ((u32)(lim - p) > 256) lim = p + 256;          /* the deadline is checked every 256 B (~0.35 ms) */
            zbudget -= (u32)(lim - p);
            ST->inf_bytes += (u32)(lim - p);
            return lim;
        }
    wait:
        co_sw(&co_inf, &co_main);                          /* wait: the next frame */
    }
}

static void co_entry(void)
{
    Tabs tb;
    u32 i, *sp = (u32 *)0x1f800000u;
    tb.lfast = (u16 *)0x1f800000u; tb.dfast = (u16 *)0x1f800200u; tb.lsym = LSYM; tb.lsub = lsub;
    tb.lfb = 8; tb.dfb = 6;
    for (i = 0; i < 59; i++) sp[160 + i] = inflate_ldtabs[i];
    ST->inf_res = (u32)inflate(jout, z0p, z0p, &tb);
    {                                            /* the checks too, in chunks (the frame's deadline): size, word sum,
                                                    zero tail, the arena's sum */
        u32 raw = sel8d.c8[jc][4], n = ST->inf_res, k, s1 = 0, s2 = 0x5a17u, q;
        ST->dbg[10] = 0;
        if (n == raw) {
            for (; n & 3; n++) jout[n] = 0;
            for (k = 0; k < n / 4; k += 1024) {
                for (q = k; q < k + 1024 && q < n / 4; q++) s1 += ((const u32 *)jout)[q];
                if (RC1 >= line_now) co_sw(&co_inf, &co_main);
            }
            for (k = n; k < r2k(raw); k++) jout[k] = 0;
            for (k = 0; k < sel8d.c8[jc][4] / 4; k += 1024) {
                for (q = k; q < k + 1024 && q < sel8d.c8[jc][4] / 4; q++) s2 += ((const u32 *)jout)[q];
                if (RC1 >= line_now) co_sw(&co_inf, &co_main);
            }
            ST->dbg[10] = s1 == sel8d.c8[jc][7] ? 1 : 2;
            jsum = s2;
        }
    }
    ST->inf_on = 2;
    for (;;) co_sw(&co_inf, &co_main);
}

static void inf_slice(void)                      /* one frame of decoding: swap the scratchpad, run, swap back */
{
    u32 *sp = (u32 *)0x1f800000u, i;
    if (ST->inf_on != 1) return;
    if ((*(volatile u32 *)0x1f801110u & 0xffff) >= line_now) return;
    for (i = 0; i < 220; i++) { spgame[i] = sp[i]; sp[i] = spinf[i]; }
    zbudget = sel8d.inf_budget;
    co_sw(&co_main, &co_inf);
    for (i = 0; i < 220; i++) { spinf[i] = sp[i]; sp[i] = spgame[i]; }
    ST->inf_frames++;
}

static void inf_start(void)
{
    co_inf.r[9] = SEL8_STK - 16;
    co_inf.r[10] = (u32)co_entry;
    ST->inf_on = 1; ST->inf_res = 0;
}

/* ---- the pick engine: a reader (blocks, then each deflated R8 into the end of its record's reserve) and a decoder
 * (one record at a time, in VSync(0)'s idle time; sel8_finish() decodes the rest at full speed when the module asks) */
static int jdec = -1, jrd = -1;                  /* the job being decoded / read */

static void jobs_reset(void)
{
    int j;
    for (j = 0; j < NJ; j++) jb[j].rd = RD_NONE;
    for (j = 0; j < NPEND; j++) pd[j].n = 0;
    jdec = jrd = -1;
    ST->inf_on = 0;
}

static void pair_change(void)                    /* the other kind of files from here on: what was read for the first kind
                                                    may go */
{
    u32 k;
    hdrs();
    if (ST->cdst == 1 && ST->cdjob >= JOB_BLK) cd_abort();
    jobs_reset();                                /* (also what the abort just entered: no sum, no entry) */
    ST->done = ST->failed = 0;
    for (k = 0; k < 12; k++) if (H->e[k].used > H->tick) H->e[k].used = H->tick;
    for (k = 0; k < NRC; k++) if (RC->e[k].used > RC->tick) RC->e[k].used = RC->tick;
}

static void picks_frame(void)                    /* want: confirmed picks + characters the cursors rest on */
{
    u32 s, w = 0, np[2], o = pair, off = TAGOFF;
    np[0] = STATE1; np[1] = STATE2;
    if (!off || (*(volatile signed char *)0x8007b740u != 3 && !*(volatile u8 *)0x80011769u)) pair = 0;
    else for (s = 0; s < 2; s++)
        if (np[s] < 8) pair &= ~(1u << s);
        else if (np[s] == 8) pair |= 1u << s;
    if (!o != !pair) pair_change();
    np[0] = NPICK1; np[1] = NPICK2;
    for (s = 0; s < 4; s++) {
        u32 c = (u32)(u16)TEAM[s] >> 1, picked = (s & 1) < np[s >> 1];
        if (c != ST->hov[s]) { ST->hov[s] = c; ST->hovt[s] = 0; }
        else if (ST->hovt[s] < 0xffff) ST->hovt[s]++;
        if ((s & off) || c < 1 || c > 0x16 || !sel8d.c8[c][0]) continue;     /* (a second fighter: with the battle) */
        if (picked ? (sel8d.flags & 4) : ((sel8d.flags & 8) && ST->hovt[s] >= sel8d.hover_dwell)) w |= 1u << c;
    }
    ST->want = pair ? 0 : w;
}

static int picked(u32 c)
{
    u32 q, np[2];
    np[0] = NPICK1; np[1] = NPICK2;
    for (q = 0; q < 4; q++) if ((q & 1) < np[q >> 1] && ST->hov[q] == c) return 1;
    return 0;
}

static void sums_frame(int all)                  /* the pending items' word sums, a chunk at a time while the frame has
                                                    room (all: to the end); an item's entry appears when its sum is done */
{
    int k;
    for (k = 0; k < NPEND; k++) {
        struct pend *q = &pd[k];
        while (q->n) {
            u32 m = q->n - q->pos > 4096 ? 4096 : q->n - q->pos, i;
            const u32 *w = (const u32 *)(q->base + q->pos);
            if (!all && RC1 >= sel8d.inf_line + 40) return;
            for (i = 0; i < m / 4; i++) q->sum += w[i];
            q->pos += m;
            if (q->pos >= q->n) {
                struct rce *e = &RC->e[q->slot];
                e->sum = q->sum; e->used = RC->tick + 1; e->size = BLK | q->bytes;
                q->n = 0;
            }
        }
    }
}

static void item(u32 msf, u32 base, u32 bytes, u32 own)   /* a cache entry; it counts once its sum is taken */
{
    int j = rcslot(), k;
    for (k = 0; k < NPEND && pd[k].n; k++) ;
    if (j < 0 || k == NPEND) return;
    RC->e[j].msf = msf; RC->e[j].base = base; RC->e[j].sum = 0; RC->e[j].used = RC->tick + 1;
    RC->e[j].size = 0; RC->e[j].own = own;
    pd[k].slot = j; pd[k].base = base; pd[k].n = r2k(bytes); pd[k].bytes = bytes; pd[k].pos = 0; pd[k].sum = 0;
}

static void files_done(struct pj *J, u32 got)    /* got bytes of two stock files read: entries, the last one perhaps with
                                                    its first sectors only (rc.c rc_rd reads the rest) */
{
    volatile u32 *f = FTAB + 2 * J->c;
    u32 n = r2k(f[1]);
    J->rd = RD_NONE;
    if (got) item(f[0], J->pblk, got < n ? got : n, 0);
    if (got > n) item(f[2], J->pblk + n, got - n, 0);
}

static void blk_done(struct pj *J)               /* block read: its items become cache entries (their sums: sums_frame) */
{
    u32 c = J->c, *h = (u32 *)J->pblk, i;
    if (h[0] != C8BMAG || h[1] != c || h[2] > 4) { ST->failed |= 1u << c; ST->errors++; J->rd = RD_NONE; return; }
    for (i = 0; i < h[2]; i++) {
        u32 *it = h + 3 + 3 * i;
        item(it[0], (u32)h + it[2], it[1], c | i << 8);
    }
    if (rec_of(c) >= 0) { J->rd = RD_DONE; ST->done |= 1u << c; ST->t_done[c] = VCOUNT; }
    else J->rd = RD_ZWAIT;
}

static u32 imask(void) { return (sel8d.d_flags & 1) ? 0xb : 3; }   /* block items needed (--defer8: + the R8 head) */

static int is_partner(u32 c) { return c != ST->hov[0] && c != ST->hov[2] && (c == ST->hov[1] || c == ST->hov[3]); }

static int blocks_pending(void)                  /* a wanted character still lacks block items (not failed) */
{
    u32 c;
    for (c = 1; c < 0x17; c++)
        if ((ST->want >> c & 1) && !((ST->done | ST->failed) >> c & 1) && sel8d.c8[c][0] &&
            ((u32)items_of(c) & imask()) != imask()) return 1;
    return 0;
}

static int files_next(void)                      /* TAG OFF with second fighters: the next two files (a fighter's code and
                                                    sprites, a helper's sounds and sprites: neighbours on the disc) */
{
    u32 u, k;
    for (u = 0; u < 4; u++) {                    /* the stock loader's slots: mains, second fighters */
        u32 c = ST->hov[u < 2 ? 2 * u : 2 * u - 3], f, n, a;
        if ((ST->done >> (24 + u) & 1) || !((u & 1 ? NPICK2 : NPICK1) > u / 2) || c < 1 || c > 0x16) continue;
        for (k = 0; k < u; k++) if (ST->hov[k < 2 ? 2 * k : 2 * k - 3] == c) break;
        if (k < u) continue;                     /* (the same fighter twice is loaded once) */
        f = u < 2 ? 3 * c + 7 + 71 * u + (c > 0xf ? 5 : 0) : 2 * c + 54 + 48 * u;   /* (0x8002aeec, 0x8002b1ec) */
        n = r2k(FTAB[2 * f + 1]) + r2k(FTAB[2 * f + 3]);
        if (FTAB[2 * f + 1] && !can_read(n >> 11)) return 0;
        ST->done |= 1u << (24 + u);
        if (!FTAB[2 * f + 1] || !(a = place(n, 0))) continue;
        evict(a, n);
        jb[0].c = f; jb[0].pa = 0; jb[0].pblk = a; jb[0].pblkn = n;
        cd_read(JOB_BLK, msf_lba(FTAB[2 * f]), n >> 11, a);
        if (!ST->cdst) return 0;
        jb[0].rd = RD_BLK; jrd = 0;
        return 1;
    }
    return 0;
}

static int pick_next(void)                       /* the reader: next read, 1 = issued */
{
    u32 c, s, n;
    int j, f = -1;
    if (pair) return files_next();
    for (j = 0; j < NJ; j++)                     /* a deflated R8 whose block is in (--defer8: a partner's only when
                                                    every wanted block is in: the module can defer it, not them) */
        if (jb[j].rd == RD_ZWAIT && !((sel8d.d_flags & 1) && is_partner(jb[j].c) && blocks_pending())) {
            const u32 *b = sel8d.c8[jb[j].c];
            u32 z0;
            if (!can_read(r2k(b[3]) >> 11)) return 0;
            if (!jb[j].pa) {                     /* (a partner's: its place now) */
                u32 a;
                jb[j].rd = RD_NONE;
                a = place(jb[j].prs, 1);
                if (!a) { ST->failed |= 1u << jb[j].c; ST->n_noroom++; continue; }
                evict(a, jb[j].prs);
                jb[j].pa = a; jb[j].rd = RD_ZWAIT;
            }
            z0 = jb[j].pa + jb[j].prs - r2k(b[3]);
            cd_read(JOB_Z, msf_lba(b[2]), r2k(b[3]) >> 11, z0);
            if (!ST->cdst) return 0;
            jb[j].rd = RD_Z; jrd = j; ST->pc = jb[j].c;
            return 1;
        }
    for (j = 0; j < NJ; j++) if (jb[j].rd == RD_NONE || jb[j].rd == RD_DONE) { f = j; break; }
    if (f < 0) return 0;
    for (s = 0; s < 16; s++) {                   /* characters without their R8 record first (confirmed picks, then
                                                    the others wanted), then the ones that only lack block items; mains
                                                    (slots 0, 2) before partners (1, 3) */
        static const u8 so[4] = { 0, 2, 1, 3 };
        u32 bit, its, rec, sz, a;
        struct pj *J = &jb[f];
        int busy = 0;
        c = ST->hov[so[s & 3]];
        if (c < 1 || c > 0x16) continue;
        bit = 1u << c;
        {
            if (!(ST->want & bit) || ((ST->done | ST->failed) & bit)) continue;
            if (!(s & 4) && !picked(c)) continue;
            for (j = 0; j < NJ; j++) if (jb[j].c == c && jb[j].rd != RD_NONE && jb[j].rd != RD_DONE) busy = 1;
            if (busy) continue;
            hdrs();
            its = (u32)items_of(c); rec = rec_of(c) >= 0;
            if (rec && (its & imask()) == imask()) { ST->done |= bit; ST->n_hit++; ST->t_done[c] = VCOUNT; continue; }
            if ((!(s & 8)) == rec) continue;     /* (phase: record missing / items only) */
            n = sel8d.c8[c][0] >> 24;
            if ((its & imask()) != imask() && !can_read(n)) return 0;
            J->c = c; J->pa = 0; J->prs = 0; J->rd = RD_ZWAIT; J->t0 = VCOUNT;
            if (!rec) {
                sz = r2k(sel8d.c8[c][4]);
                J->prs = sel8d.c8[c][5] > sz ? sel8d.c8[c][5] : sz;
                J->rd = RD_NONE;                 /* (not reserved while its place is searched) */
                if ((sel8d.d_flags & 1) && is_partner(c) && (its & imask()) != imask()) {
                    J->pa = 0; J->rd = RD_ZWAIT;    /* --defer8: a partner's place when its R8 read starts */
                    goto blk;
                }
                a = place(J->prs, 1);
                if (!a) { ST->failed |= bit; ST->n_noroom++; continue; }
                evict(a, J->prs);
                J->pa = a; J->rd = RD_ZWAIT;
            }
        blk:
            if ((its & imask()) != imask()) {
                a = place(n * 2048, 0);
                if (!a) { J->rd = RD_NONE; ST->failed |= bit; ST->n_noroom++; continue; }
                evict(a, n * 2048);
                J->pblk = a; J->pblkn = n * 2048;
                cd_read(JOB_BLK, msf_lba(sel8d.c8[c][0]), n, a);
                if (!ST->cdst) { J->rd = RD_NONE; return 0; }
                J->rd = RD_BLK; jrd = f; ST->pc = c;
                return 1;
            }
            return pick_next();                  /* items cached: the R8 only */
        }
    }
    return 0;
}

static void pick_job_done(int job, int ok)
{
    struct pj *J;
    if (jrd < 0) return;
    J = &jb[jrd];
    jrd = -1;
    if (job == JOB_BLK) {
        if (pair && ok) files_done(J, J->pblkn);
        else if (!ok) J->rd = RD_NONE;
        else blk_done(J);
    } else if (job == JOB_Z) {
        J->rd = ok ? RD_ZOK : RD_ZWAIT;
    }
}

static void pick_abort(void)                     /* a read of ours was cut (RD / XA command): undo the step */
{
    if (jrd < 0) return;
    if (jb[jrd].rd == RD_BLK && pair) files_done(&jb[jrd], (rd_lba - ST->cd_lba) << 11);
    else if (jb[jrd].rd == RD_BLK) jb[jrd].rd = RD_NONE;
    else if (jb[jrd].rd == RD_Z) jb[jrd].rd = RD_ZWAIT;
    jrd = -1;
}

static void dec_done(void)                       /* the decoder finished a record: check it, register it */
{
    struct pj *J = &jb[jdec];
    u32 c = J->c, raw = sel8d.c8[c][4], i = ST->inf_res, k, s = jsum;
    u8 *a = (u8 *)J->pa;
    int b = -1;
    ST->inf_on = 0; jdec = -1;
    J->rd = RD_NONE;
    if (i != raw || ST->dbg[10] != 1) { ST->failed |= 1u << c; ST->errors++; return; }
    for (k = 0; k < 12; k++) {
        if (!H->e[k].c) { b = k; break; }
        if (!kept(&H->e[k]) && (b < 0 || H->e[k].used < H->e[b].used)) b = k;
    }
    if (b < 0) { ST->n_noroom++; return; }
    H->e[b].base = (u32)a; H->e[b].msf = sel8d.c8[c][1]; H->e[b].size = sel8d.c8[c][4];
    H->e[b].sum = s; H->e[b].used = H->tick + 1; H->e[b].c = c + 1;
    J->rd = RD_DONE;
    ST->done |= 1u << c; ST->n_pre++; ST->t_done[c] = VCOUNT;
}

static void dec_tick(void)                       /* the decoder: start the next complete record, finish one */
{
    int j;
    if (ST->inf_on == 2) dec_done();
    if (ST->inf_on || jdec >= 0) return;
    for (j = 0; j < NJ; j++)
        if (jb[j].rd == RD_ZOK) {
            const u32 *b = sel8d.c8[jb[j].c];
            jdec = j; jout = (u8 *)jb[j].pa; jc = jb[j].c;
            z0p = (const u8 *)(jb[j].pa + jb[j].prs - r2k(b[3])); zend = z0p + b[3];
            znsec = r2k(b[3]) >> 11; zsent = b[6];
            inf_start();
            return;
        }
}

/* ---- deferred partner records (--defer8, docs/LOADTIME.md 15) ----
 * The module queues up to two partner records (head in place, sel8.h struct sel8dj).  In the fight intro, once the
 * game has parked the drive for the battle music (XA command 2: CdlSeekP, the drive idle until the fight phase's
 * command 6 = CdlReadN from there), sel8 reads each deflated rest to the end of its reserve, puts the drive back
 * (CdlSetmode with the game's mode, CdlSetloc + CdlSeekP to the XA position: what the game left) and decodes in the
 * frame's idle time.  The gate (sel8_dgate) completes everything synchronously when the game needs the drive or the
 * fight starts first. */
static int djq = -1;                             /* job being decoded */
extern u32 zab;
static u32 dj_rd = 0;                            /* job being read + 1 */
static int dj_busy;                              /* inside the gate (its own RD of a fallback) */

static void dj_sent(volatile struct dj1 *J)      /* arrival marks: the sentinel in each sector's last word */
{
    u32 n, *z = (u32 *)(J->a + J->rs - J->zn * 2048);
    for (n = 0; n < J->zn; n++) z[(n << 9) + 511] = J->sent;
}

static u32 dj_step;                              /* 1 next read wanted; 2 restore: CdlSetmode, 3 restore: CdlSetloc */

static int dj_left(void)                         /* a deflated rest still to read */
{
    u32 i;
    for (i = 0; i < DJS->n; i++) if (DJS->j[i].st == 1) return 1;
    return 0;
}

static int dj_read_next(void)                    /* next deflated rest: 1 issued, 0 none left */
{
    u32 i;
    for (i = 0; i < DJS->n; i++) {
        volatile struct dj1 *J = &DJS->j[i];
        if (J->st != 1) continue;
        dj_sent(J);
        cd_read(JOB_DJ, J->zlba, J->zn, J->a + J->rs - J->zn * 2048);
        if (!ST->cdst) { DJS->errors++; return 0; }
        J->st = 2; J->t_rd = VCOUNT; dj_rd = i + 1;
        if (!DJS->t_start) DJS->t_start = VCOUNT;
        return 1;
    }
    return 0;
}

static void dj_restore(void) { DJS->state = 3; dj_step = 2; }   /* the drive back as the game left it (dj_poll) */

static void dj_poll(void)                        /* the next step once the drive's last command is complete: each
                                                    command is issued without waiting (CdControlF), checked next frame */
{
    static u8 loc[4], mode;
    u8 res[8];
    if (!dj_step || ST->cdst || cd_answer(res) == 0) return;
    if (dj_step == 1) {                          /* (the Pause after the previous read is done) */
        dj_step = 0;
        if (!dj_read_next()) dj_restore();
        return;
    }
    if (dj_step == 2) {
        mode = (u8)DJS->mode;
        dj_step = 3;
        if (CdMode_() != mode) {
            if (CdControlF(0x0e, &mode)) { CDMODE = mode; return; }
            DJS->errors++;
        }
    }
    if (dj_step == 3) {
        dj_step = 0;
        if (!DJS->loc) { DJS->t_restored = VCOUNT; DJS->state = 4; return; }
        *(u32 *)loc = DJS->loc;
        if (!CdControlF(2, loc)) { DJS->errors++; DJS->t_restored = VCOUNT; DJS->state = 4; return; }
        ST->cdst = 2; ST->cdjob = JOB_DJPARK; ST->seeks++;
    }
}

static void dj_job_done(int job, int ok)
{
    if (job == JOB_DJ) {
        volatile struct dj1 *J = dj_rd ? &DJS->j[dj_rd - 1] : 0;
        dj_rd = 0;
        if (J) {
            if (ok) { J->st = 3; J->got = J->zn; J->t_in = VCOUNT; }
            else { J->st = 5; DJS->errors++; }
        }
        if (DJS->state == 2) { if (dj_left()) dj_step = 1; else dj_restore(); }
    } else if (job == JOB_DJPARK) {
        if (!ok) DJS->errors++;
        DJS->t_restored = VCOUNT;
        if (DJS->state == 3) DJS->state = 4;
    }
}

static u32 r8sum5(const u32 *p, u32 n) { u32 s = 0x5a17u; n >>= 2; while (n--) s += *p++; return s; }

static void dj_register(volatile struct dj1 *J, u32 sum)   /* the arena entry gets its sum: complete */
{
    struct r8e *e = &H->e[J->k];
    if (J->k < 12 && e->c == J->c + 1 && e->base == J->a) e->sum = sum;
    J->st = 4; J->t_dec = VCOUNT;
}

static void dj_fallback(volatile struct dj1 *J)  /* decode failed: the R8 file itself, by the game's RD */
{
    volatile u32 *ft = (volatile u32 *)0x800255e4u;
    u32 a0 = ft[0x1ab * 2], a1 = ft[0x1ab * 2 + 1];
    DJS->fallback++;
    ft[0x1ab * 2] = sel8d.c8[J->c][1]; ft[0x1ab * 2 + 1] = sel8d.c8[J->c][4];
    ((int (*)(int, void *))0x80024800u)(0x1ab, (void *)J->a);
    ft[0x1ab * 2] = a0; ft[0x1ab * 2 + 1] = a1;
    dj_register(J, r8sum5((const u32 *)J->a, sel8d.c8[J->c][4]));
}

/* the deferred streams are LZ4 (lz4w.py): decoded in place while the sectors arrive, a few hundred bytes between
   deadline checks; state kept between frames (one job at a time) */
static u8 *l4o;                                  /* output position */
static const u8 *l4i, *l4z0, *l4end;             /* input position, stream start, end */
static u32 l4st, l4n, l4off, l4tok, l4k, l4s1, l4s2, l4w;   /* step, count left, match offset, token, sectors in,
                                                    sums, words summed */
enum { L4TOK, L4LIT, L4OFF, L4MAT, L4SUM1, L4DONE };

static void l4_start(volatile struct dj1 *J)
{
    l4o = (u8 *)J->a; l4z0 = (const u8 *)(J->a + J->rs - J->zn * 2048); l4i = l4z0; l4end = l4z0 + J->zsize;
    l4st = L4TOK; l4k = 0; l4s1 = 0; l4s2 = 0; l4w = 0;
}

struct __attribute__((packed)) uw { u32 v; };   /* an unaligned word: lwl / lwr, swl / swr */
static u8 *cpf(u8 *o, const u8 *i, u32 m)        /* forward copy, a word at a time: safe in place (o <= i) and for a
                                                    match whose offset is >= 4 (the word read is already written) */
{
    while (m >= 4) { ((struct uw *)o)->v = ((const struct uw *)i)->v; o += 4; i += 4; m -= 4; }
    while (m--) *o++ = *i++;
    return o;
}

static int l4_run(volatile struct dj1 *J)       /* 1: decoded and summed, 0: more later (input or time) */
{
    /* the state in locals (a store through a byte pointer may alias any global: with globals the compiler reloads
       them after every byte); the deadline is checked about every 512 bytes written */
    u8 *o = l4o;
    const u8 *i = l4i, *end = l4end, *av;
    const volatile u32 *zw = (const volatile u32 *)l4z0;
    u32 st = l4st, n = l4n, off = l4off, tok = l4tok, k = l4k, zn = J->zn, sent = J->sent, lim = line_now, m, b, c = 0;
    int r = 0;
    while (k < zn && zw[(k << 9) + 511] != sent) k++;
    av = k >= zn ? end : (const u8 *)zw + (k << 11);
    while (st < L4SUM1) {
        if (c >= 512) {                          /* (about every 512 B: the sum of the finished words, the deadline) */
            const u32 *wp = (const u32 *)J->a + l4w, *we = (const u32 *)((u32)o & ~3u);
            u32 s1 = l4s1;
            while (wp < we) s1 += *wp++;
            l4s1 = s1; l4w = (u32)(wp - (const u32 *)J->a);
            c = 0;
            if (RC1 >= lim) goto out;
        }
        if (st == L4TOK) {                       /* token + literal length */
            const u8 *q = i;
            if (q + 1 > av) goto more;
            tok = *q++; n = tok >> 4;
            if (n == 15) do { if (q >= av) goto more; b = *q++; n += b; } while (b == 255);
            i = q; st = L4LIT;
        }
        if (st == L4LIT) {                       /* literals (o <= i: a forward copy in place is safe) */
            m = n > 512 ? 512 : n;
            if ((u32)(av - i) < m) m = (u32)(av - i);
            n -= m; c += m + 16;
            o = cpf(o, i, m); i += m;
            if (n) { if (i >= av) goto more; continue; }
            if (i >= end) { st = L4SUM1; break; }   /* the last sequence ends with its literals */
            st = L4OFF;
        }
        if (st == L4OFF) {                       /* match offset + length */
            const u8 *q = i;
            if (q + 2 > av) goto more;
            off = q[0] | q[1] << 8; q += 2;
            n = tok & 15;
            if (n == 15) do { if (q >= av) goto more; b = *q++; n += b; } while (b == 255);
            n += 4; i = q; st = L4MAT;
        }
        if (st == L4MAT) {                       /* the match (overlapping: byte by byte) */
            const u8 *src = o - off;
            m = n > 512 ? 512 : n;
            n -= m; c += m;
            if (off >= 4) o = cpf(o, src, m);
            else while (m--) *o++ = *src++;
            if (!n) st = L4TOK;
        }
        continue;
    more:                                        /* input: the sectors that arrived meanwhile */
        while (k < zn && zw[(k << 9) + 511] != sent) k++;
        av = k >= zn ? end : (const u8 *)zw + (k << 11);
        if (st == L4TOK ? i + 1 > av : st == L4LIT ? i >= av : i + 2 > av) goto out;
    }
    if (st == L4SUM1) {                          /* size; the rest of the file's word sum (rc.c rsum); the arena's
                                                    (r8sum: seed + the words of the file's size, without a partial last
                                                    word) follows from it */
        u32 raw = J->raw, nw = (raw + 3) / 4, s1 = l4s1, w = l4w;
        const u32 *a = (const u32 *)J->a;
        if ((u32)(o - (u8 *)J->a) != raw) { st = L4DONE; l4w = 0; r = 1; goto out; }
        for (m = raw; m & 3; m++) ((u8 *)J->a)[m] = 0;
        for (; w < nw; w++) s1 += a[w];
        for (m = nw * 4; m < ((raw + 2047) & ~2047u); m++) ((u8 *)J->a)[m] = 0;   /* the sector padding */
        l4s1 = s1; l4w = nw;
        l4s2 = 0x5a17u + s1 - ((sel8d.c8[J->c][4] & 3) ? a[nw - 1] : 0);
        st = L4DONE; r = 1;
    } else if (st == L4DONE) r = 1;
out:
    l4o = o; l4i = i; l4st = st; l4n = n; l4off = off; l4tok = tok; l4k = k;
    return r;
}

static void dj_dec_tick(void)                    /* the decoder: the job whose read began, one at a time */
{
    u32 i;
    if (djq < 0) {
        for (i = 0; i < DJS->n; i++)
            if (DJS->j[i].st == 2 || DJS->j[i].st == 3) { djq = (int)i; l4_start(&DJS->j[i]); break; }
        if (djq < 0) return;
    }
    {
        volatile struct dj1 *J = &DJS->j[djq];
        if (J->st == 5) { djq = -1; return; }    /* its read failed: the gate reads the R8 file */
        if (!l4_run(J)) return;
        if (l4st == L4DONE && l4s1 == J->rsum && l4w) dj_register(J, l4s2);
        else { J->st = 5; DJS->errors++; }
        DJS->dbg[3] = (u32)(l4o - (u8 *)J->a);
        djq = -1;
    }
}

static int dj_all_in(void)                       /* every job decoded (or failed) */
{
    u32 i;
    for (i = 0; i < DJS->n; i++) if (DJS->j[i].st != 4 && DJS->j[i].st != 5) return 0;
    return 1;
}

static void dj_frame(void)                       /* scene 8, every frame */
{
    u8 res[8];
    if (DJS->magic != DJ_MAGIC || !DJS->state || DJS->state == 5) return;
    if (DJS->state == 1) {                       /* queued: wait for the intro's parked drive */
        if (sel8d.d_flags & 2) return;           /* (dev: the gate does everything) */
        if (PHASE < 2 || PHASE >= 8) return;
        if (XAS(0x14) != 2 || XAS(0x18) != 2 || ASYNC > 0 || ABUSY || ST->cdst) return;
        if (CdSync(1, res) != 2 || (CDSTAT & 0xe0)) return;
        DJS->mode = CdMode_(); DJS->loc = XALOC; DJS->seekcmd = 0x16; DJS->phase0 = PHASE;
        DJS->state = 2; dj_step = 0;
        if (!dj_read_next()) dj_restore();
    }
    dj_poll();
    line_now = sel8d.d_line;                     /* (no sector interrupt can land near the deadline once every read is
                                                    in: 70 lines more, to line 245 of 263.  With 35 a record was not
                                                    decoded at the end of an intro with little idle time, and the gate
                                                    held the fight's first frame for up to 8 frames) */
    if (DJS->state >= 3) line_now += 70;
    dj_dec_tick(); dj_dec_tick();

    if (DJS->state == 4 && dj_all_in()) { DJS->state = 5; DJS->t_done = VCOUNT; }
}

void sel8_dgate(int why)                         /* everything left, synchronously (the game needs it now) */
{
    u32 t0 = VCOUNT, i, b = sel8d.inf_budget, l = line_now, spin;
    u8 res[8];
    if (DJS->magic != DJ_MAGIC || !DJS->state || DJS->state == 5 || dj_busy) return;
    dj_busy = 1;
    DJS->gate++;
    DJS->gate_vc = why;
    if (DJS->state == 1) {                       /* never started: the drive as the game left it, then the reads */
        for (spin = 0; spin < 5000000u && (ASYNC > 0 || ABUSY); spin++) ;
        CdSync(0, res);
        DJS->mode = CdMode_(); DJS->loc = (XAS(0x14) == 2 && XAS(0x18) == 2) ? XALOC : 0; DJS->seekcmd = 0x16;
        DJS->phase0 = PHASE | 0x100;
        DJS->state = 2; dj_step = 0;
        if (!dj_read_next()) dj_restore();
    }
    while (DJS->state == 2 || DJS->state == 3) {  /* reads, then the drive back */
        u32 v = VCOUNT;
        cd_poll();
        dj_poll();
        for (spin = 0; spin < 2000000u && VCOUNT == v; spin++) ;   /* (vblank interrupts keep running) */
        if (VCOUNT - t0 > 1800) { DJS->errors++; break; }
    }
    if (DJS->state == 2 || DJS->state == 3) {    /* (cannot happen) drive stuck: stop it, every job to the fallback */
        cd_abort(); DJS->state = 4;
    }
    line_now = 0x10000;
    for (spin = 0; spin < 8; spin++) {           /* decode what is left at full speed (every job's read is in) */
        dj_dec_tick();
        if (!dj_all_in() && djq < 0) {           /* (a job not started: dj_dec_tick picks it next) */
            for (i = 0; i < DJS->n; i++) if (DJS->j[i].st == 2 || DJS->j[i].st == 3) break;
            if (i == DJS->n) break;
        }
        if (dj_all_in()) break;
    }
    line_now = l;
    (void)b;
    for (i = 0; i < DJS->n; i++)
        if (DJS->j[i].st != 4) dj_fallback(&DJS->j[i]);
    DJS->state = 5; DJS->t_done = VCOUNT;
    DJS->gate_t = VCOUNT - t0; DJS->gated++;
    dj_busy = 0;
}

/* ---- scheduling ---- */
static void job_done(int ok)
{
    int j = ST->cdjob;
    ST->cdjob = JOB_NONE;
    if (j == JOB_DJ || j == JOB_DJPARK) { dj_job_done(j, ok); return; }
    if (j == JOB_HEAD) {
        if (ok) { ST->head_sum = wsum((const u32 *)SEL8_HEAD, SEL8_HEADN * 2048); ST->head_ok = 1; }
        if (ok && !com_in() && (sel8d.flags & 0x20)) {   /* COMMON.SN8 next, then back where the drive rested */
            cd_read(JOB_COM, sel8d.com_lba, (sel8d.com_size + 2047) >> 11, S8COM);
            if (ST->cdst) ST->cdjob = JOB_COM;
        }
    } else if (j == JOB_COM) {
        if (ok) com_done();
    } else if (j == JOB_MUSIC) {
        if (ok) ST->fetched += ST->cd_n;
    } else if (j == JOB_BLK || j == JOB_Z) {
        pick_job_done(j, ok);
    }
}

static void music_refill(int force)              /* next read of the stream into the RAM ring (when it is down to a
                                                    quarter, or force: whenever it has room for 32 sectors); fills it */
{
    u32 have, t, n, slot;
    if (sel8d.flags & 0x400) return;             /* (dev: bisect) */
    while (ST->fetched % sel8d.mus_nsect < SEL8_HEADN && ST->fetched - ST->uploaded < ST->ring_n) ST->fetched++;   /* head: no read */
    have = ST->fetched - ST->uploaded;
    if (force ? have + 32 > ST->ring_n : have > ST->ring_n / 4) return;
    t = ST->fetched % sel8d.mus_nsect;
    n = ST->ring_n - have;
    slot = ST->fetched % ST->ring_n;
    if (n > ST->ring_n - slot) n = ST->ring_n - slot;            /* contiguous in the ring */
    if (n > sel8d.mus_nsect - t) n = sel8d.mus_nsect - t;        /* up to the track's end */
    if (ST->fetched == SEL8_HEADN && n > 24) n = 24;              /* the first: small, the head runs out in 1.5 s */
    if (!n) return;
    cd_read(JOB_MUSIC, sel8d.mus_lba + t, n, ST->ring_lo + slot * 2048);
}

static void park(void)                           /* idle drive: where the stock XA stream would be reading now */
{
    u32 span = sel8d.xa1 - sel8d.xa0, e = VCOUNT - ST->t_cmd, tgt;
    static u8 loc[4];
    if (!(sel8d.flags & 2) || !span) return;
    e = e > 10 ? (e - 10) * 2507u / 1000u : 0;   /* 150 sectors/s from the stock onset */
    tgt = sel8d.xa0 + e % span;
    if (ST->park_lba && (tgt > ST->park_lba ? tgt - ST->park_lba : ST->park_lba - tgt) < 300) return;
    CdIntToPos((int)tgt, loc);
    if (!CdControlF(2, loc)) return;             /* CdlSetloc; CdlSeekL next frame */
    ST->cdst = 2; ST->cdjob = JOB_PARK; ST->park_lba = tgt; ST->seeks++;
}

static u32 buffered_frames(void)                /* music in RAM + SPU ahead of the voices, in vblanks */
{
    u32 p = played();
    if (!ST->mstate) return 0xffff;
    return ST->fetched > p ? (ST->fetched - p) * 284u / 100u : 0;
}

static int can_read(u32 n)                       /* a pick read of n sectors may start now */
{
    u32 need = n * 60u / 150u + 60u;             /* its frames: read + one long seek */
    if (ST->vs) {                                /* VS screen: once the stage is in (the load scene's first RD waits
                                                    for a read still running: sel8_rd) */
        u32 used = ST->vs_idle ? VCOUNT - ST->vs_idle : 0;
        return (sel8d.flags & 64) && ST->vs_idle && used + n * 60u / 150u + 40 <= 88;   /* (flag 64, off: a read
                                                    still running at the load scene's first RD left the game hung) */
    }
    if (!ST->mstate) return 1;
    return buffered_frames() > need + 40;
}

static void schedule(void)
{
    u8 sc = SCENE;
    if (ST->cdst || !sel8d.on) return;
    if (game_cd_busy()) { ST->game_cd++; ST->quiet = 0; if (ST->vs) ST->vs_idle = 0; return; }
    ST->quiet++;
    if (ST->ret_lba && ST->head_ok) {            /* after the head read: back where the drive rested */
        static u8 loc[4];
        CdIntToPos((int)ST->ret_lba, loc);
        if (CdControlF(2, loc)) { ST->cdst = 2; ST->cdjob = JOB_PARK; ST->seeks++; }
        ST->ret_lba = 0;
        return;
    }
    if (!ST->head_ok || ((sel8d.flags & 0x20) && !com_in() && sc != 8 && sc != 4)) {
                                                 /* the music head, once per boot, then COMMON.SN8, while the drive
                                                    idles outside a battle (menus) */
        if (sc != 8 && sc != 4 && ST->quiet >= 120 && (sel8d.flags & 1)) {
            rd_hook();                           /* where the drive rests first (CdlGetlocP): it goes back there after */
            if (CdControlF(0x11, 0)) { ST->cdst = 4; ST->cdjob = ST->head_ok ? JOB_COM : JOB_HEAD; }
        }
        if (sc != 4) return;
    }
    if (sc != 4) return;
    if (ST->vs && !ST->vs_idle) ST->vs_idle = VCOUNT;
    if (ST->mstate) {                            /* the music first only when it runs low: a character's block and its
                                                    deflated R8 are read back to back (no seek between) */
        music_refill(0);
        if (ST->cdst) return;
    }
    if (!ST->mstate) return;                     /* picks only while our music plays: before it (the scene's own reads,
                                                    XACMD) a seek of ours would delay the game; without it the drive
                                                    streams the stock XA */
    if (sel8d.flags & 12) {
        if (pick_next()) { ST->idle = 0; return; }
        if (ST->cdst) return;
    }
    if (ST->mstate) {                            /* nothing to pick: top the music up, then park (after a while) */
        music_refill(1);
        if (ST->cdst) return;
        if (++ST->idle >= 60) park();
    }
}

static void sets(void)                          /* TAG OFF has R8 files of its own, with every arcade frame (mkap8.py FR8S):
                                                   the words of a character's two files change places */
{
    u32 *a = (u32 *)SEL8_SETS, *b, k, t;
    if (*a == TAGOFF) return;
    *a++ = TAGOFF;
    for (b = sel8d.c8[1]; b < sel8d.c8[0x17]; b++)
        for (k = 1; k < 8; k++) { t = *a; *a++ = *++b; *b = t; }
}

static void scene_change(u32 from, u32 to)
{
    u32 k;
    if (to == 4) {
        sets();
        ST->vs = 0; ST->vs_idle = 0;
        ST->done = ST->failed = 0;
        for (k = 0; k < 4; k++) { ST->hov[k] = 0; ST->hovt[k] = 0; }   /* (hover dwell: from this select on) */
        ST->want = pair = 0;
        jobs_reset();
        rd_hook();
        if (ST->head_ok && wsum((const u32 *)SEL8_HEAD, SEL8_HEADN * 2048) != ST->head_sum) ST->head_ok = 0;
        ST->park_lba = 0;
    } else {
        if (from == 8 && to != 8) sel8_dgate(4); /* (leaving the battle before the fight phase: complete them) */
        if (ST->mstate) music_stop();
        if (to != 8) { cd_abort(); jobs_reset(); }   /* (into the battle: RD waits for our read, sel8_finish decodes) */
        ST->vs = 0;
    }
}

void sel8_vsync(void)
{
    u32 vc = VCOUNT;
    sel8_vsync1();
    if (VCOUNT != vc) {                          /* (frames this hook ran over a vblank: battle scene, VS screen) */
        if (SCENE == 8) { DJS->dbg[7]++; DJS->dbg[5] = vc | DJS->state << 24 | (l4st & 15) << 28; }
        else if (SCENE == 4 && ST->vs) DJS->dbg[6]++;
    }
}

void sel8_vsync1(void)
{
    u32 vc = VCOUNT;
    if (ST->magic != SEL8S_MAGIC) return;
    if (vc == ST->lastvc) return;
    ST->lastvc = vc;
    ST->frames++;
    if (SCENE != ST->scene) { scene_change(ST->scene, SCENE); ST->scene = SCENE; }
    cd_poll();
    music_frame();
    if (SCENE == 4 && (sel8d.flags & 12)) picks_frame();
    schedule();
    if (SCENE == 4) {
        line_now = ST->vs ? sel8d.vs_line : sel8d.inf_line;   /* (the VS screen: the frame has more room) */
        sums_frame(0); dec_tick(); inf_slice(); dec_tick();
    }
    if (SCENE == 8) dj_frame();
}

int sel8_xacmd(int cmd, int trk)
{
    ST->xa_calls++;
    if (ST->magic != SEL8S_MAGIC) return 0;
    if (SCENE == 8) { DJS->dbg[4] = (u32)cmd | (u32)trk << 8 | (u32)PHASE << 16 | (u32)DJS->state << 24; DJS->dbg[2]++; }
    if (SCENE == 8 && DJS->magic == DJ_MAGIC && DJS->state && DJS->state != 5) {
        if (DJS->state >= 2 || cmd != 2) sel8_dgate(2);   /* (command 2 = the intro's park: the one waited for) */
    }
    if (cmd == 1 && trk == 2 && SCENE == 4 && (sel8d.flags & 1) && ST->head_ok && sel8d.mus_nsect) {
        cd_abort();
        music_want();
        XAS(0x14) = 1; XAS(0x1a) = 2; XAS(0x18) = 0;
        return 1;
    }
    if (ST->mstate) music_stop();
    cd_abort();
    return 0;
}

void sel8_rd(int idx, void *dst)
{
    (void)idx; (void)dst;
    if (ST->magic != SEL8S_MAGIC) return;
    ST->rd_calls++; ST->last_rd = VCOUNT; ST->quiet = 0;
    if (SCENE == 4) {                            /* the confirm's stage read (or the select's own files): at once */
        int conf = ST->mstate != 0;
        u32 t0 = VCOUNT;                         /* (the hold counts from here: an abort of our read is part of it) */
        if (conf) { music_stop(); ST->vs = 1; ST->vs_idle = 0; }   /* the confirm: the VS screen follows */
        cd_abort();
        if (conf) {                              /* stock RD stops the XA stream here: a blocking pause that holds the
                                                    game for a few frames; the same hold, so the VS screen keeps its
                                                    frames */
            while (VCOUNT - t0 < sel8d.stall) ;
        }
        return;
    }
    if (SCENE == 8 && DJS->magic == DJ_MAGIC && (DJS->state == 2 || DJS->state == 3) && !dj_busy) sel8_dgate(3);
    if (ST->mstate) music_stop();
    if (ST->cdst == 1 && ST->cdjob < JOB_DJ) {   /* the load scene: let our read finish (it is worth more than its
                                                    time), then the game's */
        u32 t0 = VCOUNT, spin = 0;
        ST->rd_waits++;
        while (rd_left) {                        /* bounded: no vblank for long (interrupts off) or 3 s -> cut it */
            if (VCOUNT == t0 ? ++spin > 3000000u : VCOUNT - t0 > 180) break;
        }
        if (rd_left) { cd_abort(); ST->dbg[15]++; return; }
        rd_stop();
        ST->cdst = 0;
        ST->sectors += ST->cd_n;
        job_done(1);
    } else if (ST->cdst) {
        ST->cdst = 0; ST->cdjob = JOB_NONE;
    }
}

void sel8_finish(int drop)                       /* the module, before it places this battle's R8 records: decode
                                                    every record the select read completely, at full speed
                                                    (drop: the battle takes the stock files, no record) */
{
    u32 b = sel8d.inf_budget, l = line_now;
    ST->fin_calls++;
    sel8d.inf_budget = 0x100000; line_now = 0x10000;
    sums_frame(1);
    while (!drop) {
        dec_tick();
        if (ST->inf_on != 1) break;
        while (ST->inf_on == 1) inf_slice();
    }
    sel8d.inf_budget = b; line_now = l;
    jobs_reset();
}

#ifdef RAM8OPT
/* ---- EX OPTIONS 8MB MODE ON / OFF (mkap8.py --ram8opt) ----
   sel8_menu: called by the 8 MB menu routine (mkap8.fr8_menu) at every main-menu frame.  The rows of EX OPTIONS are copied
   up here with one more at the end; the two bytes of our rows and the byte the memory card keeps (M8CARD: bit 0 ARCADE
   FRAMES OFF, bit 1 8MB MODE OFF) follow each other.  OFF puts every EXE word of the 8 MB path back to what the disc's
   2 MB game has: from the next select screen on nothing above 2 MB is used.  ON: the words again, a fresh engine. */
#define M8CARD   (*(volatile u8 *)0x807dff40u)
#define M8W2     ((const volatile u32 *)0x807dff44u)  /* the 2 MB disc's blob size, word 0x8001412c, blob position (dual8.py DUAL) */
                                                      /* 0x807dff50: sel8_menu, for the menu routine (sel8_boot) */
#define BLOBSZ   (*(volatile u32 *)0x8001b4d8u)
#define BLOBMSF  (*(volatile u32 *)0x8001b4d4u)
#define BLOBW    (*(volatile u32 *)0x8001412cu)
extern u32 s8_img_end[], s8_bss_end[];
#define DATA8    __attribute__((section(".data")))
static u8 m8af DATA8 = 0, m8md DATA8 = 0, m8last DATA8 = 0, m8off DATA8 = 0;
#ifdef M8CNT1
#define AF2      (*(volatile u8 *)0x80011769u)       /* the 2 MB game's ARCADE FRAMES byte (1 = OFF): follows our row */
static u8 m8last2 DATA8 = 0;
#endif
static u32 m8blob[3] DATA8 = { 1, 0, 0 };             /* the 8 MB blob's size, position, word */
static u32 m8rows[6 * 10] __attribute__((section(".hole,\"aw\",@nobits#")));

static void m8_put(u32 at, u32 stub, u32 w0, u32 w1)
{
    volatile u32 *p = (volatile u32 *)at;
    if (p[0] == stub) { p[0] = w0; p[1] = w1; }
}

static void m8_out(void)
{
    static const u32 play[9] = { M8PLAY };
    volatile u32 *w = (volatile u32 *)0x80086fc8u;
    u32 k;
    if (ST->mstate) music_stop();
    cd_abort();
    jobs_reset();
    m8_put((u32)VSYNC_AT, jw(vs_stub), 0x3c028002u, LO(0x8c420000u, 0x8001d0dcu));
    m8_put((u32)XACMD_AT, jw(xa_stub), 0x3c028008u, LO(0x84420000u, 0x8007b71au));
    m8_put((u32)RQ_AT, jw(rq_stub), 0x27bdffe8u, 0x24040001u);
    m8_put((u32)TK_AT, jw(tk_stub), 0x3c028008u, LO(0x84420000u, 0x8007b71au));
    if (RD_AT[0] != M8RD0) { RD_AT[0] = M8RD0; RD_AT[1] = M8RD1; }
    PH8_AT[0] = PH8_FN;
    ANNC[0] = 0x2c42000du; VWAIT[0] = 0x28420017u;
    for (k = 0; k < 10; k++)
        if (sel8d.stg[k][1] && ((volatile u32 *)0x800255e4u)[2 * k] == sel8d.stg[k][1])
            ((volatile u32 *)0x800255e4u)[2 * k] = sel8d.stg[k][0];
    if (w[0] == 0x02202021u) for (k = 0; k < 9; k++) w[k] = play[k] ^ 0x5ec7a11du;         /* s8/snd8.inc s8_hooks */
    w = (volatile u32 *)0x8001bc88u;
    if (w[0] != 0x27bdffe8u) { w[0] = 0x27bdffe8u; w[1] = 0xafb00010u; }
    *(volatile u32 *)0x80022f54u = 0x0c005c98u;
    m8blob[0] = BLOBSZ; m8blob[1] = BLOBMSF; m8blob[2] = BLOBW;
    BLOBSZ = M8W2[0]; BLOBMSF = M8W2[2]; BLOBW = M8W2[1];
}

static void m8_in(void)
{
    u32 *p;
    BLOBSZ = m8blob[0]; BLOBMSF = m8blob[1]; BLOBW = m8blob[2];
    for (p = s8_img_end; p < s8_bss_end; p++) *p = 0;
    sel8_boot();
}

void sel8_menu(void)
{
    volatile u32 *a = (volatile u32 *)M8LA1, *b = (volatile u32 *)M8LA2;    /* lui / addiu v0, ROWS and s1, ROWS */
    u32 hi = ((u32)m8rows + 0x8000) >> 16, lo = (u32)m8rows & 0xffff, k, n, card = M8CARD & 3;
#ifdef M8CNT1
    if (card != m8last || AF2 != m8last2) { m8af = (card & 1) | AF2; m8md = card >> 1; }    /* a memory card was loaded */
    m8last2 = AF2 = m8af;
#else
    if (card != m8last) { m8af = card & 1; m8md = card >> 1; }              /* a memory card was loaded */
#endif
    m8last = M8CARD = m8af | m8md << 1;
    if (a[1] != (0x24420000u | lo)) {           /* the menu overlay was read again: its own table */
        n = *(volatile u8 *)M8NR;
#ifdef M8CNT1
        n--;                                    /* the 2 MB ARCADE FRAMES row, last, listed with TAG OFF only */
        ((volatile u32 *)M8CNT1)[0] = ((volatile u32 *)M8CNT1)[1] = ((volatile u32 *)M8CNT2)[0] = ((volatile u32 *)M8CNT2)[1] = 0;
#endif
        for (k = 0; k < 6 * n; k++) m8rows[k] = ((const u32 *)M8ROWS)[k];
        for (k = 0; k < 6 * n; k += 6) if (m8rows[k] == 0x807dff40u) m8rows[k] = (u32)&m8af;
        k = 6 * n;
        m8rows[k] = (u32)&m8md; m8rows[k + 1] = 2; m8rows[k + 2] = (u32)"8MB MODE";
        m8rows[k + 3] = (u32)"ON"; m8rows[k + 4] = (u32)"OFF"; m8rows[k + 5] = 0;
        a[0] = 0x3c020000u | hi; a[1] = 0x24420000u | lo;
        b[0] = 0x3c110000u | hi; b[1] = 0x26310000u | lo;
        *(volatile u8 *)M8NR = n + 1;
        flush();
    }
    if (m8md != m8off) {
        m8off = m8md;
        if (m8off) m8_out(); else m8_in();
        flush();
    }
    *(volatile u8 *)M8TXT = m8off ? 0 : ' ';    /* "... 8MB" */
    *(volatile u8 *)0x800858cbu = m8off;        /* INTRO: STOCK with 8 MB, the 2 MB game's power-on SIMPLE with OFF */
}
#endif
