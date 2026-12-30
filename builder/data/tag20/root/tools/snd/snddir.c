/* XvSF tag hack 1.2: the sound directory's code (runs at DIRBUF + CODEOFF, see snd.h), called by snd_list (sndres.c)
 * with the battle loader's character list and its bank list buffer (bk[0] = XS_MAIN, bk[1..4] = characters, -1 none).
 *  - one bank per character (char 0x12 = Chun-Li's bank 0x0b), partners included (stock: HELP banks)
 *  - 8 MB when the 8 MB build's ap8ready() says so and the module will take this battle (ap8mod.c mod_eff's boss rule)
 *  - of the candidates (XS_MAIN level, character level) whose VB bytes fit the sample area (2 MB 0x1010..stash2, the
 *    stash at the SPU top; 8 MB 0x1010..0x7fff0, the stash in main RAM) the one of the lowest rank, the most bytes
 *    among equal ranks
 *  - 2 MB: from there every bank its own level (find() below)
 *  - TAG OFF (EX OPTIONS): as on the original disc the partners bring their HELP banks only, everything else is lossless
 *    and the ROUND n voices are a sixth bank (OFFBANK below)
 *  - id-list overrides for the load, the bank loader with vh_w / vb_w active, then the lists back */
#include "snd.h"
#define SEC(s) __attribute__((section(s)))

#ifdef VOFF
/* 1.5 load time (--voxoff, docs/LOADTIME.md): the bank loader 0x8004cb18 first waits until no keyed-off voice is still
 * audible (SpuGetKeyStatus 2 = released, ADSR volume not 0) - up to a second for a slow release tail.  Here, before it:
 * every voice the wait would wait for - not in libspu's key mask 0x80020830 (libsnd's notes are not in it either), noise
 * voices included (the --rdfix stub's work, GitHub #15: a Raging Demon's noise voice) - gets release mode linear, rate
 * shift 0, then KOFF; noise mode is cleared.  Its tail ends within two samples, the wait finds silence at once.  Voices
 * in the mask are left alone (the wait ignores them too); the next key-on writes ADSR again from the bank. */
#define SPUV ((volatile u16 *)0x1f801c00u)
#define SPUR ((volatile u16 *)0x1f801d80u)
static void voices_off(void)
{
    u32 non = SPUR[0x14 / 2] | (u32)SPUR[0x16 / 2] << 16, on = *(volatile u32 *)0x80020830u & ~non, off = 0;
    int k;
    for (k = 0; k < 24; k++, on >>= 1) {
#ifdef JGLO
        if ((u32)SPUV[k * 8 + 3] - (JGLO >> 3) < ((JGHI - JGLO) >> 3)) continue;   /* the VS jingle (--vscut, docs/JINGLE.md) */
#endif
        if (!(on & 1)) { SPUV[k * 8 + 5] = SPUV[k * 8 + 5] & ~0x3fu; off |= 1u << k; }   /* ADSR2: release linear, shift 0 */
    }
    SPUR[0x0c / 2] = (u16)off; SPUR[0x0e / 2] = (u16)(off >> 16);       /* KOFF them (noise voices included) */
    SPUR[0x14 / 2] = 0; SPUR[0x16 / 2] = 0;                               /* NON = 0 */
}
#endif

#ifdef JGLO
/* --vscut (tools/jingle/xvjg.py, docs/JINGLE.md): the VS jingle may still play from SPU JGLO.. and the NOW LOADING doors'
 * bang from JGTH..JGHI when the bank loader starts.  During BANKLOAD their voices count as libspu's (key mask): the silence
 * wait does not wait for them; and SpuWrite's entry goes through jg_spuw: an upload over the jingle waits for its end.  The
 * bang rings much longer: its place is among the samples that come in the fight intro (-DDEFER), which are left out here;
 * for the teams where it is not, it fades out while everything below it goes up. */
