/* MSHvSF VS jingle from SPU RAM, --vscut (docs/JINGLE.md).  In SEL.ARC (0x800dc800..0x800dd000, below the RANDOM
 * claim; 0x800bf200..0x800df200 is never read by the select: tools/mtap/mtap4.py), built by tools/jingle/mshjg.py.
 *
 * The select's VS sequences (overlay 0x800961xx for VERSUS, 0x80099bxx) play the jingle with jal 0x8007c084 (XA play,
 * track 0x2d), wait 30 / 15 frames (state A, timer +0xe), show the VS screen 0x90 frames (state B), then the fade and
 * the battle loader.  jg_cmd replaces that call, jg_tick the timer reads (XvSF: tools/jingle/xvjg.c, the same scheme). */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define CDCONTROL   ((int (*)(int, u8 *, u8 *))0x80014b34u)
#define CDSYNC      ((int (*)(int, u8 *))0x80014accu)
#define CDREAD      ((int (*)(int, void *, int))0x80016f78u)
#define CDREADSYNC  ((int (*)(int, u8 *))0x80017114u)
#define VCOUNT      (*(volatile u32 *)0x8001e364u)     /* libetc vblank counter */
#define SPUW        ((int (*)(u32, void *, u32))0x8007b1ecu)   /* SPU upload, waits */
#define XAPLAY      ((void (*)(int))0x8007c084u)
#define XASTOP      ((void (*)(void))0x8007c0e0u)
#define JG_CDCONTROL CDCONTROL
#define JG_CDSYNC   CDSYNC
#define JG_CDREAD   CDREAD
#define JG_CDREADSYNC CDREADSYNC
#define JG_VCOUNT() VCOUNT
#define JG_SPUPUT(a, s, n) SPUW((a), (void *)(s), (n))
#include "jgspu.h"

static volatile u8 ours __attribute__((section(".data"))) = 0;

#ifdef JG_BG
/* --vsbg (the 8 MB recipe, docs/JINGLE.md): the VS sequences and their timers stay stock; the jingle plays from SPU RAM
 * and the drive reads the battle's loader blob meanwhile, straight into the sprite decode arena: the battle's glue
 * (tools/tagload/glue.S blobld) finds it there, valid (word sum 0), and does not read it.  The reader is the XvSF one
 * (tools/ap8/vsbg.h): libcd's data-ready callback takes each sector by CPU (no CD DMA), a frame of the VS splash's set-up
 * stays free, every read ends before the VS sequence does.  The jingle's sectors go through WORK slots 2 / 3 (upper RAM,
 * rewritten at every 8 MB battle load).  No 8 MB (tl_dbg[15]), POPS: the stock XA call. */
#define CDREADYCB   ((void *(*)(void *))0x80014b20u)
#define CDCONTROLF  ((int (*)(int, u8 *, u8 *))0x80014c70u)
#define CDCONTROLB  ((int (*)(int, u8 *, u8 *))0x80014da4u)
#define VSYNC(x)    ((int)VCOUNT)
#define VSP         ((struct vsp *)JG_VSP)
#define CDFLUSH     ((void (*)(void))0x80016050u)       /* libcd: forget the command that runs */
#define CDSTAT      (*(volatile u8 *)0x8001e748u)       /* libcd: the last interrupt, 2: complete */
static u32 jg_sa __attribute__((section(".data"))) = 0;
#define SPUADDR(a)  (jg_sa = (a))
#define SPUWRITE(s, n) SPUW(jg_sa, (void *)(s), (n))
#define SPUWAIT(x)  1
#define VSSTART     msh_start
#define VS_QUIET_AT(inb, t) 0                       /* (no frame of the VS animation needs it; the jingle keys on at +19) */
static u32 msh_start(u32 jlba, u32 jn, u32 t0);
#define VSBG_READER
#include "vsbg.h"
#define BLOBENT     ((const u32 *)0x800136c8u)      /* tools/tagload/glue.S: MSF + size of the loader blob */
#define ARENA       0x80087e10u                     /* where glue.S reads it */

