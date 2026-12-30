/* SPU jingle player, shared by the games (docs/JINGLE.md).  Include after the game's typedefs (u8 / u16 / u32).
 *
 * The VS jingle's XA units, repacked into SPU ADPCM blocks at build time (common/jingle/xa2spu.py), sit at JG_SPU in SPU
 * RAM: left channel, then right at JG_SPU + JG_STRIDE (JG_NBL blocks each, the last block flagged end + mute).  On the disc
 * the two channels alternate sector by sector (xa2spu.interleave): jg_stream reads them in one command and uploads each
 * sector as soon as it is in RAM, so the voices can start long before the read ends.  jg_keyon() starts them on
 * JG_NV voices per channel from JG_V0 (left voices first) at JG_PITCH, volume = the CD input volume register times the
 * game's XA mix JG_MIX / 0x80 (the XA path's gain; JG_NV = 2 when it is above one voice's 0x3fff), no envelope (fastest
 * attack, sustain at the top), reverb / noise / FM off.  The voices are not in libspu's key mask: the games' "wait until
 * no voice is audible" loops before a bank upload wait for the jingle's end. */
#define JGV ((volatile u16 *)0x1f801c00u)
#define JGR ((volatile u16 *)0x1f801d80u)

static int jg_pops(void)
{
#ifdef POPS_FORCE
    return 1;
#else
    u32 p;
    __asm__ volatile ("mfc0 %0, $15" : "=r" (p));
    return p == 0x200;                          /* PS2 POPS: the stock XA path */
#endif
}

static void jg_keyon(void)
{
    u32 m = 0, cl = JGR[0x30 / 2], cr = JGR[0x32 / 2], vl, vr;
    int k;
    if (cl & 0x8000) cl = 0;                    /* (a negative / sweep CD volume: none of the games uses one) */
    if (cr & 0x8000) cr = 0;
    vl = cl * JG_MIX / 256 / JG_NV; vr = cr * JG_MIX / 256 / JG_NV;
    if (vl > 0x3fff) vl = 0x3fff;
    if (vr > 0x3fff) vr = 0x3fff;
    for (k = 0; k < 2 * JG_NV; k++) {
        volatile u16 *v = JGV + (JG_V0 + k) * 8;
        int right = k >= JG_NV;
        m |= 1u << (JG_V0 + k);
        v[0] = right ? 0 : vl;
        v[1] = right ? vr : 0;
        v[2] = JG_PITCH;
        v[3] = (JG_SPU + (right ? JG_STRIDE : 0)) >> 3;
        v[4] = 0x00ff;                          /* attack linear, fastest; decay slowest, sustain level top (the decay step
                                                   is checked after it is applied: a fast decay would end at half level) */
        v[5] = 0x5fc0;                          /* sustain rate 0x7f (no change, the games' own value); release linear, fastest */
        v[7] = (JG_SPU + (right ? JG_STRIDE : 0)) >> 3;
    }
    JGR[0x10 / 2] &= ~m; JGR[0x12 / 2] &= ~(m >> 16);       /* FM */
    JGR[0x14 / 2] &= ~m; JGR[0x16 / 2] &= ~(m >> 16);       /* noise */
    JGR[0x18 / 2] &= ~m; JGR[0x1a / 2] &= ~(m >> 16);       /* reverb */
    JGR[0x08 / 2] = m; JGR[0x0a / 2] = m >> 16;             /* key on, one write per half: both channels on the same tick */
}

/* off, at once (their release is the fastest) */
static inline void jg_keyoff(void)
{
    u32 m = ((1u << 2 * JG_NV) - 1) << JG_V0;
    JGR[0x0c / 2] = m; JGR[0x0e / 2] = m >> 16;
}

#ifndef JG_BG
/* 1 while a jingle voice is still sounding (its envelope above 0) */
static int jg_busy(void)
{
    int k;
    for (k = 0; k < 2 * JG_NV; k++)
        if (JGV[(JG_V0 + k) * 8 + 6] && (u32)JGV[(JG_V0 + k) * 8 + 3] - (JG_SPU >> 3) < JG_STRIDE / 4) return 1;
    return 0;
}

/* Read the JG_NSEC sectors at loc (BCD m, s, f) to JG_BUF in one command (the game's libcd sequence), upload every sector
 * to its channel's place as soon as it is surely in RAM (the count CdReadSync(1) gives, one sector held back), and key
 * the voices on at vblank t0 + JG_KON - or later, once the first JG_KMIN sectors are up.  Returns when all is uploaded.
 * The caller draws nothing meanwhile (no GPU DMA while the CD DMA runs).  Game macros: JG_CDCONTROL / JG_CDSYNC /
 * JG_CDREAD / JG_CDREADSYNC (libcd), JG_SPUPUT(spu, src, n) (upload and wait), JG_VCOUNT() (vblank counter). */
static void jg_stream(const u8 *loc, u32 t0)
{
    u8 res[8];
    int done, keyed = 0, r;
    for (;;) {
        for (;;) {
            if (!JG_CDCONTROL(2, (u8 *)loc, res)) continue;
            JG_CDSYNC(0, res);
            if (JG_CDREAD(JG_NSEC, (u8 *)JG_BUF, 0x80)) break;
        }
        done = 0;
        do {
            int av;
            r = JG_CDREADSYNC(1, res);
            if (r < 0) break;
            av = r ? JG_NSEC - r - 1 : JG_NSEC;
            for (; done < av; done++)
                JG_SPUPUT(JG_SPU + (done & 1) * JG_STRIDE + (done >> 1) * 2048, (u8 *)JG_BUF + done * 2048, 2048);
            if (!keyed && done >= JG_KMIN && (u32)(JG_VCOUNT() - t0) >= JG_KON) { jg_keyon(); keyed = 1; }
        } while (r > 0 || done < JG_NSEC);
        if (r >= 0) break;
        if (keyed) { JGR[0x0c / 2] = (u16)(((1u << 2 * JG_NV) - 1) << JG_V0); JGR[0x0e / 2] = (u16)((((1u << 2 * JG_NV) - 1) << JG_V0) >> 16); keyed = 0; }
    }
    while (!keyed && (u32)(JG_VCOUNT() - t0) < JG_KON) ;
    if (!keyed) jg_keyon();
}
#endif