#define KMASK       (*(volatile u32 *)0x80020830u)
#define SPUW        ((volatile u32 *)0x80011668u)          /* SpuWrite: addiu sp,sp,-0x18 / sw s0,0x10(sp) */
#define TSA         (*(volatile u16 *)0x800207e0u)         /* libspu transfer address >> TSHIFT */
#define TSHIFT      (*(volatile u32 *)0x800207f0u)
static u32 jg_mask(u32 lo, u32 hi)                              /* the voices that still sound from there */
{
    u32 m = 0;
    int k;
    for (k = 0; k < 24; k++)
        if (SPUV[k * 8 + 6] && (u32)SPUV[k * 8 + 3] - (lo >> 3) < ((hi - lo) >> 3)) m |= 1u << k;
    return m;
}
static void spuw_to(u32 a, u32 b) { SPUW[0] = a; SPUW[1] = b; FLUSHCACHE(); }
static u32 spufp __attribute__((section(".data"))) = 1;         /* (UNIT, VSPRE) bytes of the merged block the VS screen's
                                                                   reader put into sound RAM: from the front, no gap */
static u32 keep __attribute__((section(".data"))) = 1;          /* (DEFER) the merged block's samples from here on come later */
void jg_wait(u32 *buf)                                          /* SpuWrite's arguments: the source, bytes */
{
    u32 a = (u32)TSA << TSHIFT, k, m;
    if (keep > a && keep < a + buf[1] && a == SAMPLES && buf[0] == *(u32 *)0x8003d130u) {
        buf[1] = keep - a;
        if (spufp >= buf[1]) { a = 0; spufp = 0; TSA = 0; buf[1] = 64; }     /* all there: 64 bytes into the capture buffer */
    }
    if (spufp && a == SAMPLES && buf[0] == *(u32 *)0x8003d130u) {       /* the block: without them */
        if (spufp == buf[1]) spufp -= 64;                       /* all there (the last bank's samples come in the fight intro) */
        TSA = (a + spufp) >> TSHIFT;
        a += spufp; buf[1] -= spufp;
        spufp = 0;
    }
    if (a < JGHI && a + buf[1] > JGLO) {
        while (jg_mask(JGLO, JGTH)) ;
        if (a + buf[1] > JGTH && (m = jg_mask(JGTH, JGHI))) {
            for (k = 0; k < 24; k++) if (m >> k & 1) SPUV[k * 8 + 5] = (SPUV[k * 8 + 5] & ~0x3fu) | 12;     /* release: 11 frames */
            SPUR[0x0c / 2] = (u16)m; SPUR[0x0e / 2] = (u16)(m >> 16);
            if (a < JGTH) {
                k = (JGTH - a) & ~63u;                          /* (SpuWrite moves whole 64-byte blocks) */
                SPUADDR(a); SPUWRITE((void *)buf[0], k); SPUWAIT(1);
                a += k; buf[0] += k; buf[1] -= k;
                SPUADDR(a);
            }
            while (jg_mask(JGTH, JGHI)) ;
        }
    }
}
void jg_spuw(void);
__asm__(".text\n.globl jg_spuw\njg_spuw:\n"
        "  .set noreorder\n"
        "  addiu $sp,$sp,-32\n  sw $ra,28($sp)\n  sw $a0,16($sp)\n  sw $a1,20($sp)\n  jal jg_wait\n  addiu $a0,$sp,16\n"
        "  lw $a1,20($sp)\n  lw $a0,16($sp)\n  lw $ra,28($sp)\n  addiu $sp,$sp,32\n"
        "  addiu $sp,$sp,-0x18\n  j 0x80011670\n  sw $s0,0x10($sp)\n  .set reorder\n");
#endif

#ifdef UNIT
/* Load time (docs/LOADTIME.md 18): one read per bank.  The bank loader reads the five VH files, then the five VB files:
 * ten reads, ten seeks.  On the disc every 2 MB level's VH follows its own VB (sndpatch.disc_items, whole sectors), so
 * VB + VH come in one read: the VB to its final place in the merged sample block (*0x8003d130 + the VBs before it), the
 * VH behind it, merged from there at once; the next bank's read takes that room.  For the time of BANKLOAD:
 *   the VH step's call -> uvh (reads the unit, then the game's merge with the VH's place as its buffer),
 *   the merge's own file read 0x8004d450 -> uld (nothing to read, the VH's size),
 *   the VB step's call -> uvb (already in place: the running size).
 * -DVHPACK: no VH is read, all of them (every 2 MB level) are in the directory (struct vhp) and are unpacked behind the VB.
 * -DDEFER: a partner is not heard before the fight phase.  Of a partner with a bank of his own only the VH is read here;
 * his VB file goes into SNDJOB and is read and uploaded in the fight intro (tools/tagload/defer.c, same conditions). */
