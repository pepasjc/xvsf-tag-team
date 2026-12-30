/* XvSF VS jingle from SPU RAM, --vscut (docs/JINGLE.md).  In the SELECT.BIN copy's tail (tools/jingle/xvjg.py).
 *
 * The select's VS sequence (overlay 0x8009c7d0) plays the jingle with jal 0x8004d720 (stop the music, XA command 7,
 * track 0x28) at 0x8009cde4, waits 30 frames (state A, timer +0x10), shows the VS screen for 0x90 frames (state B),
 * then the fade and scene 8: the battle loader.  jg_cmd replaces that call; jg_tick the two timer reads.
 *   jg_cmd: POPS -> the stock call.  Else the music stops as stock, the SPU copy of the jingle (DMY.DAT, JG_NSEC
 *     sectors) is streamed to JG_SPU (jgspu.h jg_stream: nothing is drawn while the CD DMA runs) and keyed on JG_KON
 *     vblanks after the call: the frame the stock XA's first kept sample would be heard.
 *   jg_tick: 0 while ours plays (both waits end at once: the loader starts right away); else the stock timer. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef short s16;
#define CDCONTROL   ((int (*)(int, u8 *, u8 *))0x800128f0u)
#define CDSYNC      ((int (*)(int, u8 *))0x80012880u)
#define CDREAD      ((int (*)(int, u8 *, int))0x800156a0u)
#define CDREADSYNC  ((int (*)(int, u8 *))0x800157a4u)
#define VSYNC       ((int (*)(int))0x80011960u)
#define SPUADDR     ((void (*)(u32))0x800116c8u)
#define SPUWRITE    ((void (*)(void *, u32))0x80011668u)
#define SPUWAIT     ((int (*)(int))0x80011720u)
#define XACALL      ((void (*)(int))0x8004d720u)
#define XASTOP      ((void (*)(void))0x8004f1c8u)
#define XAMODE      ((void (*)(int))0x8004f1b8u)
#define JG_CDCONTROL CDCONTROL
#define JG_CDSYNC   CDSYNC
#define JG_CDREAD   CDREAD
#define JG_CDREADSYNC CDREADSYNC
#define JG_VCOUNT() VSYNC(-1)
#define JG_SPUPUT(a, s, n) (SPUADDR(a), SPUWRITE((void *)(s), (n)), SPUWAIT(1))
#include "jgspu.h"

static volatile u8 ours __attribute__((section(".data"))) = 0;     /* .data: the select heap starts right after the copy */

#ifdef JG_BG
/* --vsbg (the 8 MB recipe): the VS sequence and its timers stay stock; the jingle plays from SPU RAM so that the 8 MB
 * module (tools/ap8/ap8mod.c VSBG) can read the battle's files during the VS animation.  The module reads the jingle's
 * SPU copy first, to jbuf (its sector callback, no CD DMA); jg_tick uploads each sector that is in and keys the voices
 * on at the stock XA's start frame.  No 8 MB module (2 MB machine, module not valid), POPS, or the module declines:
 * the stock XA call. */
#define MOD         0x80200000u
#undef CDCONTROLF
#define VSSTART     ((u32 (*)(u32, u32, u32))(MOD + 0x20))      /* ap8mod.c vs_start: the plan */
#ifdef JG_STREAM
#define vs_tick     ((u32 (*)(u32, int, int, int))(MOD + 0x28))         /* stream.h sm_tick */
#endif
#define VSBG_READER
#include "vsbg.h"                               /* tools/ap8: the shared table, the reader, vs_jtick */

static int bg_ok(void)                          /* (no word sum here: it would delay the stock call; the module was
                                                   checked and used by this select screen's sprite load, mod_sel) */
{
    u32 t = *(volatile u8 *)(JG_BG + 13);       /* tl_dbg.title: 2 / 3 = 8 MB, module usable */
    return (t == 2 || t == 3) && *(const u32 *)STATEA == 0x39504158u;     /* state "XAP9" (--mcache module) */
}
#endif

