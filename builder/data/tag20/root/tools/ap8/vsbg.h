/* VS-screen prefetch (--vsbg, docs/JINGLE.md), the 8 MB default path: the VS jingle plays from SPU RAM, and the drive
 * reads the battle's files during the stock VS animation.  Shared by
 *   XvSF   tools/ap8/ap8mod.c VSBG (the plan, the battle side) and tools/jingle/xvjg.c JG_BG (the reader: SELECT.BIN copy);
 *          the table lives in the module's state page, STATEA + 0x15a0;
 *   MSHvSF games/mshvsf/tools/jingle/mshjg.c JG_BG (plan + reader in SEL.ARC; the table there, VSP).
 * Include after u8 / u16 / u32 / s16 (the game may define CDREADYCB / CDCONTROLF / CDSYNC / VSYNC / VSP first);
 * VSBG_READER: the reader (libcd callback, per-frame steps, the jingle's uploads: needs jgspu.h, VSSTART, the SPU macros). */
#ifndef CDREADYCB
#define CDREADYCB   ((void *(*)(void *))0x800128d8)
#endif
#ifndef CDCONTROLF
#define CDCONTROLF  ((int (*)(int, u8 *, u8 *))0x80012a28)
#endif
#ifndef CDCONTROLB
#define CDCONTROLB  ((int (*)(int, u8 *, u8 *))0x80012b54)
#endif
#ifndef VSP
#define VSP         ((struct vsp *)(STATEA + 0x15a0))
#endif
#define VS_MAGIC    0x47425356u
#define NREC        24
#ifndef NPF
#define NPF         12
#endif
enum { VS_IDLE, VS_MODE, VS_MODEW, VS_READ, VS_DONE, VS_NEXT, VS_QUIET, VS_END, VS_PAUSEW };     /* (rdzx.c, rdz.c know them) */
#ifndef VS_FADE
#define VS_FADE     16                  /* the fade after the VS timers: a read may still end in it (it ends by itself in the
                                           callback; the battle loader's first CD command comes ~30 vblanks after the timers) */
#endif
struct pf { u32 msf, size, addr, sum, lba; };
struct vsp {
    u32 magic, key, recb, nrec;
    struct { u32 msf, size; } rec[NREC];    /* the mload requests of the last battle load (key: its team and stage) */
    volatile u32 st, t0, np, nsec, got, acc, dst, lba, jlba, jn, jbuf, rel, hits, low, lowhi, plast;
    volatile int cur;                   /* the file being read; -1 = the jingle's SPU copy */
#ifdef VS_PRE2MB
    volatile u32 chain;                 /* (2 MB) up to this file they follow on the disc and may come in the same command */
    volatile u32 hdr, miss;             /* the next sector's header (BCD m s f), a later one came first */
    volatile u32 ring, up;              /* (VS_SPU) sectors of dst used in turn (0: a file to RAM), sectors of them in sound RAM */
#endif
    void *cbold;
    struct pf p[NPF];
};
#ifndef VS_LATE                         /* the file being read may end in the fade after the timers: the battle's first read waits */
#ifdef VS_SPU
#define VS_LATE(v) 1
#endif
#endif
#ifndef VS_BUSY
#define VS_BUSY(a, left) 0
#endif
#ifndef VS_B
#define VS_B        0x90
#endif
#ifndef VSYNC
#define VSYNC       ((int (*)(int))0x80011960)
#endif
#ifndef CDSYNC
#define CDSYNC      ((int (*)(int, u8 *))0x80012880)
#endif
#ifndef R
#define R(n)        (((n) + 2047) & ~2047u)
#endif