#define D130    (*(u32 *)0x8003d130u)
#define BLOCKAT  (*(volatile u8 *)0x80042781u == 8 ? 0x8013e000u : 0x80136000u)     /* (VSPRE) behind this stage's VSn.SCR (stage 8
                                                       reads it 0x8000 higher, tools/jingle/xvjg.py); the select's heap, dead by now */
#define BLOCKEND 0x80184000u                        /* tools/jingle/xvjg.py PRE_LO2 */
#define UW      ((volatile u32 *)0x8004cd58u)       /* bank loader: jal vh_w */
#define UB      ((volatile u32 *)0x8004cdd0u)       /* jal vb_w */
#define UL      ((volatile u32 *)0x8004d450u)       /* the merge's file read: addiu sp,sp,-24 / sw ra,16(sp) */
#ifdef DEFER
#define LATE1 late = 1;
#else
#define LATE1
#endif
#define JW(op, f) ((op) << 26 | ((u32)(f) >> 2 & 0x3ffffffu))
static struct { u32 pad; struct xent x; } uent __attribute__((section(".data"), aligned(8))) = { 1, { 0, 0 } };   /* x at 4 mod 8 */
static u32 uvpos __attribute__((section(".data"))) = 1, uvhn __attribute__((section(".data"))) = 1;
#ifdef DEFER
static u32 late __attribute__((section(".data"))) = 1;          /* banks (bit) whose samples come later */
#endif
#ifdef TAGOFF
/* TAG OFF: banks 0x13..0x24 are the partners' HELP banks, 0x1b (nobody's: Apocalypse has no partner) the ROUND n voices.  The
 * disc builder pointed their entries in the game's file table to copies with the VH behind the VB (sndpatch.off_items) */
#define OFFBANK     (*(volatile u8 *)TAGOFF)
#define RNDBANK     0x1b
#define ISHELP(b)   ((u32)((b) - 0x13) < 0x13)
static struct { u32 pad; struct xent x[2]; } offe __attribute__((section(".data"), aligned(8))) = { 1, { { 0, 0 }, { 0, 0 } } };
#else
#define ISHELP(b)   0
#endif
static struct xent *ue(int b)
{
#ifdef TAGOFF
    if (ISHELP(b)) {
        const struct xent *f = (const struct xent *)FTABLE + b;
        offe.x[0] = f[0xb9]; offe.x[1] = f[0xe2];
        return offe.x;
    }
#endif
    if (b == 0x26) b = XSB;
    return DIR->e[SND_LV[b]][b];
}
#ifdef LVTAB
/* Every bank its own level (--ratemix, docs/VOICELEVELS.md).  snd_policy first finds what release 1.5 took: one level for
 * all characters, by the sizes its banks had.  From there no bank may get worse; among all sets of levels that fit, the one
 * with the least sum of squared losses wins, the common bank's counted eight times.  The samples that are uploaded before
 * the fight (all but the last bank's, -DDEFER) do not grow into the doors' bang.  The table comes from sndpatch.level_table. */
static const struct { u8 loss[3][NB], more[3][NB], most[NB]; } lvt = { { { 1 } } };     /* levels 1..3: loss; bytes / 16 a bank
                                                   of 1.5 had more; most: 2 bits per level of 1.5 (0..2), the last one as good */
static void find(const s16 *bk)
{
    struct { u32 at[6], cost[6]; int l[6], b[5], top[5]; } f;
    u32 best = ~0u, front = SAMPLES;
    int k, n = 0, b, l;
    for (k = 0; k < 5; k++) {
        b = k ? bk[k] : XSB; l = k ? snd_cl : snd_xl;
        if (b < 0) continue;
        f.b[n] = b; f.top[n++] = l < 3 ? lvt.most[b] >> 2 * l & 3 : 3;
        if (k < 4) front += DIR->e[l][b][1].size;
    }
    if (front < JGTH) front = JGTH;
    f.at[0] = SAMPLES; f.cost[0] = 0;
    f.l[k = 0] = -1;
    while (k >= 0) {
        u32 at = f.at[k], c = 0;
        l = ++f.l[k]; b = f.b[k];
        if (l > f.top[k] || (k == 4 && at > front)) { k--; continue; }
        at += DIR->e[l][b][1].size;
        if (l) c = lvt.loss[l - 1][b];
        c *= c;
        if (!k) c *= 8;
        c += f.cost[k];
        if (at > DIR->stash2 || c >= best) continue;
        f.l[++k] = -1; f.at[k] = at; f.cost[k] = c;
        if (k < n) continue;
        best = c;
        while (--k >= 0) SND_LV[f.b[k]] = f.l[k];
        k = n - 1;
    }
}
#endif
static int uld(void) { return uvhn; }
#ifdef VHPACK
/* sndpatch.py vh_pool: the VH files as LZ4 streams.  Unpacked: the reference, then the bank's VH of level 0; the bytes that
 * levels 1, 2, .. change follow its stream (sndpatch.py vh_changes) */