#ifdef JG_PRE
/* --vspre (2 MB, docs/LOADTIME.md 12): as --vsbg, but the plan is here.  The battle's first files have compressed copies
 * (tools/rdzpatch.py); during the VS animation the reader (tools/ap8/vsbg.h) fetches the sound directory to its own place
 * DIRBUF (it holds the decoder) and the copies of PLFACE.TEX and this stage's STAGEn.BIN / VSn.SCR / AKE.PAC / SP_EFF2 /
 * SP_EFF0, SP_SOxx, the tag loader's directory sector, the stock SP_EFF1 copy and the team's code files to RAM that nobody
 * uses during the VS screen: 0x801c0000..LIMIT and PRE_LO2..PRE_HI2 (poke tests, docs/LOADTIME.md 12);
 * the battle's decoder (tools/snd/rdzx.c rz_staged) decodes them from there.  The jingle's SPU copy comes first, to
 * PRE_LO (0x801c0000, the 2 MB --vscut place); a file placed over its sectors waits until they are uploaded. */
#define VSP         ((struct vsp *)JG_PRE)
#define VSSTART     pre_start
#ifdef PRE_LO3
#define VS_FADE     16                          /* a last read may go on in the fade: the battle load's first file waits for it */
#else
#define VS_FADE     0                           /* the reader ends in the last VS tick: its callback lives in this copy,
                                                   which the battle load overwrites */
#endif
#define VS_PRE2MB
#ifdef PRE_LO3
#define VS_QUIET_AT(inb, t) 0                   /* the drive never pauses */
#define VS_BUSY(e, left) ((left) > VS_B - 4 && (e) - 0x80130001u < 0x20000u)     /* (e: the file's end) the splash's pictures
                                                   until they are in VRAM */
#define VS_SPU      PRE_LO3                     /* the samples' way to sound RAM */
#define VS_SPUN     ((PRE_HI3 - PRE_LO3) >> 11)
#endif
#ifdef JG_NOHOLD
#define VS_PAUSE1                               /* the select music still streams at the first tick: the reader pauses the drive */
#endif
#define CDFLUSH     ((void (*)(void))0x80013e38u)       /* libcd: forget the command that runs */
#define CDSTAT      (*(volatile u8 *)0x80022460u)       /* libcd: the last interrupt, 2: complete */
#define NPF         20                  /* PLFACE, sound directory, 8 stage files, 4 code files, 3 sample banks */
#define SEL_STAGE   (*(volatile u8 *)0x80042781u)
static void vs_spuoff(void);
#define VS_SPUOFF   vs_spuoff
#define VSBG_READER
u32 pre_start(u32 jlba, u32 jn, u32 t0);
#include "vsbg.h"
#ifdef PRE_LO3
#include "../snd/snd.h"
#define POSTOINT    ((int (*)(u8 *))0x80012e40u)
static u16 banks __attribute__((section(".data"))) = 0;
#endif

static void vs_spuoff(void)                     /* before the first samples: a finished effect's voice still runs on a silent */
{                                               /* loop there; off, as snddir.c voices_off does it (not the jingle's) */
    u32 k, n = 0;
    for (k = 0; k < 24; k++)
        if (k < JG_V0 || k >= JG_V0 + 2 * JG_NV) { JGV[k * 8 + 5] &= ~0x3fu; n |= 1u << k; }
    JGR[0x0c / 2] = n; JGR[0x0e / 2] = n >> 16;
}

struct pre { u32 kmsf, lba, size; };            /* msf byte 3 = the file's k; lba; bytes (whole sectors) */
#ifdef PRE_LO3
u8 pre_raw[12] __attribute__((section(".data"))) = { 1 };       /* sectors of every VSn.SCR (tools/jingle/xvjg.py) */
struct { u16 xs[4]; short code[12]; } pre_near __attribute__((section(".data"), aligned(4))) = { { 1 } };   /* copies next to
                                                   the stage's files: XS_MAIN's levels (sectors behind them), the characters'
                                                   code (sectors from pre_tab's) */
#endif
struct pre pre_tab[PRE_N] __attribute__((section(".data"))) = { { 1, 0, 0 } };   /* tools/jingle/xvjg.py fills it:
                                                   [0] PLFACE copy, [1] the sound directory (to DIRBUF), PRE_PER per
                                                   stage, then the 19 characters' code copies */
