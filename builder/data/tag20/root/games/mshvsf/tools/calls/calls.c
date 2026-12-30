/* The announcer's hyper-finish calls on 2 MB, during the fight (docs/SOUND.md "Hyper-finish calls on 2 MB").
 *
 * The game asks for a call 60 ticks after a KO by a hyper that ends the match.  Up to three different fighters have
 * theirs in their sound banks (snd.c).  With four, the calls of the three that are left are read at the hand-over after
 * the first KO, between the old theme and the new one, into the RAM of the loser's sprites; the one that is asked for
 * goes to sound RAM in those 60 ticks, over the loser's sound bank.  Same road for COMMON's two calls (a hyper without a
 * name, a team hyper) where sound RAM has no room for them: they come in with the intro (free RAM) or at the hand-over.
 *
 * Reads: the intro's reader (common/tagload/defer.c), which also holds back the new theme until they are done. */
#include "../tagload/defer.h"
#include "calls.h"
#define GAME_(ret, name, args, addr) extern ret name args; __asm__(".globl " #name "\n.set " #name ", " #addr)
#define GAME(...) GAME_(__VA_ARGS__)
GAME(int, SPUW, (u32, void *, u32), 0x8007b1ec);           /* set address, write, wait */
GAME(u8 *, INTTOPOS, (int, u8 *), A_INTTOPOS);
GAME(int, CDCONTROLF, (int, u8 *, u8 *), A_CDCONTROLF);
GAME(int, POSTOINT, (u8 *), A_POSTOINT);
GAME(void *, CDREADYCB, (void *), A_CDREADYCB);
GAME(void, XATICK, (void), A_XATICK);
GAME(void, flushcache, (void), FLUSHCACHE);
#define IDTAB       ((struct sent **)0x8007e220u)
#define CD48        ((u32 *)0x8007cd48u)
#define SCENE       (*(const u16 *)0x80070a94u)     /* (read once per call; volatile: one more instruction each) */
#define DRV_STATE   (*(const u16 *)(A_DRV + 4))
#define FADE        (*(const u16 *)0x8007fbc0u)
#define SPU_BUSY    (*(volatile u32 *)0x1f8010c8u & 0x01000000)
#define SITE_ASK    0x80063164u
#define VCOUNT      (*(volatile int *)A_VCOUNT)
#define B           __attribute__((section(".b")))
#define CALLS_WAIT  180                                 /* frames the new theme waits for a body that keeps moving */
#define STR_(x) #x
#define STR(x) STR_(x)

__asm__(".section .bfirst,\"ax\"\n.set noreorder\n"
    " j gate\n nop\n"
    " lui $v0, %hi(ann)\n sh $a3, %lo(ann)($v0)\n j 0x8007b9a8\n nop\n"
    " j up\n nop\n"
    ".set reorder\n.previous");

_Static_assert(CALLS_LAST == DFR_LAST && CALLS_GATE == DFR_AFTER, "tools/tagload/defer.h");
struct ctab ctab __attribute__((section(".atab"))) = { 0 };
_Static_assert(sizeof(struct ctab) == CALLS_LAST - CALLS_A, "CALLS_LAST");
struct calls ann __attribute__((section(".bdata"))) = { 0 };

static inline struct calls *state(void)
{
    struct calls *a = &ann;
    __asm__("" : "+r"(a));
    return a;
}

/* up to 4 KB of the clip to sound RAM, 0: that was all */
B static __attribute__((noinline)) int move(struct calls *a)
{
    int n = a->left < 4096 ? a->left : 4096;
    SPUW(a->at, a->src, (n + 63) & ~63);
    while (SPU_BUSY) ;
    a->src += n; a->at += n; a->left -= n;
    return a->left;
}

B static __attribute__((noinline)) void entry(struct sent *d, struct crec *r, u32 spu)
{
    int k;
    for (k = 0; k < 10; k++) ((u16 *)d)[k] = ((u16 *)&r->e)[k];
    d->off = (spu - 0x1010) >> 3;                               /* (bank 0: COMMON's base) */
}

B static __attribute__((noinline)) void resident(struct calls *a)
{
    int k;
    for (k = 0; k < (a->need & 16 ? 1 : 2); k++) {              /* (their places in COMMON's samples: callsbuild.py) */
        a->e[k].off += (a->cs - 0x1010) >> 3;
        IDTAB[a->e[k].id] = &a->e[k];
    }
}

