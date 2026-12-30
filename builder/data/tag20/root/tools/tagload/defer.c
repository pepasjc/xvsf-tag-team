/* Load time (--defer, tools/mktagdisc.py; docs/LOADTIME.md section 18): the partners' samples and sprite files are read
 * while the fight intro runs.  Included by tagload.c (-DDEFER): the second directory sector, 0x801fe804-0x801ff003.
 *
 * Only the point characters are on the screen before the fight phase (match struct 0x80042348 phase 8): no tag, assist
 * or team move can start earlier, and the drive is idle from the end of the load to the first note of the battle music
 * (phases 2..6, at least 240 frames; the driver only seeks to the music).  So for a partner with data of his own
 *   dspr()   (load_one() calls it for every sprite file) registers the file's tables from the copy of its header at the
 *            end of the character's code file, notes the read and hooks three functions of the XA driver; with it a read
 *            of samples the sound loader left out (SNDJOB, tools/snd/snddir.c): they come first, over the place of the
 *            sprite file, and go to sound RAM from there;
 *   dfr_step (from the driver's per-frame tick 0x8004e94c) runs the reads: whole sectors with their headers (mode 0xa0),
 *            taken in the data-ready callback, never a byte more than the file has.  The driver's own tick (it sends the
 *            seek to the battle music) runs once everything is in, as if the round had started then;
 *   gate     any other command to the driver (0x8004e490: the music's start in the first frame of the fight phase) and
 *            its stop (0x8004f1c8, the first step of every file read of the game) wait for what is left.
 * An answer that never comes (a command's end, a sector) must not hold the fight: libcd's CdSync counts its time limit from
 * every call anew, so asking once per frame never ends by itself.  After LOST vblanks its CD_flush clears the
 * controller's flags, as in the blocking CdSync, and the reader goes on; a read starts again with the drive's mode.
 * Then the hooks are gone and nothing of this is used until the next load reads the directory again.
 *
 * Read at once as before: characters who are also on point, TEAM VERSUS (four fighters on the screen), the attract demo (it
 * starts in the fight phase, without intro and music: the CPU tags while the reads would still run), POPS. */
/* (absolute symbols: one jal per call) */
#define GAME(ret, name, args, addr) extern ret name args; __asm__(".globl " #name "\n.set " #name ", " #addr)
GAME(int, CDSYNC, (int, u8 *), 0x80012880);
GAME(void, CDFLUSH, (void), 0x80013e38);              /* libcd: forget the command that runs */
GAME(void *, CDREADYCB, (void *), 0x800128d8);
GAME(int, CDCONTROLF, (int, u8 *, u8 *), 0x80012a28);
GAME(int, CDGETSECTOR, (void *, int), 0x80012cb8);
GAME(u8 *, INTTOPOS, (int, u8 *), 0x80012d3c);
GAME(int, POSTOINT, (u8 *), 0x80012e40);
#define VCOUNT      (*(volatile int *)0x800220c8u)      /* libetc's vblank counter */
GAME(void, XATICK, (void), 0x8004e94c);
GAME(void, SPUADDR, (u32), 0x800116c8);
GAME(void, SPUWRITE, (void *, u32), 0x80011668);
GAME(int, SPUWAIT, (int), 0x80011720);
GAME(void, SPUIO, (void *, int), 0x80010d68);          /* libspu's transfer without DMA, any number of 16-byte blocks */
#define XAPEND      (*(volatile u32 *)0x80050964u)      /* a driver command its tick still has to carry out */
#define VSMODE      (*(volatile u32 *)0x80010008u)
#define ATTRACT     (*(u8 *)0x800421adu == 3)
#define NHDR        (3 * NTIER)                         /* header words at the end of a code file */

enum { D_IDLE, D_ARMED, D_MODE, D_SEEK, D_READ, D_PAUSE, D_DONE };
#define NOSECT      90                                  /* vblanks without a sector: the read starts again */
#define LOST        30                                  /* vblanks for the answer to a command */
struct djob { u32 lba, words; u8 *dst; u32 aux; };      /* aux: SPU address / the overlay the frame patches go to */
struct sndjob { u32 msf; u16 size, at; };               /* as tools/snd/snd.h */
#define SNDJOB      ((struct sndjob *)0x8002b058u)
struct dfr {
    u32 st, words, lba, t0;                         /* (the callback runs only while st == D_READ; t0: the last answer) */
    u8 *dst;
    int unused, cur;
    void *cb;
    struct djob j[4];                               /* samples x 2, sprites x 2 */
};
/* glue.S: per hooked function its first two instructions (checked by the disc builder) and the jump behind them, `j stub`
 * and its address */
extern struct dhook { u32 w[2], next[2], stub, *site; } dfr_hook[3];
#define DFR (*(struct dfr *)0x801fe26cu)                /* over plan(), which has run (link.ld .ram) */
int dfr_n __attribute__((section(".ram2d"))) = 0;       /* deferred partners */
#define S2 SEC(".ram2")