static u32 msh_start(u32 jlba, u32 jn, u32 t0)     /* the plan: the blob */
{
    struct vsp *v = VSP;
    u32 msf = BLOBENT[0], m = msf & 0xff, s = msf >> 8 & 0xff, f = msf >> 16 & 0xff;
    v->magic = VS_MAGIC; v->np = 0; v->cur = -1; v->plast = 0x7fffffff;
    if (BLOBENT[1]) {
        v->p[0].msf = msf; v->p[0].size = BLOBENT[1]; v->p[0].addr = ARENA;
        v->p[0].lba = (m - (m >> 4) * 6) * 4500 + (s - (s >> 4) * 6) * 75 + f - (f >> 4) * 6;
        v->np = 1;
    }
    v->t0 = t0; v->jlba = jlba; v->jn = jn; v->jbuf = JG_JBUF;
    v->st = VS_MODE;
    return JG_JBUF;
}
#endif

#ifdef JG_PRE
/* --vspre (2 MB, docs/LOADTIME.md 12): the VS sequences and timers stay stock, the jingle plays from SPU RAM and the
 * reader (tools/ap8/vsbg.h, VS_PRE2MB) fetches what the battle load reads first.  The jingle's first JG_HEADN sectors are
 * in SEL.ARC (its unread span), so it starts on time; the rest comes with one command from this stage's run on the disc:
 *   [rest of the jingle] [loader blob] [FACE.TEX copy] [BG*.ARC copy -> its in-place position]
 * and then, each with its own seek, characters' A0 files: the two partners' (their sprite files come in the fight intro,
 * --defer) and P1's main, with TAG MODE OFF the two mains.  The load takes them from there (rdz.c vs_take);
 * what is missing or overwritten (word sum) it reads itself.  The RAM is free during the VS screen (poke tests, fresh and
 * rematch): VS_BUSY has what the select's end still uses.  POPS: the stock XA call.
 * 8 MB (tl_dbg[15]; JG_UP8, docs/LOADTIME.md 25): the stage's run too, then, the first time of a boot, the 8 MB loader's two code
 * files behind it on the disc, and from there on the loader's own list of reads (tools/ap8/ap8.c ap8_vs), one call a tick.  The
 * run ends with the VS sequence at the latest.  With 8MB MODE OFF: the stock XA call. */
#define CDREADYCB   ((void *(*)(void *))0x80014b20u)
#define CDCONTROLF  ((int (*)(int, u8 *, u8 *))0x80014c70u)
#define CDCONTROLB  ((int (*)(int, u8 *, u8 *))0x80014da4u)
#define VSYNC(x)    ((int)VCOUNT)
#define VSP         ((struct vsp *)JG_VSP)
#define CDFLUSH     ((void (*)(void))0x80016050u)       /* libcd: forget the command that runs */
#define CDSTAT      (*(volatile u8 *)0x8001e748u)       /* libcd: the last interrupt, 2: complete */
static u32 jg_sa __attribute__((section(".data"))) = 0;
#define SPUADDR(a)  (jg_sa = (a))
#define SPUWRITE(s, n) SPUW(jg_sa, (void *)(s), (n))
#define SPUWAIT(x)  1
#define VSSTART     pre_start
#define VS_QUIET_AT(inb, t) 0
static u16 big __attribute__((section(".data"))) = 0;           /* 8 MB: 1 the run, 2 the loader's list */
#define VS_FADE     (big ? 0 : 60)                       /* a file read in the fade costs no more than in the load, which waits for it (vs_take) */
#define VS_LATE(v)  (!big && (v)->cur > 0)                  /* not in the fade: the blob (glue.S would read it at the same time) */
#define VS_CBEND                                    /* the callback ends it: little code in the blob */
#define VS_BUSY(a, left) ((a) > PRE_BUSY && (a) <= PRE_A1 && (left) > PRE_LEFT)
#define VS_PRE2MB
#define VS_GONE     (big == 2)                          /* the loader's list (big_tick) */
#define NPF         16
static u32 pre_start(u32 jlba, u32 jn, u32 t0);
static u16 fleft __attribute__((section(".data"))) = 0;         /* the fade after the timers runs ticks too (jg_fade) */
#define FADEN       28
#define VS_LEFT(inb, t) (fleft ? (int)fleft : ((inb) ? (int)(t) + 1 : (int)(t) + 2 + VS_B) + FADEN)
#define VSBG_READER
#include "vsbg.h"
#define SEL_STAGE   (*(volatile u8 *)0x80070aa1u)
#define TEAM        ((volatile u16 *)0x800707eau)   /* 2 x character: P1 main, partner, P2 main, partner */
#define TAGOFF      (*(volatile u8 *)0x800243cau)
#define BLOBENT     ((const u32 *)0x800136c8u)      /* tools/tagload/glue.S: MSF + size of the loader blob */
#define ARENA       0x80087e10u
struct pre { u32 msf, lba, size, addr; };           /* msf: the file's own position (the load asks for it), lba: read here */
struct prc { u32 msf, lba, size; };                 /* struct pre without a place */
/* mshjg.py: s[0] FACE.TEX, s[s] stage s's copy (lba: of the stage's run), then the characters' A0 files */
struct { struct pre s[PRE_N]; struct prc c[PRE_C]; } pre_tab __attribute__((section(".data"))) = { { { 1, 0, 0, 0 } } };