/* sectors from the i-th on */
static __attribute__((noinline)) struct djob *job(struct djob *j, u32 i, u32 words, void *dst)
{
    INTTOPOS(ctab.lba + i + i / 7, (u8 *)&j->msf);
    j->words = words; j->dst = dst; j->ov = 0;
    return j + 1;
}

/* a list of reads (the intro's, hand()): some of COMMON's calls are in RAM.  4 KB per frame to where they stay in sound RAM, then the
 * next read.  1: go on with the list */
__attribute__((used)) int up(struct dfr *d)
{
    struct calls *a = state();
    struct ctab *t = &ctab;
    int k;
    if (!a->left) {
        k = t->n * t->size;
        if (k > t->rem) k = t->rem;
        t->rem -= k;
        a->src = t->buf; a->left = k;
    }
    if (move(a)) return 0;
    if ((k = t->rem)) {
        if (k > t->n * t->size) k = t->n * t->size;
        job(d->j = d->job, t->k += t->n, k >> 2, t->buf);
        return 1;
    }
    resident(a);
#ifdef TCACHE_AT
    if (a->tc) ((u32 *)TCACHE_AT)[-1] = TCACHE_AT;
    a->tc = 0;
#endif
    d->j = &d->job[2];
    return 1;
}

/* defer.c ready(): the last word of a job is in.  The next file is close: read on, up to it; else stop */
__attribute__((section(".alast"), used)) void last(struct dfr *d)
{
    struct djob *j = d->j;
    if (!j->ov && (++j)->words) {
        u32 at = POSTOINT((u8 *)&j->msf);
        if (at - d->lba <= CALLS_NEAR * 8 / 7) {
            d->j = j; d->lba = at; d->words = j->words; d->dst = j->dst;
            return;
        }
    }
    d->st = D_PAUSE;
    CDCONTROLF(9, 0, 0);
    CDREADYCB(d->cb);
}

__attribute__((section(".bro"))) static const u32 obj[4] = { 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~ };
#define HP(o)       (*(short *)((o) + 0x254))

/* The first entry of the hand-over's list.  The loser's body gets no new picture from the moment it has come to rest (55
 * frames before the partner comes in), and nothing else of his is under way then, so his sprites can go.  What stays is
 * in front (calls.h CALLS_FRONT).  0: not yet */
B static int rest(struct dfr *d)
{
    struct calls *a = state();
    u8 loc[4];
    int k, moving = 0;
    if (VCOUNT == a->left) {                                    /* called in a loop: the game waits for the drive */
        if (++a->tc < 4) return 0;
none:
        d->job[0].words = d->job[0].msf = 0;                    /* no calls */
        a->end = a->lib;
    } else {
        a->tc = 0;
        a->left = VCOUNT;
        if (a->st == 2) {                                       /* to the first file meanwhile */
            a->st = 3;
            CDCONTROLF(0x15, INTTOPOS(POSTOINT((u8 *)&d->job[0].msf), loc), 0);
            return 0;
        }
        for (k = 0; k < 4; k++) {
            const u8 *o = (const u8 *)obj[k];
            if (HP(o) <= 0 && o[0]) { a->body = o; if (o[6]) moving = 1; }
        }
        if (moving) {
            if (VCOUNT - (int)d->t0 > CALLS_WAIT) goto none;
            a->st = 3;
            return 0;
        }
        if (a->st++ == 3) return 0;                             /* twice: the last picture is decoded in this frame */
    }
    a->left = a->tc = 0;
    d->j = d->job;
    return 1;
}

/* The last entry of the list, the new theme's command follows in the same frame.  It takes a third of a frame, and the one
 * in which the partner comes in has no room for it: one or two frames later then (more only where the game waits in a
 * loop).  The body counts down from 60 to that frame, some frames in steps of two. */
B static int end(struct dfr *d)
{
    struct calls *a = state();
    (void)d;
    return (u8)(a->body[0x48] - 1) >= 2 || a->st++ > 9;
}

/* the reader's hooks (tagload.c dfr_start) */
B static __attribute__((noinline)) void arm(void)
{
    *(u32 *)DFR_TICKAT = 0x0c000000u | (DFR_TICK >> 2 & 0x3ffffff);
    *(u32 *)A_XACMD = 0x08000000u | (DFR_CMD >> 2 & 0x3ffffff);
    *(u32 *)(A_XACMD + 4) = 0;
    *(u32 *)A_ASK = 0x08000000u | (DFR_ASK >> 2 & 0x3ffffff);
    *(u32 *)(A_ASK + 4) = 0;
    flushcache();
}