struct vhp { u32 sum, n; u16 ref, off[NB]; };
#define VHP ((const struct vhp *)(DIRBUF + DIRMAIN))
static void rz_decode(const u8 **pip, u8 **pop, const u8 *lim, u8 *oe);
static __attribute__((noinline)) u32 wsum(const u32 *p, u32 n)
{
    u32 s = 0;
    while (n--) s += *p++;
    return s;
}
#ifdef VSPRE
static u32 rz_vb(u32 msf, u32 at, int use);
#define INTTOPOS    ((u8 *(*)(int, u8 *))0x80012d3cu)
#define POSTOINT    ((int (*)(u8 *))0x80012e40u)
#endif
static int vhok(void)
{
    const u32 *p = &VHP->sum;
    return p[1] <= (DIRSIZE - DIRMAIN) / 4 && wsum(p + 2, p[1]) == p[0];
}
static u32 vhget(int b, u32 lev, u32 size, u32 to)       /* -> where the VH is, in to .. to + ref + a VH */
{
    const u8 *ip = (const u8 *)(VHP + 1);
    u8 *op = (u8 *)to;
    to += VHP->ref;
    rz_decode(&ip, &op, (const u8 *)~0u, (u8 *)to);
    ip = (const u8 *)VHP + VHP->off[b];
    rz_decode(&ip, &op, (const u8 *)~0u, (u8 *)(to + size));
    while (lev--) {
        u32 n;
        for (op = (u8 *)to; (n = *ip++); ) {
            if (n == 255) { op += *ip++ << 7; continue; }
            op += n;
            *op = *ip++;
        }
    }
    return to;
}
#endif
static int uvh(int idx, int hsize)
{
    struct xent *e = ue(idx - 0xb9);
    u32 base = D130, at, g = 0, n;
#ifdef VSPRE
    u32 front = uvpos == spufp;                 /* every sample before this bank is in sound RAM already */
    if (front) {
        g = rz_vb(e[1].msf, SAMPLES + uvpos, 1);   /* and of this one the first g bytes (whole sectors, or all) */
        if (g > e[1].size) g = e[1].size;
        spufp += g;
        if (g) INTTOPOS(POSTOINT((u8 *)&e[1].msf) + (g >> 11), (u8 *)&uent.x.msf);
    }
    at = base + uvpos + g - spufp;              /* the block in RAM starts with what is missing */
#else
    at = base + uvpos;
#endif
    n = (e[1].size - g + 2047) & ~2047u;
    if (!g) uent.x.msf = e[1].msf;
    uent.x.size = n + e[0].size;
#ifdef DEFER
    if (late >> (idx - 0xb9) & 1 && idx - 0xb9 < 0x20) {
        struct sndjob *j = SNDJOB + (SNDJOB->size != 0);
        j->msf = e[1].msf; j->size = e[1].size >> 4; j->at = uvpos >> 4;
        uent.x = e[0]; n = 0;
#ifdef VSPRE
        if (front) { at = base; spufp = uvpos + e[1].size; }    /* (nothing to bring) */
#endif
    }
#endif
#ifdef VHPACK
    if (!ISHELP(idx - 0xb9) && vhok()) {
        int b = idx - 0xb9;
        if (n) { n = uent.x.size = e[1].size - g; LOADFILE(FAKE(&uent.x), (void *)at); }
        if (b == 0x26) b = XSB;
        n = vhget(b, SND_LV[b], e[0].size, at + n) - at;
    } else
#endif
    LOADFILE(FAKE(&uent.x), (void *)at);
    uvpos += e[1].size; uvhn = e[0].size;
    D130 = at + n;
    hsize = MERGE(0, hsize);
    D130 = base;
    return hsize;
}
static int uvb(int idx, int size) { return size + ue(idx - 0xe2)[1].size; }
static void unitload(s16 *bk, u32 nb)                          /* nb: the banks in the list */
{
    u32 a = UW[0], b = UB[0], d130 = D130;
#ifdef DEFER
    u32 prid, i;
    s16 *id = IDS;
    __asm__("mfc0 %0, $15" : "=r"(prid));
    late = 0;
    if (nb == 5 && !*(volatile u32 *)0x80010008u && *(volatile u8 *)0x800421adu != 3 && prid != 0x200) {
        for (i = 0; i < 4 && id[i] != 0x10; i++) ;
        if (i == 4) {
            u32 m = 0;
            for (i = 0; i < 4; i += 2) { u32 c = id[i] >> 1; m |= 1u << (c == 0x12 ? 0x0b : c); }
            for (i = 2; i < 5; i += 2) if (bk[i] >= 0) late |= 1u << bk[i];
            late &= ~m;
        }
    }
    if (bk[4] < 0 && bk[2] >= 0 && late >> bk[2] & 1) { s16 t = bk[2]; bk[2] = bk[3]; bk[3] = t; }      /* what comes later last */
    {
        u32 pos = 0;
        for (i = 0; i < nb; i++) if (bk[i] >= 0) { pos += ue(bk[i])[1].size; if (!(late >> bk[i] & 1 && bk[i] < 0x20)) keep = SAMPLES + ((pos + 63) & ~63u); }
        if (!late) keep = 1;
    }
#endif
    uvpos = 0;
#ifdef VSPRE
    {                                           /* the block's place: above the stage picture the VS screen left where the */
        u32 pos = 0, in = 0, top = 0;           /* load will decode it, when it fits below the other files */
        for (i = 0; i < nb; i++) {
            u32 n;
            if (bk[i] < 0) continue;
            n = ue(bk[i])[1].size;
            if (in == pos) {
                u32 g = late >> bk[i] & 1 && bk[i] < 0x20 ? n : rz_vb(ue(bk[i])[1].msf, SAMPLES + pos, 0);
                in += g < n ? g : n;
            }
            pos += n;
            if (!(late >> bk[i] & 1 && bk[i] < 0x20)) top = pos - in;
        }
        if (top + 0x5000 <= BLOCKEND - BLOCKAT) D130 = BLOCKAT;
    }
#endif
    UW[0] = JW(3, uvh); UB[0] = JW(3, uvb); UL[0] = JW(2, uld); UL[1] = 0;
    FLUSHCACHE();
    BANKLOAD(bk);
    D130 = d130;
    UW[0] = a; UB[0] = b; UL[0] = 0x27bdffe8u; UL[1] = 0xafbf0010u;
    uent.x.msf = uent.x.size = 0; uvpos = uvhn = keep = 1; LATE1      /* as on the disc: rdz() sums the directory again */
    FLUSHCACHE();
}
#define BLOAD(bk) (is8 ? BANKLOAD(bk) : unitload(bk, 5))
#ifdef TAGOFF
static __attribute__((noinline)) void nbanks(u32 n)             /* the bank loader's three loops count to five */
{
    *(volatile u32 *)0x8004cc54u = *(volatile u32 *)0x8004cd74u = *(volatile u32 *)0x8004cdecu = 0x28420000u | n;
    FLUSHCACHE();
}
static void offload(s16 *bk, int is8)
{
    nbanks(6);
    if (is8) BANKLOAD(bk);                                      /* (sndres.S vh_w: these banks by their file number) */
    else unitload(bk, 6);
    offe.x[0].msf = offe.x[0].size = offe.x[1].msf = offe.x[1].size = 0;    /* as on the disc: rdz() sums the directory again */
    nbanks(5);
}
#undef BLOAD
#define BLOAD(bk) (off ? offload(six, is8) : is8 ? BANKLOAD(bk) : unitload(bk, 5))
#endif
#else
#define BLOAD(bk) BANKLOAD(bk)
#endif