#ifdef VSBG_READER
#ifndef VS_LEFT                         /* frames until the reader's last tick */
#define VS_LEFT(inb, t) ((inb) ? (int)(t) + 1 : (int)(t) + 2 + VS_B)
#endif
#ifndef JG_HEADN                        /* the jingle's first sectors that are in RAM already (at JG_HEAD) */
#define JG_HEADN    0u
#define JG_HEAD     0u
#endif
#ifndef JG_AT                           /* sector k's place in sound RAM: left / right in turn, then what comes with them */
#ifdef JG_XSEC
#define JG_AT(k)    ((k) < JG_NSEC - JG_XSEC ? JG_SPU + ((k) & 1) * JG_STRIDE + ((k) >> 1) * 2048 : JG_XSPU + ((k) - (JG_NSEC - JG_XSEC)) * 2048)
#else
#define JG_AT(k)    (JG_SPU + ((k) & 1) * JG_STRIDE + ((k) >> 1) * 2048)
#endif
#endif
#ifndef JG_NVOICE                       /* sectors the voices play */
#ifdef JG_XSEC
#define JG_NVOICE   (JG_NSEC - JG_XSEC)
#else
#define JG_NVOICE   JG_NSEC
#endif
#endif
#ifndef JG_PERTICK
#define JG_PERTICK  1
#endif
static u32 jt0 __attribute__((section(".data"))) = 0;           /* the jingle: its start's vblank, sectors given to the SPU, on */
static u16 jup __attribute__((section(".data"))) = 0, keyed __attribute__((section(".data"))) = 0;
#ifndef VS_LOST
#define VS_LOST     12                  /* ticks for the answer to a command (none here takes more than ~5 frames) */
#define VS_STILL    70                  /* ticks without a sector in a read (a seek over the whole disc takes ~50) */
#endif
#if defined(CDFLUSH) && !defined(vs_tick)
static u16 waited __attribute__((section(".data"))) = 0, still __attribute__((section(".data"))) = 0;
static u32 seen __attribute__((section(".data"))) = 0;
#endif
#ifndef vs_tick                         /* (--stream: the module's own reader, stream.h sm_tick) */
/* libcd's data-ready callback (interrupt): the CPU takes the sector from the drive's buffer (no DMA) and sums it */
#ifdef VS_CBEND
#ifndef VS_MORE                         /* frames after the last tick in which the callback may still start a planned file */
#define VS_MORE     16
#endif
static void vs_read(struct vsp *v, u32 l);
#endif
static void vs_cb(int intr, u8 *res)
{
    struct vsp *v = VSP;
    volatile u8 *cd = (volatile u8 *)0x1f801800u;
    u32 *d, s, i, ix, w;
    (void)res;
#ifdef VS_PAUSE1                                /* the key-on may be due in the frames without a tick that set up the splash */
    if (!keyed && jup > JG_KMIN - 1 && (u32)(VSYNC(-1) - jt0) >= JG_KON && v->st == VS_READ && SPUWAIT(0)) { keyed = 1; jg_keyon(); }
#endif
    if (v->st != VS_READ) return;
    if (intr != 1) {
        if (intr == 5) { CDREADYCB(v->cbold); v->st = VS_END; }      /* disc error: stop (the battle reads normally) */
        return;
    }
    if (v->got >= v->nsec) return;
#ifdef VS_SPU
    if (v->ring && v->got - v->up >= v->ring) {             /* (never: no room) the file ends here */
        v->nsec = v->got;
        CDCONTROLF(9, 0, 0); CDREADYCB(v->cbold);
        v->st = VS_DONE;
        return;
    }
#endif
    ix = cd[0] & 3;
    cd[0] = 0; cd[3] = 0; cd[3] = 0x80;     /* request the sector buffer */
    for (i = 0; i < 100000 && !(cd[0] & 0x40); i++) ;
#ifdef VS_PRE2MB                                /* (mode 0xa0: header and subheader first) is it the one that comes next? */
    w = cd[2]; w |= cd[2] << 8; w |= cd[2] << 16; s = cd[2];
    if (w != v->hdr) {                      /* one of the read before, or one was lost */
        u32 a = (w & 0xff) << 16 | (w & 0xff00) | w >> 16, b = (v->hdr & 0xff) << 16 | (v->hdr & 0xff00) | v->hdr >> 16;
        if (a > b && a - b < 0x10) {
            v->miss = 1;
#ifdef VS_CBEND
            if (v->low) { CDREADYCB(v->cbold); CDCONTROLF(9, 0, 0); v->st = VS_END; }       /* the battle reads it */
#endif
        }
        cd[3] = 0; cd[0] = ix;
        return;
    }
    w = v->hdr + 0x10000;                   /* BCD + 1 sector */
    if ((w & 0xf0000) == 0xa0000) w += 0x60000;
    if ((w & 0xff0000) == 0x750000) {
        w = (w & 0xffff) + 0x100;
        if ((w & 0xf00) == 0xa00) w += 0x600;
        if ((w & 0xff00) == 0x6000) { w = (w & 0xff) + 1; if ((w & 0xf) == 0xa) w += 6; }
    }
    v->hdr = w;
    for (i = 0; i < 8; i++) s = cd[2];
#endif
#ifdef VS_SPU
    i = v->got;
    if (v->ring) while (i >= v->ring) i -= v->ring;
    d = (u32 *)(v->dst + i * 2048);
#else
    d = (u32 *)(v->dst + v->got * 2048);
#endif
#ifdef CDSTAT
    CDSTAT = 2;                         /* (the read runs: its answer is not waited for any more, should it be lost) */
#endif
    s = v->acc;
    for (i = 0; i < 512; i++) {
        w = cd[2]; w |= cd[2] << 8; w |= cd[2] << 16; w |= (u32)cd[2] << 24;
        d[i] = w; s += w;
    }
    cd[0] = 0; cd[3] = 0; cd[0] = ix;
    v->acc = s;
#ifdef VS_PRE2MB
    if (v->got + 1 == v->nsec && v->cur < (int)v->chain) {      /* on into the next file, no pause */
        struct pf *n = &v->p[v->cur + 1];
        if (v->cur >= 0) v->p[v->cur].sum = s;
        v->cur++; v->lba = n->lba; v->dst = n->addr; v->nsec = R(n->size) >> 11; v->plast = n->lba + v->nsec;
        v->got = 0; v->acc = 0;
#ifdef VS_SPU
        if (n->msf >> 24 == 0xfb) { v->dst = VS_SPU; v->up = 0; v->ring = VS_SPUN; }     /* (samples: the last of a run) */
#endif
        return;
    }
#endif
    if (++v->got == v->nsec) {
#ifdef VS_CBEND                         /* in the fade, no tick any more: on with the next file or the end */
        if (v->low) {
            v->p[v->cur].sum = s;
            if (++v->cur < (int)v->np && (u32)(VSYNC(-1) + 1 - v->low) < VS_MORE) {
                struct pf *q = &v->p[v->cur];
                v->lba = q->lba; v->dst = q->addr; v->nsec = R(q->size) >> 11; v->got = 0; v->acc = 0;
                vs_read(v, v->lba);
                return;
            }
            CDREADYCB(v->cbold); CDCONTROLF(9, 0, 0);
            v->st = VS_END;
            return;
        }
#endif
#ifdef VS_PRE2MB
        v->st = VS_DONE;                /* (the next read's Setloc ends this one: no pause in between) */
        return;
#endif
        CDCONTROLF(9, 0, 0);            /* pause (as libcd's own CdRead does from its callback) */
        CDREADYCB(v->cbold);
        v->st = VS_DONE;
    }
}