/* slots alive | slots out << 4 */
B static __attribute__((noinline)) int slots(struct calls *a)
{
    int k, s, r = 0;
    for (k = 0; k < 4; k++) {
        const u8 *o = (const u8 *)obj[k];
        s = 2 * (k & 1);
        if (a->ch[s] != *(u16 *)(o + 0x4e) >> 1) s++;
        r |= (HP(o) > 0 ? 1 : 16) << s;
    }
    return r;
}

/* after a KO, the old theme is over: what to read, and where to.  Another one still plays with the loser's files: then
 * COMMON's calls go over those of the loser's partner in sound RAM.  He can only win after another KO on the other side,
 * and then there is a file whose place can take his.  0: nothing to do now, the next KO asks again */
static int hand(struct calls *a)
{
    __attribute__((section(".bro"))) static const u32 first[2] = { (u32)rest, 0 };      /* a struct djob: msf, words */
    struct dfr *d = DFR;
    struct djob *j = d->job;
    int k, s, live = slots(a), dead = live >> 4;
    const u32 *e;
    u32 p, w;
    live &= 15;
    if (!(live & 3) || !(live & 12)) return 0;                  /* the match is over */
    for (s = 0; ; s++) {                                        /* a file only fighters use who are out */
        if (s == 4) {
            for (k = 0; ; k++) {
                if (k == 4 || !(a->need & 16)) return 0;
                if ((p = ctab.over[k]) && live >> k & 1 && !(live >> (k ^ 1) & 1)) break;
            }
            a->need = (a->need & 15) | 1 << k | (p & 1) << 4;
            a->at = a->cs = p & ~1;
            ctab.rem = p & 1 ? CALLS_FIRST : CALLS_COMMON;
            w = ctab.n * ctab.size;
            if (w > (u32)ctab.rem) w = ctab.rem;
            j = job(j, ctab.k, w >> 2, ctab.buf);
            j->words = 0; j->msf = CALLS_UP;
            j++;
            goto go;
        }
        if (!(dead >> s & 1) || !a->reg[s]) continue;
        for (k = 0; k < 4 && !(live >> k & 1 && a->ch[k] == a->ch[s]); k++) ;
        if (k == 4) break;
    }
    p = a->reg[s];
    a->lib = (u32 *)p;
    a->dst = CD48[s + 1];
    for (e = ctab.rd[s], k = 4; k-- && *e; e++) {
        w = *e >> 12 & 0x3fff;
        if (!(*e >> 26 & a->need & (live | 16))) continue;
        j = job(j, *e & 0xfff, w, (void *)p);
        p += 4 * w;
    }
    if (j == d->job) return 0;                                  /* nothing to do */
    a->end = (u32 *)p;
    a->need = 0;
go:
    j->words = 0; j->msf = (u32)end;
    d->j = (struct djob *)&first; d->words = 0; d->t0 = VCOUNT; d->st = D_ARMED;
    arm();
    return 2;
}

static __attribute__((noinline)) void tick(struct calls *a)
{
    if (a->left) {
        if (!move(a)) IDTAB[a->e[2].id] = &a->e[2];
    } else if (a->id) {
        u32 *f = a->lib;
        struct crec *r;
        int n;
        if (f)
            for (; f != a->end; f += f[0])
                for (r = (struct crec *)(f + 2), n = f[1]; n--; r++)
                    if (r->e.id == a->id) {
                        entry(&a->e[2], r, a->dst);
                        a->src = (u8 *)f + 16 * r->at; a->at = a->dst; a->left = 16 * r->len;
                    }
        a->id = 0;
    } else if (a->st != 1) {                                    /* (> 1: the reads of a hand-over are done) */
        a->st = a->need && FADE == 3;                           /* the old theme fades out: a hand-over (or the end) */
    } else if (!FADE && !DRV_STATE) a->st = hand(a);
}

B __attribute__((used)) void gate(void)
{
    struct calls *a = state();
    if (SCENE == 8) { a->seen = 1; tick(a); }
    else if (a->seen) {                                         /* the fight is over */
        *(u32 *)DFR_TICKAT = 0x0c000000u | (A_XATICK >> 2 & 0x3ffffff);
        *(u32 *)SITE_ASK = 0x0c000000u | (0x8007b9a8u >> 2 & 0x3ffffff);
        flushcache();
    }
    XATICK();
}