S2 static void hooks(int on)
{
    struct dhook *k;
    for (k = dfr_hook; k < dfr_hook + 3; k++) {
        k->site[0] = on ? k->stub : k->w[0];
        k->site[1] = on ? 0 : k->w[1];
    }
    flushcache();
}

static inline struct dfr *state(void)               /* (kept in a register: the compiler does not see the constant) */
{
    struct dfr *d = &DFR;
    __asm__("" : "+r"(d));
    return d;
}

S2 void dfr_ready(int intr, u8 *res)                /* libcd's data-ready callback */
{
    struct dfr *d = state();
    u32 h[3], n;
    int at;
    (void)res;
    if (d->st != D_READ) return;
    if (intr != 1) goto again;
    CDGETSECTOR(h, 3);
    at = POSTOINT((u8 *)h) - (int)d->lba;
    if (at) {                                       /* before the first sector: wait for it; one was missed: again from there */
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
    d->st = D_PAUSE;
    CDCONTROLF(9, 0, 0);
    CDREADYCB(d->cb);
}

S2 int dfr_step(void)                               /* 1: nothing left */
{
    struct dfr *d = state();
    struct djob *j;
    u8 loc[4];
    int cmd, late = VCOUNT - (int)d->t0;
    if (d->st == D_IDLE) return 1;
    if (d->st == D_READ) {
        if (late < NOSECT) return 0;
        CDREADYCB(d->cb);
        d->st = D_MODE;                             /* again, from the first sector that is missing */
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
    j = d->j + d->cur;
    if (d->st == D_PAUSE) {
        if (d->cur < 2) {
            u32 n = j->words * 4 & ~63u;            /* SpuWrite rounds up to 64 bytes: that would go over the next bank */
            SPUADDR(j->aux + n);
            SPUIO(j->dst + n, j->words * 4 & 63);
            SPUADDR(j->aux);
            SPUWRITE(j->dst, n);                    /* not waited for: that would hold the picture for a frame */
        } else tfpatch((u16 *)j->aux, j->dst + j->words * 4);
        d->cur++;
        d->st = D_DONE;
        return 0;
    }
    if (d->st == D_DONE && !SPUWAIT(0) && late < LOST) return 0;    /* the next read goes over the same place */
    while (!d->words) {
        if (d->cur == 4) {
            d->st = D_IDLE;
            hooks(0);
            return 1;
        }
        d->lba = j->lba; d->words = j->words; d->dst = j->dst;
        if (!d->words) j++, d->cur++;
    }
    INTTOPOS(d->lba, loc);
    d->st = D_READ;
    d->cb = CDREADYCB(dfr_ready);
    cmd = 6;
send:
    d->t0 = VCOUNT;
    CDCONTROLF(cmd, loc, 0);
    return 0;
}

/* cmd: the driver's command, -1 = its stop */
S2 void dfr_gate(int cmd)
{
    if (DFR.st == D_IDLE || cmd == 2 || (cmd < 0 && DFR.st == D_ARMED)) return;     /* 2: only noted, sent by the tick */
    while (!dfr_step()) ;
    if (cmd == 5) {                                 /* plays from where the drive stands: the seek has to come first */
        int t = VCOUNT;
        while (XAPEND && VCOUNT - t < 120) XATICK();
        CDSYNC(0, 0);
    }
}

S2 u32 dspr(int c, u32 off, const struct xent *var)
{
    struct dfr *d = state();
    struct djob *j;
    struct sndjob *s;
    s16 *ids = IDS;
    u32 base = D130, *h, prid;
    int i, t = 0;
    __asm__("mfc0 %0, $15" : "=r"(prid));
    while (t < NTIER && FDIR->size[c][t] * 8 != var->size) t++;
    if (t == NTIER || c == ids[0] >> 1 || c == ids[2] >> 1 || VSMODE || ATTRACT || prid == 0x200) return tfload(c, off, var);
    h = (u32 *)(base + DIR->code[c].size) - NHDR + 3 * t;
    base += off;
    ((u32 *)0x8006a358)[c] = base + 16;
    ((u32 *)0x8005ce80)[c] = base + h[0];
    ((u32 *)0x8005c830)[c] = base + h[1];
    ((u32 *)0x80069de0)[c] = base + h[2];
    j = d->j + dfr_n;
    s = SNDJOB + dfr_n;
    j->lba = POSTOINT((u8 *)s);
    j->words = s->size * 4;
    j->aux = 0x1010 + s->at * 16;
    j[2].lba = POSTOINT((u8 *)var);
    j[2].words = var->size >> 2;
    j[2].dst = j->dst = (u8 *)base;
    j[2].aux = D130;
    if (!dfr_n++) {
        d->st = D_ARMED;
        d->t0 = d->words = d->cur = j[1].words = j[3].words = 0;
        hooks(1);
    }
    return var->size;
}