/* The closing screen's sound (id 0x87 of COMMON, 1.4 s, voices 13..15) starts ~15 frames before the load and rings on in
 * it, but here the load is fast: it keys voices 0..15 off (rdz.c) and may write over COMMON.  So the sound gets a copy of
 * its sample, right below the jingle, and voices of its own: 16..18, which no silence wait looks at.  The banks that reach
 * the copy are P2's, late in the load.  TAG MODE OFF: COMMON stays, no copy needed. */
#define PLAY        ((void (*)(int))0x8007b2ccu)
#define SPUREAD     ((void (*)(u32, void *, u32, u32))0x80085040u)     /* SPU (a + offset) -> RAM, waits */
#define BELL_ID     0x87
#define BELL_N      (JG_SPU - JG_BELL)
static u16 bell __attribute__((section(".data"))) = 0;                  /* its sample's address in COMMON / 8 */

static void bell_copy(void)
{
    const u8 *e = ((const u8 *const *)0x8007e220u)[BELL_ID];            /* its entry: sample offset / 8 at 4, bank at 17 */
    bell = 0;
    if (!e || e[17]) return;
    bell = (*(const u32 *)0x8007cd48u >> 3) + *(const u16 *)(e + 4);
    SPUREAD(bell << 3, (void *)JG_JBUF, 0, BELL_N);                     /* (the jingle's sectors come here later) */
    SPUW(JG_BELL, (void *)JG_JBUF, BELL_N);
}

void jg_bell(int id)
{
    u32 k, on = 0, rev = 0;
    PLAY(id);
    if (!bell) return;
    for (k = 13; k < 16; k++) {
        volatile u16 *s = JGV + k * 8, *d = s + 3 * 8;
        if (s[3] != bell) continue;                                     /* (another sound has this voice) */
        d[0] = s[0]; d[1] = s[1]; d[2] = s[2]; d[4] = s[4]; d[5] = s[5];
        d[3] = d[7] = TAGOFF ? bell : JG_BELL >> 3;
        s[0] = s[1] = 0;
        on |= 1u << (k - 13);
        rev |= (JGR[0x18 / 2] >> k & 1) << (k - 13);
    }
    JGR[0x12 / 2] &= ~on; JGR[0x16 / 2] &= ~on;                         /* FM, noise */
    JGR[0x1a / 2] = (JGR[0x1a / 2] & ~on) | rev;
    JGR[0x0a / 2] = on;
    JGR[0x0c / 2] = on << 13;
}

static struct pf *pre_put(struct vsp *v, const struct pre *e, u32 lba, u32 addr)
{
    struct pf *q = &v->p[v->np++];
    q->msf = e->msf; q->lba = lba; q->size = e->size; q->addr = addr; q->sum = 0;
    return q;
}

