/* --vscut upload guard (docs/JINGLE.md): an SPU upload that overlaps the VS jingle's range JGLO..JGHI waits until its
 * voices (JGV0 .. JGV0 + JGVN - 1, recognised by their start address in the range) are silent (JG_WAIT; JG_HIT asks
 * without waiting, for code that can retry later).  Without JGLO: nothing. */
#ifdef JGLO
/* 1 while an upload to a .. a + n would overwrite the jingle that is still sounding */
static int jg_hit(unsigned a, unsigned n)
{
    int k;
    if (a >= JGHI || a + n <= JGLO) return 0;
    for (k = JGV0; k < JGV0 + JGVN; k++) {
        volatile unsigned short *v = (volatile unsigned short *)0x1f801c00u + k * 8;
        if (v[6] && (unsigned)v[3] - (JGLO >> 3) < ((JGHI - JGLO) >> 3)) return 1;
    }
    return 0;
}
static void jg_wait(unsigned a, unsigned n)
{
    while (jg_hit(a, n)) ;
}
#define JG_WAIT(a, n) jg_wait((a), (n))
#define JG_HIT(a, n) jg_hit((a), (n))
#else
#define JG_WAIT(a, n) ((void)0)
#define JG_HIT(a, n) 0
#endif