static u8 vs_bcd(u32 *l, u32 d)              /* -> BCD of *l / d (< 100), *l = the rest (small: no division code) */
{
    u32 q = 0;
    while (*l >= d) { *l -= d; q += (q & 15) == 9 ? 7 : 1; }
    return q;
}

static void vs_read(struct vsp *v, u32 l)  /* ReadN from sector l (libcd sends the Setloc first) */
{
    u8 loc[4];
    loc[0] = vs_bcd(&l, 4500); loc[1] = vs_bcd(&l, 75); loc[2] = vs_bcd(&l, 1); loc[3] = 0;
    v->st = VS_READ;
#ifdef VS_PRE2MB
    v->hdr = loc[0] | loc[1] << 8 | loc[2] << 16; v->miss = 0;
#endif
    CDCONTROLF(6, loc, 0);
}

/* once a frame from the VS timers: jup = the jingle's sectors in SPU RAM (their place in jbuf is free), left = frames
 * until the timers end, q = a frame to keep free of extra work (the VS splash's set-up), ina = still before it.
 * -> the jingle's sectors read */
static u32 vs_tick(u32 jup, int left, int q, int ina)
{
    struct vsp *v = VSP;
#ifdef VS_PRE2MB
    u8 res[8], mode = 0xa0;
#else
    u8 res[8], mode = 0x80;
#endif
    int sy;
#ifdef VS_GONE                          /* another reader has the drive: its commands are not ours to give up */
    if (VS_GONE) return v->cur < 0 ? v->got : v->jn;
#endif
    sy = CDSYNC(1, res);                /* 0: the last command still runs */
#ifdef CDFLUSH                          /* its answer is lost: libcd forgets it, and what it was for is sent again */
    if (sy || v->st == VS_READ) waited = 0;
    else if (++waited > VS_LOST) {
        waited = 0;
        CDFLUSH();
        if (v->st == VS_MODEW) v->st = VS_PAUSEW;
        return v->cur < 0 ? v->got : v->jn;
    }
    if (left <= 1 && !sy && (v->st == VS_READ || v->st == VS_DONE || v->st == VS_NEXT)) { CDFLUSH(); sy = 1; }     /* or the pause below would wait for it */
#ifdef VS_PRE2MB
    if (v->st != VS_READ || v->got != seen) { seen = v->got; still = 0; }
    else if (++still > VS_STILL) {      /* no sector comes: the read itself was lost */
        still = 0;
        if (!sy) CDFLUSH();
        sy = v->miss = 1;
    }
#endif
#endif
#ifdef VS_CBEND
    if (left <= 1 && v->st == VS_DONE) {        /* the last tick between two files: it still starts the next one */
        if (v->cur >= 0) v->p[v->cur].sum = v->acc;
        v->cur++;
        v->st = VS_NEXT;
    }
#endif
    switch (v->st) {
    case VS_MODE:
#ifdef VS_PAUSE1                         /* the music still streams: the drive stops before it gets another mode.  (Without the
                                           pause a PS1 with a PSIO lost the answer in this place, every time.) */
        if (sy) { v->st = VS_PAUSEW; CDCONTROLF(9, 0, 0); }
        break;
#endif
    case VS_PAUSEW:
        if (sy) { v->st = VS_MODEW; CDCONTROLF(0x0e, &mode, 0); }
        break;
    case VS_DONE:
#ifdef VS_SPU
        if (v->ring) {
            if (v->up < v->nsec) break;                     /* the last of them on their way */
            v->p[v->cur].size = v->nsec * 2048; v->ring = 0;
        }
#endif
        if (v->cur >= 0) v->p[v->cur].sum = v->acc;
        v->cur++;
        v->st = VS_NEXT;
        break;
    case VS_MODEW: case VS_NEXT:
        if (!sy) break;
        if (v->cur < 0) { v->lba = v->jlba; v->dst = v->jbuf; v->nsec = v->jn; }
        else {
            struct pf *q = &v->p[v->cur];
            u32 n = R(q->size) >> 11;
#ifdef VS_PRE2MB                                /* (2 MB) all its files lie within ~2,500 sectors */
            int est = (q->lba - v->plast < 64 ? 6 : q->lba - v->plast + 1900 < 3800 ? 9 : 18) + (q->msf >> 24 == 0xfb && n > 10 ? 10 : n) * 2 / 5 + 3 + (ina ? 20 : 0);
#else
            int est = (q->lba - v->plast < 64 ? 6 : 18) + n * 2 / 5 + 3 + (ina ? 20 : 0);
#endif
            if (v->cur >= (int)v->np || est > left + (q->msf >> 24 == 0xfb ? 0 : VS_FADE)) {
                v->st = VS_END;
#ifdef VS_PRE2MB
                CDREADYCB(v->cbold);
                CDCONTROLF(9, 0, 0);
#endif
                break;
            }
#ifdef VS_PRE2MB                                /* (2 MB) on jingle sectors not uploaded yet */
#ifdef VS_SPU
            if (q->msf >> 24 == 0xfb) goto go;
#endif
            if (VS_BUSY(q->addr + R(q->size), left)) break;
            if (q->addr + R(q->size) > v->jbuf + jup * 2048 && q->addr < v->jbuf + v->jn * 2048 && jup < v->jn) break;
#else
            if (q->addr + R(q->size) > v->jbuf && q->addr < 0x80800000u && jup < v->jn) break;     /* on the jingle's sectors */
#endif
#ifdef VS_SPU
        go:
#endif
            v->lba = q->lba; v->dst = q->addr; v->nsec = n; v->plast = q->lba + n;
#ifdef VS_SPU
            v->ring = v->up = 0;
            if (q->msf >> 24 == 0xfb) { v->dst = VS_SPU; v->ring = VS_SPUN; }
#endif
        }
        v->got = 0; v->acc = 0;
#ifdef VS_PRE2MB
        v->chain = 0;
        {
            void *o = CDREADYCB(vs_cb);
            if (o != (void *)vs_cb) v->cbold = o;
        }
#else
        v->cbold = CDREADYCB(vs_cb);
#endif
        vs_read(v, v->lba);
#ifdef VS_CBEND
        if (left <= 1) v->low = VSYNC(-1) | 1;
#endif
        break;
    case VS_READ:
#ifdef VS_PRE2MB
        {                               /* how many files may follow in this command?  (the callback goes on at its
                                           current file's last sector: contiguous on the disc, in time, not over
                                           jingle sectors still to upload) */
            int c = v->cur;
            u32 at = v->lba + v->nsec, m = v->nsec - v->got;
            for (; c + 1 < (int)v->np; c++) {
                struct pf *n = &v->p[c + 1];
                u32 nn = R(n->size) >> 11;
                m += n->msf >> 24 == 0xfb && nn > 10 ? 10 : nn;
                if (c >= 0 && v->p[c].msf >> 24 == 0xfb) break;
                if (n->lba != at || VS_BUSY(n->addr + R(n->size), left) || (int)(m * 2 / 5 + 3) >= left
                    || (n->addr + nn * 2048 > v->jbuf + jup * 2048 && n->addr < v->jbuf + v->jn * 2048 && jup < v->jn)) break;
                at += nn;
            }
            v->chain = c;
        }
        if (v->miss && sy && left > 1) { vs_read(v, v->lba + v->got); break; }      /* again from the lost one */
#ifdef VS_LATE
        if (left <= 1 && VS_LATE(v) && !v->ring && (int)(v->nsec - v->got) * 2 / 5 + 2 <= VS_FADE) {      /* it ends in the fade: the battle's */
            v->chain = v->cur;                                      /* first read waits for it (rdzx.c rz_staged) */
#ifdef VS_CBEND
            v->low = VSYNC(-1) | 1;                                 /* (tagload.c vs_take) */
            if (v->miss) { v->st = VS_END; CDREADYCB(v->cbold); CDCONTROLF(9, 0, 0); }
#endif
            break;
        }
#endif
        if (left <= 1) {                /* (2 MB) the last tick */
#else
        if (left <= 1 && (int)(v->nsec - v->got) * 2 / 5 + 2 > VS_FADE) {     /* late (drive retries): the battle reads it */
#endif
            v->st = VS_END;
            CDREADYCB(v->cbold);
            CDCONTROLF(9, 0, 0);
#ifdef VS_PRE2MB
#endif
        } else if (q) {                 /* pause; the callback stays and ignores what still comes */
            v->st = VS_QUIET;
            CDCONTROLF(9, 0, 0);
        }
        break;
    case VS_QUIET:
#ifdef VS_PRE2MB
        if (left <= 1) { v->st = VS_END; CDREADYCB(v->cbold); break; }
#endif
        if (!q && sy) vs_read(v, v->lba + v->got);     /* on from the first sector not taken */
        break;
    }
#ifdef VS_PRE2MB
    if (left <= 1 && (v->st == VS_DONE || v->st == VS_NEXT)) {      /* the last tick between two files: the drive still reads */
        if (v->st == VS_DONE && !v->ring && v->cur >= 0) { v->p[v->cur].sum = v->acc; v->cur++; }
        v->st = VS_END;
        CDREADYCB(v->cbold);
        CDCONTROLF(9, 0, 0);
    }
#endif
    return v->cur < 0 ? v->got : v->jn;
}