/* ch = 0: only the choice (SND_LV) for a 2 MB battle, for the VS screen's reader (tools/jingle/xvjg.c pre_banks) */
SEC(".text.entry") void snd_policy(s16 *ch, s16 *bk)
{
    struct sdir *d = DIR;
    u32 keep[NOVR], lim, best;
    u16 *cand;
    int k, i, pick = 0, is8 = 0;
#ifdef TAGOFF
    s16 six[6];
    int off = OFFBANK == 1;
#endif
#ifdef DEFER
    if (ch) SNDJOB[0].size = SNDJOB[1].size = 0;
#endif
    for (k = 1; k < 5; k++) {
        int c = bk[k];
        if (c == 0x12) c = 0x0b;
        for (i = 1; i < k; i++) if (bk[i] == c) c = -1;
        bk[k] = c;
    }
    if (ch && ap8fn && ap8fn()) {
        s16 *id = IDS;
        int boss = id[0] == 0x10 || id[1] == 0x10 || id[2] == 0x10 || id[3] == 0x10;
        is8 = !boss || (id[2] == 0x10 && id[0] != 0x10 && id[1] != 0x10 && ch[0] >= 0 && ch[2] == 8 && ch[3] < 0);
    }
#ifdef TAGOFF
    if (off) {                                      /* there is always room for them (sndpatch.off_check) */
        six[0] = 0x26; six[1] = bk[1]; six[2] = bk[3]; six[3] = RNDBANK;
        for (k = 2; k < 5; k += 2) six[3 + k / 2] = bk[k] < 0 ? -1 : bk[k] + 0x13;
        snd_xl = snd_cl = is8 ? 4 : 0;
        for (k = 0; k < NB; k++) SND_LV[k] = 0;
        if (!ch) return;
        goto chosen;
    }
#endif
    lim = (is8 ? TOP8 : d->stash2) - SAMPLES;
    cand = is8 ? d->cand8 : d->cand2;
    for (i = 0, best = 0xffffffffu; i < 16 && cand[i] != 0xffff; i++) {
        u32 t, z, xl = cand[i] >> 4 & 15, cl = cand[i] & 15;
        t = z = d->e[xl][XSB][1].size;
#ifdef LVTAB
        if (!is8 && xl) t += lvt.more[xl - 1][XSB] << 4;
#endif
        for (k = 1; k < 5; k++)
            if (bk[k] >= 0) {
                u32 n = d->e[cl][bk[k]][1].size;
                if (!n) z = 0;
#ifdef LVTAB
                if (!is8 && cl) n += lvt.more[cl - 1][bk[k]] << 4;
#endif
                t += n;
            }
        t = (u32)(cand[i] >> 8) << 20 | (0xfffffu - t);      /* rank, then the most bytes (t < 1 MB) */
        if (z && (0xfffffu - (t & 0xfffffu)) <= lim && t < best) { best = t; pick = i; }
    }
    if (best == 0xffffffffu) pick = i - 1;          /* nothing fits: the last (smallest) candidate */
    snd_xl = cand[pick] >> 4 & 15; snd_cl = cand[pick] & 15;
#ifdef UNIT
    if (!is8) {
#ifdef LVTAB
        find(bk);
#else
        for (k = 0; k < XSB; k++) SND_LV[k] = snd_cl;
        SND_LV[XSB] = snd_xl;
#endif
        if (!ch) return;
    }
#endif
#ifdef TAGOFF
chosen:
#endif
    stashbase = is8 ? d->stash8 : d->stash2;
    for (i = 0; i < (int)d->novr; i++) {
        struct ovr *o = &d->o[i];
        keep[i] = LISTS[o->bank];
        if (o->levmask >> (o->bank == 0x26 ? snd_xl : snd_cl) & 1) LISTS[o->bank] = DIRBUF + o->off;
    }
#ifdef VOFF
    voices_off();
#endif
#ifdef JGLO
    {
        u32 jm = jg_mask(JGLO, JGHI) & ~KMASK;
        KMASK |= jm;
        spufp = 0;
        spuw_to(0x08000000u | ((u32)jg_spuw >> 2 & 0x3ffffffu), 0);
        snd_on = 1;
        BLOAD(bk);
        snd_on = 0;
        KMASK &= ~jm;
        spufp = 1;
        spuw_to(0x27bdffe8u, 0xafb00010u);
    }
#else
    snd_on = 1;
    BLOAD(bk);
    snd_on = 0;
#endif
    while (--i >= 0) LISTS[d->o[i].bank] = keep[i];
}

#ifdef RDZ
#include "rdzx.c"                  /* 2 MB load time: compressed copies (--rdz, tools/rdzpatch.py) */
#endif
