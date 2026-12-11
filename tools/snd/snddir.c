/* XvSF tag hack 1.2: the sound directory's code (runs at DIRBUF + CODEOFF, see snd.h), called by snd_list (sndres.c)
 * with the battle loader's character list and its bank list buffer (bk[0] = XS_MAIN, bk[1..4] = characters, -1 none).
 *  - one bank per character (char 0x12 = Chun-Li's bank 0x0b), partners included (stock: HELP banks)
 *  - 8 MB when the 8 MB build's ap8ready() says so and the module will take this battle (ap8mod.c mod_eff's boss rule)
 *  - of the candidates (XS_MAIN level, character level) whose VB bytes fit the sample area (2 MB 0x1010..stash2, the
 *    stash at the SPU top; 8 MB 0x1010..0x7fff0, the stash in main RAM) the one of the lowest rank, the most bytes
 *    among equal ranks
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
/* --vscut (tools/jingle/xvjg.py, docs/JINGLE.md): the VS jingle may still play from SPU JGLO..JGHI on voices JGV0 / +1
 * when the bank loader starts.  During BANKLOAD its voices count as libspu's (key mask): the silence wait does not wait
 * for them; and SpuWrite's entry goes through jg_spuw: an upload that overlaps the jingle's range waits for its end. */
#define KMASK       (*(volatile u32 *)0x80020830u)
#define SPUW        ((volatile u32 *)0x80011668u)          /* SpuWrite: addiu sp,sp,-0x18 / sw s0,0x10(sp) */
#define TSA         (*(volatile u16 *)0x800207e0u)         /* libspu transfer address >> TSHIFT */
#define TSHIFT      (*(volatile u32 *)0x800207f0u)
static u32 jg_mask(void)
{
    u32 m = 0;
    int k;
    for (k = JGV0; k < JGV0 + 2; k++)
        if (SPUV[k * 8 + 6] && (u32)SPUV[k * 8 + 3] - (JGLO >> 3) < ((JGHI - JGLO) >> 3)) m |= 1u << k;
    return m;
}
void jg_wait(void *buf, u32 n)
{
    u32 a = (u32)TSA << TSHIFT;
    if (a < JGHI && a + n > JGLO) while (jg_mask()) ;
}
void jg_spuw(void);
__asm__(".text\n.globl jg_spuw\njg_spuw:\n"
        "  .set noreorder\n"
        "  addiu $sp,$sp,-16\n  sw $ra,12($sp)\n  sw $a0,8($sp)\n  jal jg_wait\n  sw $a1,4($sp)\n"
        "  lw $a1,4($sp)\n  lw $a0,8($sp)\n  lw $ra,12($sp)\n  addiu $sp,$sp,16\n"
        "  addiu $sp,$sp,-0x18\n  j 0x80011670\n  sw $s0,0x10($sp)\n  .set reorder\n");
#endif

SEC(".text.entry") void snd_policy(s16 *ch, s16 *bk)
{
    struct sdir *d = DIR;
    u32 keep[NOVR], lim, best;
    u16 *cand;
    int k, i, pick = 0, is8 = 0;
    for (k = 1; k < 5; k++) {
        int c = bk[k];
        if (c == 0x12) c = 0x0b;
        for (i = 1; i < k; i++) if (bk[i] == c) c = -1;
        bk[k] = c;
    }
    if (ap8fn && ap8fn()) {
        s16 *id = IDS;
        int boss = id[0] == 0x10 || id[1] == 0x10 || id[2] == 0x10 || id[3] == 0x10;
        is8 = !boss || (id[2] == 0x10 && id[0] != 0x10 && id[1] != 0x10 && ch[0] >= 0 && ch[2] == 8 && ch[3] < 0);
    }
    lim = (is8 ? TOP8 : d->stash2) - SAMPLES;
    cand = is8 ? d->cand8 : d->cand2;
    for (i = 0, best = 0xffffffffu; i < 16 && cand[i] != 0xffff; i++) {
        u32 t, z, xl = cand[i] >> 4 & 15, cl = cand[i] & 15;
        t = z = d->e[xl][XSB][1].size;
        for (k = 1; k < 5; k++)
            if (bk[k] >= 0) { u32 n = d->e[cl][bk[k]][1].size; t += n; if (!n) z = 0; }
        t = (u32)(cand[i] >> 8) << 20 | (0xfffffu - t);      /* rank, then the most bytes (t < 1 MB) */
        if (z && (0xfffffu - (t & 0xfffffu)) <= lim && t < best) { best = t; pick = i; }
    }
    if (best == 0xffffffffu) pick = i - 1;          /* nothing fits: the last (smallest) candidate */
    snd_xl = cand[pick] >> 4 & 15; snd_cl = cand[pick] & 15;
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
        u32 jm = jg_mask();
        if (jm) {
            KMASK |= jm;
            SPUW[0] = 0x08000000u | ((u32)jg_spuw >> 2 & 0x3ffffffu); SPUW[1] = 0;
            FLUSHCACHE();
        }
        snd_on = 1;
        BANKLOAD(bk);
        snd_on = 0;
        if (jm) {
            KMASK &= ~jm;
            SPUW[0] = 0x27bdffe8u; SPUW[1] = 0xafb00010u;
            FLUSHCACHE();
        }
    }
#else
    snd_on = 1;
    BANKLOAD(bk);
    snd_on = 0;
#endif
    while (--i >= 0) LISTS[d->o[i].bank] = keep[i];
}

#ifdef RDZ
#include "rdzx.c"                  /* 2 MB load time: compressed copies (--rdz, tools/rdzpatch.py) */
#endif