#endif

/* the game's VS timer read (jg_tick): t = the timer as read (state A counts t..0, state B VS_B..0) */
static u32 jbuf __attribute__((section(".data"))) = 0;
static u16 tprev __attribute__((section(".data"))) = 0, inb __attribute__((section(".data"))) = 0;
#ifndef VS_QUIET_AT                     /* frames kept free: XvSF's first state B frames set up the VS splash (a sector's
                                           0.9 ms in one of them pushed it past its vblank) */
#define VS_QUIET_AT(inb, t) ((inb) ? (t) + 4 > VS_B : (t) <= 5)
#endif
static void vs_jtick(volatile u8 *ours, u32 t)
{
    u32 done = jup, n;
    int q, k;
    if (*ours == 3) {                   /* first tick: the plan (the module stops the XA, without waiting) */
#ifdef JGDBG
        *(u32 *)JGDBG = 0;
#endif
        jbuf = VSSTART(JG_LBA, JG_NSEC - JG_HEADN, jt0);
        *ours = jbuf ? 2 : 0;
        jup = keyed = inb = 0; tprev = t;
#ifndef vs_tick
        VSP->got = 0;                   /* (what the last VS screen left there counted as jingle sectors: up to 4 of old RAM
                                           went to sound RAM before the read began; stream.h has its own table there) */
#endif
        return;
    }
    if (t > tprev) inb = 1;             /* the timer was reloaded: state B */
    tprev = t;
    q = VS_QUIET_AT(inb, t);
    if (jup && !SPUWAIT(0)) done--;
    n = JG_HEADN + vs_tick(done > JG_HEADN ? done - JG_HEADN : 0, VS_LEFT(inb, t), q, !inb);
#ifdef VS_SPU
    {                                   /* samples: what came in, straight to their place; what is there at the end counts */
        struct vsp *v = VSP;
        if (v->ring && v->cur >= 0 && v->cur < (int)v->np) {
            struct pf *f = &v->p[v->cur];
            u32 k = v->got - v->up, i = v->up;
            while (i >= v->ring) i -= v->ring;
            if (k > v->ring - i) k = v->ring - i;
            if (k > 8) k = 8;
            if (k && done == jup && SPUWAIT(0)) {
                if (!v->hits++) VS_SPUOFF();
                SPUADDR(f->addr + v->up * 2048);
                SPUWRITE((void *)(v->dst + i * 2048), k * 2048);
                v->up += k;
            }
            if (v->st == VS_END) { f->size = v->up * 2048; v->cur++; v->ring = 0; }
        }
    }
#endif
    k = JG_PERTICK;
    if (jup < JG_KMIN || (int)(JG_NSEC - jup) >= VS_LEFT(inb, t)) k = 4;    /* the voices wait for these; or late: all have to
                                                                   be there before the last tick */
    for (; k && !q && n > jup && done == jup && jup < JG_NSEC; k--) {   /* one sector a frame, never waiting for the transfer */
        SPUADDR(JG_AT(jup));
        SPUWRITE((void *)(jup < JG_HEADN ? JG_HEAD + jup * 2048 : jbuf + (jup - JG_HEADN) * 2048), 2048);
        jup++;
        if (JG_PERTICK > 1) done++;     /* (SPUWRITE waits) */
        else if (k > 1) { while (!SPUWAIT(0)) ; done++; }           /* not SPUWAIT(1): vs_cb may take the event it waits for */
    }
#ifdef JGDBG2
    if (!keyed && done >= JG_KMIN && (u32)(VSYNC(-1) - jt0) >= JG_KON) {
        volatile u16 *r = (volatile u16 *)0x1f801d80u, *vv = (volatile u16 *)0x1f801c00u + JG_V0 * 8;
        VSP->hits = r[0x30 / 2] | (u32)r[0x32 / 2] << 16; VSP->low = r[0] | (u32)r[1] << 16;
        VSP->lowhi = vv[0] | (u32)vv[1] << 16; VSP->rel = r[0x2a / 2];
    }
#endif
    if (!keyed && done >= JG_KMIN && (u32)(VSYNC(-1) - jt0) >= JG_KON) { jg_keyon(); keyed = 1; }
    if (VS_LEFT(inb, t) <= 1 && jup < JG_NVOICE) {      /* the last tick, and the drive was too late: the voices would run past */
        if (keyed) jg_keyoff();                         /* what is there, the left one into the right one's copy (the jingle once */
        keyed = 1;                                      /* more, softly).  Nor may the callback start them later */
    }
#ifdef JGDBG
    {                                   /* (debug builds) per tick: voice JG_V0's envelope, uploads, reader step */
        u32 *d = (u32 *)JGDBG, i = d[0] < 250 ? ++d[0] : 0;
#ifdef VS_PRE2MB
        if (i) d[i] = (u32)*(volatile u16 *)(0x1f801c0cu + 16u * JG_V0) | (u32)*(volatile u16 *)(0x1f801c0eu + 16u * JG_V0) << 16;
        if (i >= 20 && i < 45) d[180 + i] = jup | done << 8 | n << 16 | (u32)VSP->cur << 24;
#else
        if (i) d[i] = (u32)*(volatile u16 *)(0x1f801c0cu + 16u * JG_V0) | jup << 16 | VSP->st << 24 | (u32)q << 28 | (u32)inb << 29;
#endif
    }
#endif
}
#endif