static u32 pre_char(int s)                          /* the file character of slot s; none: 0 (Apocalypse is never a partner) */
{
    u32 c = TEAM[s] >> 1;
    return c == 0x17 ? 2 : c == 0x18 ? 8 : c == 0x19 ? 7 : c < PRE_C ? c : 0;
}

#ifdef JG_UP8
#define TO8         ((int (*)(int))(JG_UP8 + 16))
static int up8_bad(void)                            /* the loader's word sum (tools/ap8/up8.S) */
{
    const u32 *w = (const u32 *)JG_UP8;
    u32 s = 1;
    do s += *w++; while (w != (const u32 *)(JG_UP8 + JG_UP8N));
    return s;
}

static void big_tick(void)
{
    if (big == 1) {
        if (VSP->st != VS_END) return;
        big = 0;
        if (up8_bad()) return;
        FLUSHCACHE();
        if (TO8(1)) big = 2;
    } else if (big) TO8(0);
}
#else
#define big_tick()  do { } while (0)
#endif

static u32 pre_start(u32 jlba, u32 jn, u32 t0)
{
    struct vsp *v = VSP;
    u32 sg = SEL_STAGE, b = R(BLOBENT[1]) >> 11, f = R(pre_tab.s[0].size) >> 11, lo, hi;
    int i, k, off = TAGOFF != 0;
    v->magic = VS_MAGIC; v->st = VS_IDLE; v->np = v->rel = v->low = v->hits = 0; v->cur = -1; v->plast = 0x7fffffff;
    v->ring = v->up = 0;                        /* (a battle leaves other data here) */
    v->t0 = t0; v->jbuf = JG_JBUF; v->jn = jn; v->jlba = jlba;
    if (!big) bell_copy();
#ifdef PRE_KEY0
    /* FACE.TEX goes over the last battle's sprite code (g2get image, tile cache), sector by sector in the interrupt, and the
     * VS screen still draws: that code is off before the first sector comes (as in the select after a boot) */
    *(volatile u32 *)PRE_KEY0 = 0;
#ifdef PRE_KEY1
    *(volatile u32 *)PRE_KEY1 = 0;
#endif
#endif
    if (sg >= 1 && sg < PRE_N && pre_tab.s[sg].size && BLOBENT[1]) {
        const struct pre *e = &pre_tab.s[sg];
        struct pre x;
        v->jlba = e->lba;
        x.msf = BLOBENT[0]; x.size = BLOBENT[1];
        pre_put(v, &x, e->lba + jn, JG_HEAD);       /* (the jingle's first sectors are in sound RAM by then) */
        pre_put(v, pre_tab.s, e->lba + jn + b, PRE_FACE);
        pre_put(v, e, e->lba + jn + b + f, e->addr);
#ifdef JG_UP8
        if (big) {
            if (up8_bad()) {
                lo = e->lba + jn + b + f + (e->size >> 11);
                x.size = JG_UP8N; pre_put(v, &x, lo, JG_UP8);
                x.size = JG_S8N; pre_put(v, &x, lo + (JG_UP8N >> 11), JG_S8);
            }
        } else {
#endif
        /* slot 3 has its own place, free from the start; slots 1 and 0 share the one behind the stage, from its end down
         * (the load's own reads go up).  TAG MODE OFF: slots 2 and 0 */
        lo = e->addr + e->size; hi = PRE_A1;
        for (i = 0; i < 3 - off; i++) {
            u32 s = i == 2 ? 0 : (i ? 1 : 3) - off, c = pre_char(s), n;
            for (k = 0; k < (int)s; k++)
                if ((!off || !(k & 1)) && pre_char(k) == c) c = 0;       /* shares the other slot's data */
            if (!c) continue;
            e = (const struct pre *)&pre_tab.c[c];
            n = R(e->size);
            if (!i) { if (n <= PRE_B1 - PRE_B0) pre_put(v, e, e->lba, PRE_B1 - n); }
            else if (hi - n >= lo) pre_put(v, e, e->lba, hi -= n);
        }
#ifdef JG_UP8
        }
#endif
    }
    v->st = VS_MODE;
    return JG_JBUF;
}