static u8 paused __attribute__((section(".data"))) = 0;        /* VS_PAUSE1: jg_cmd has sent the pause */
static u32 lo[4] __attribute__((section(".data"))) = { 0 }, hi[4] __attribute__((section(".data"))) = { 0 };
#ifdef PRE_LO3
static u32 ch[4] __attribute__((section(".data"))) = { 0 }, nc __attribute__((section(".data"))) = 0;
static void pre_add(struct vsp *v, const struct pre *e, int d)  /* a copy: to the first region with room */
{
    struct pf *q = &v->p[v->np];
    u32 j = 0;
    if (!e->size || v->np >= NPF) return;
    while (lo[j] + e->size > hi[j]) if (++j == 4) return;
    q->addr = lo[j]; lo[j] += e->size;
    q->msf = e->kmsf; q->lba = e->lba + d; q->size = e->size; q->sum = 0;
    v->np++;
}
#endif
u32 pre_start(u32 jlba, u32 jn, u32 t0)
{
    struct vsp *v = VSP;
    u32 sg = SEL_STAGE, jb = PRE_LO, i, shift = 0;
    v->magic = VS_MAGIC; v->st = VS_IDLE; v->np = v->rel = v->low = v->hits = v->ring = 0; v->cur = -1; v->plast = 0x7fffffff;
#ifdef PRE_LO3
    if (sg < PRE_NST && pre_tab[2 + sg * PRE_PER].size) {       /* the copies of these three before the stage's files: one run */
        shift = pre_tab[2 + sg * PRE_PER].lba - jlba - jn - (R(pre_tab[0].size) + R(pre_tab[1].size)) / 2048;
        jlba += shift;
    }
#endif
#ifdef PRE_LO3                                  /* the first region with room; the jingle's own last (it waits for the uploads) */
    lo[0] = PRE_DIRHI; hi[0] = 0x801fd000u;             /* above the sound directory, below what the loader clears */
    lo[1] = lo[0]; hi[1] = lo[0];
    lo[2] = PRE_LO2; hi[2] = PRE_HI2;
    lo[3] = jb; hi[3] = jb + jn * 2048;                 /* the jingle's sectors */
#else
    lo[0] = PRE_DIRHI; hi[0] = (u32)JG_PRE & ~2047u;    /* above the sound directory, below the table */
    lo[1] = jb + jn * 2048; hi[1] = PRE_DIR;            /* after the jingle's sectors, below the directory */
    lo[2] = jb; hi[2] = jb + jn * 2048;                 /* the jingle's sectors (waits for their uploads) */
    lo[3] = PRE_LO2; hi[3] = PRE_HI2;                   /* below (the select heap ends ~0x8017d900) */
#endif
#ifndef PRE_LO3
    u32 ch[4], nc;
#endif
    nc = 0;
    {                                   /* the team's characters in load order (tagload.c hook: mains, partners), no boss team */
        const s16 *ids = (const s16 *)0x800423b2u;
        int a, b, k;
        for (k = 0; k < 4; k++) {
            u32 c;
            a = (k & 1) << 1 | k >> 1;
            c = ((u32)ids[a] >> 1) & 0xff;
            if (ids[a] == 0x10) { nc = 0; break; }
            for (b = 0; b < (int)nc && ch[b] != c; b++) ;
            if (b == (int)nc && c < 19) ch[nc++] = c;
        }
    }
#ifdef PRE_LO3
    for (i = 0; i < 2 + PRE_PER; i++) {                         /* (the characters' code: pre_banks) */
#else
    for (i = 0; i < 2 + PRE_PER + nc; i++) {
#endif
        const struct pre *e = i < 2 ? &pre_tab[i] : i < 2 + PRE_PER ? (sg < PRE_NST ? &pre_tab[2 + sg * PRE_PER + i - 2] : 0)
                            : &pre_tab[2 + PRE_NST * PRE_PER + ch[i - 2 - PRE_PER]];
        struct pf *q;
        if (!e || !e->size || v->np >= NPF) continue;
        q = &v->p[v->np];
        if (i == 1) q->addr = PRE_DIR;                  /* the sound directory: its own place */
#ifdef PRE_LO3
        else if (i == 3) q->addr = PRE_SCR + pre_raw[sg] * 2048 - R(e->size);   /* VSn.SCR: where the load would read it */
#endif
        else {
            u32 b = 4, j;
#ifdef PRE_LO3
            for (j = 3; j < 4; j--)                 /* (as pre_add) */
                if (lo[j] + e->size <= hi[j]) b = j;
#else
            for (j = 0; j < 4; j++)                     /* best fit: the region with the least room that fits */
                if (lo[j] + e->size <= hi[j] && (b == 4 || hi[j] - lo[j] < hi[b] - lo[b])) b = j;
#endif
            if (b == 4) continue;
            q->addr = lo[b]; lo[b] += e->size;
        }
        q->msf = e->kmsf; q->lba = e->lba + (i < 2 ? shift : 0); q->size = e->size; q->sum = 0;
        v->np++;
    }
    {                                   /* the XA jingle stops: XASTOP 0x8004f1c8 without its waits (CD mix off, pause, idle) */
        volatile u8 *a = (volatile u8 *)0x80050868u;
        a[0] = a[1] = a[2] = a[3] = 0;
        ((int (*)(volatile u8 *))0x80012c98)(a);
#ifndef VS_PAUSE1                       /* (else jg_cmd has done all this) */
        CDCONTROLF(9, 0, 0);
#endif
        *(volatile s16 *)0x80053dc2u = 0; *(volatile u32 *)0x80053ee0u = 0; *(volatile u32 *)0x80053edcu = 0;
    }
    v->t0 = t0; v->jlba = jlba; v->jn = jn; v->jbuf = jb;
#ifdef VS_PAUSE1
    v->st = paused ? VS_PAUSEW : VS_MODE;
#else
    v->st = VS_MODE;
#endif
    return jb;
}

#ifdef PRE_LO3
/* The samples of the music bank and the first point character, after the files above: their VB files (k = 0xfb, addr = the
 * place in sound RAM: the bank loader's merged block, tools/snd/snddir.c) through PRE_LO3..PRE_HI3, as many sectors as come
 * in.  Nothing plays from there any more (docs/LOADTIME.md 21); the jingle's own range is left alone, and the last sector
 * of the block is always the bank loader's.  The level is the one snd_policy will pick on 2 MB, from the directory that is
 * in by now. */
static void pre_banks(struct vsp *v, struct pf *b);
static void pre_put(struct vsp *v, const struct pf *b)  /* (word by word: no memcpy here) */
{
    u32 *d = (u32 *)&v->p[v->np++];
    const u32 *s = (const u32 *)b;
    int i;
    for (i = 0; i < 5; i++) ((volatile u32 *)d)[i] = s[i];
}
static void pre_rest(struct vsp *v)                     /* once the sound directory is in: the music's samples, the mains' code, */
{                                                       /* the first main's samples, the partners' code */
    const struct pre *c = pre_tab + 2 + PRE_NST * PRE_PER;
    struct pf b[2];
    u32 i;
    b[0].size = b[1].size = 0;
    pre_banks(v, b);
    if (b[0].size) pre_put(v, &b[0]);
    for (i = 0; i < nc; i++) {
        if (i == 2 && b[1].size) pre_put(v, &b[1]);
        pre_add(v, c + ch[i], SEL_STAGE < PRE_NST ? pre_near.code[SEL_STAGE] : 0);
    }
}
static void pre_banks(struct vsp *v, struct pf *q)
{
    const struct sdir *d = DIR;
    const s16 *ids = IDS;
    const u32 *p = &d->nwords;
    u32 n = d->nwords, s = 0;
    s16 bk[5];
    int i, k;
    if (d->magic != MAGIC || n > 0x4000) return;
    while (n--) s += *p++;
    if (s != d->sum) return;
    for (k = 0; k < 4; k++) {
        bk[k + 1] = ids[k] >> 1;
        if (ids[k] == 0x10 || (u16)bk[k + 1] > 0x12) return;    /* a boss team: the battle reads its banks */
    }
    FLUSHCACHE();                                               /* the directory has just been read, with its code */
    ((void (*)(s16 *, s16 *))(DIRBUF + CODEOFF))(0, bk);        /* snd_policy: the levels to SND_LV */
    s = SAMPLES;
    for (k = 0; k < 2; k++, q++) {
        const struct xent *e;
        u8 loc[4];
        i = k ? bk[1] : XSB;
        e = &d->e[SND_LV[i]][i][1];
        n = k ? (e->size - 1) & ~2047u : R(e->size);                  /* (XS_MAIN is never the block's end) */
        if (s + n > JG_SPU) n = (JG_SPU - s) & ~2047u;
        if (!n) break;
        *(u32 *)loc = e->msf;
        q->msf = (e->msf & 0xffffffu) | 0xfb000000u;
        i = SND_LV[XSB];
        if (!k && SEL_STAGE < PRE_NST && i < 4) {
            const struct pre *f = &pre_tab[2 + (SEL_STAGE + 1) * PRE_PER - 1];      /* the stage's last file */
            q->lba = f->lba + (f->size >> 11) + pre_near.xs[i];
        } else q->lba = POSTOINT(loc) + 150;
        q->size = n; q->addr = s; q->sum = 0;
        s += e->size;
    }
}
#endif

static int bg_ok(void) { return 1; }            /* no 8 MB module needed */
#endif

void jg_cmd(int track)
{
    u8 loc[4], res[8];
    int t0;
#if defined(JG_BG) || defined(JG_PRE)
    ours = 0;
    if (track != 0x28 || jg_pops() || !bg_ok()) { XACALL(track); return; }
    jt0 = VSYNC(-1);
#ifdef JG_NOHOLD                                /* --nohold: without the stock start, whose seek (nothing is read there any more)
                                                   held the VS screen's first frame for ~24 vblanks; JG_KON is that much less */
    XAMODE(1);
    {                                           /* the select music is silent from here on */
        volatile u8 *a = (volatile u8 *)0x80050868u;
        a[0] = a[1] = a[2] = a[3] = 0;
        ((int (*)(volatile u8 *))0x80012c98)(a);
    }
#ifdef VS_PAUSE1                                /* the driver is idle and the drive pauses, not waited for: the reader's first
                                                   command follows when it stands (vsbg.h VS_MODE) */
    *(volatile s16 *)0x80053dc2u = 0; *(volatile u32 *)0x80053ee0u = 0; *(volatile u32 *)0x80053edcu = 0;
    *(volatile u32 *)0x80050964u = 0;           /* (nor does its tick carry out a command that is still open) */
    paused = 0;
    if (CDSYNC(1, res)) { paused = 1; CDCONTROLF(9, 0, 0); }
#endif
#else
    XACALL(track);                              /* the stock start, as it was: its blocking seek holds the VS screen's
                                                   first frame exactly as long as before (the XA's first 0.47 s are silence) */
#endif
    ours = 3;                                   /* the rest from the first tick on: nothing more in this frame */
    (void)loc; (void)res; (void)t0;
#else
    if (track != 0x28 || jg_pops()) { ours = 0; XACALL(track); return; }
    t0 = VSYNC(-1);
    XASTOP(); XAMODE(1);                        /* the stock call's first two steps: the select music stops */
    loc[0] = JG_LOC0; loc[1] = JG_LOC1; loc[2] = JG_LOC2; loc[3] = 0;
    jg_stream(loc, t0);
    ours = 1;
#endif
}

int jg_tick(u8 *s)
{
#if defined(JG_BG) || defined(JG_PRE)
#ifdef PRE_LO3
    if (ours == 3) banks = 0;
#endif
    if (ours >= 2) vs_jtick(&ours, *(u16 *)(s + 0x10));
#ifdef JG_XSEC                                  /* the doors' bang is in: the bank's header leads to the copy */
    if (ours == 2 && jup == JG_NSEC && *(volatile u16 *)JG_XVH == JG_XOLD && SPUWAIT(0)) *(volatile u16 *)JG_XVH = JG_XSPU >> 3;
#endif
#ifdef PRE_LO3
    if (ours == 2 && !banks && VSP->cur > 1) { banks = 1; pre_rest(VSP); }
#endif
    return *(u16 *)(s + 0x10);
#else
    return ours ? 0 : *(u16 *)(s + 0x10);
#endif
}