/* the last tick: the blob to its place, the decode arena, which the splash's set-up has used; glue.S finds it valid.
 * And the file of the slot that is loaded last (2 MB) to right below FACE.TEX, where the VS screen's own data was: the load
 * reads the other files up to its old place and would have to read it again */
static void pre_blob(void)
{
    struct vsp *v = VSP;
    struct pf *q = &v->p[3];
    u32 *e = (u32 *)PRE_B1, *t = (u32 *)PRE_FACE, a, b, c;
    const u32 *s = (const u32 *)JG_HEAD;
    u32 *d = (u32 *)ARENA, n = v->p[0].size >> 2;
    if (v->magic != VS_MAGIC || v->cur < 1 || !v->np || v->p[0].addr != JG_HEAD) return;
    while (n--) *d++ = *s++;
    if (v->cur < 4 || q->addr + R(q->size) != PRE_B1) return;
    do {
        e -= 4; t -= 4;
        n = e[3]; a = e[2]; b = e[1]; c = e[0];
        t[3] = n; t[2] = a; t[1] = b; t[0] = c;
    } while ((u32)e != q->addr);
    q->addr = (u32)t;
}
#endif

void jg_cmd(int track)
{
    u8 loc[4];
    u32 t0;
#if defined(JG_PRE)
    ours = 0;
    bell = 0;
    big = *(volatile u8 *)0x800136dfu;                                                              /* tl_dbg[15]: 8 MB */
#ifdef JG_UP8
    if (track != 0x2d || jg_pops() || (big && *(volatile u8 *)JG_OFF8)) { XAPLAY(track); return; }
#else
    if (track != 0x2d || jg_pops() || big) { XAPLAY(track); return; }
#endif
    jt0 = VCOUNT;
    XASTOP();
    ours = 3; fleft = 0;
    (void)loc; (void)t0;
    return;
#elif defined(JG_BG)
    ours = 0;
    if (track != 0x2d || jg_pops() || !*(volatile u8 *)0x800136dfu) { XAPLAY(track); return; }     /* tl_dbg[15]: 8 MB */
    jt0 = VCOUNT;
    XASTOP();                                   /* the select music stops (stock: the driver's stop before the play) */
    ours = 3;
    (void)loc; (void)t0;
    return;
#endif
    if (track != 0x2d || jg_pops()) { ours = 0; XAPLAY(track); return; }
    t0 = VCOUNT;
    XASTOP();                                   /* the select music stops (stock: the driver's stop before the play) */
    loc[0] = JG_LOC0; loc[1] = JG_LOC1; loc[2] = JG_LOC2; loc[3] = 0;
    jg_stream(loc, t0);
    ours = 1;
}

int jg_tick(u8 *s)
{
#if defined(JG_BG) || defined(JG_PRE)
    if (ours >= 2) {
        vs_jtick(&ours, *(u16 *)(s + 0xe));
#ifdef JG_PRE
        big_tick();
#endif
    }
    return *(u16 *)(s + 0xe);
#else
    return ours ? 0 : *(u16 *)(s + 0xe);
#endif
}

#ifdef JG_PRE
/* the VS sequences' wait for the fade's end (their byte 0x29), once a frame: the reader's ticks go on until then */
int jg_fade(u8 *s)
{
    int end = *(signed char *)(s + 0x29);
    if (ours >= 2) {
        fleft = end ? 1 : !fleft ? FADEN : fleft > 2 ? fleft - 1 : 2;
        vs_jtick(&ours, 0);
        big_tick();
        if (end) { pre_blob(); ours = 0; }
    }
    return end;
}

/* the scene's end stops the drive (the select's music): not a file that the callback still reads; and the jingle, which a
 * button that skips the VS screen leaves playing: its voices would go on over the battle's samples (a tone through the
 * whole load).  Stock: the same call stops the XA jingle */
void jg_xastop(void)
{
    JGR[0x0c / 2] = (u16)(((1u << 2 * JG_NV) - 1) << JG_V0); JGR[0x0e / 2] = (u16)((((1u << 2 * JG_NV) - 1) << JG_V0) >> 16);
    if (VSP->magic == VS_MAGIC && VSP->st == VS_READ && VSP->low) return;
    XASTOP();
}
#endif
