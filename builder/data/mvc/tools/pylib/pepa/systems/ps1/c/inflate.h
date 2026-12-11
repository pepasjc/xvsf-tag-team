/* inflate.h: raw DEFLATE (RFC 1951) decoder for PS1 hook blobs.
 *
 * inflate.c (table build, stored/fixed/dynamic block headers) + inflate_asm.S
 * (hand-tuned R3000 symbol/match loop). The output buffer is the window; the
 * input may still be streaming in from the CD: the caller supplies in_more().
 *
 * PS1 contract (inflate_asm.S):
 *   scratchpad 0x1F800000: +0x000 u16 lfast[256] (lfb = 8), +0x200 u16 dfast[64]
 *   (dfb = 6), +0x280 u32 ltab[29], +0x2F4 u32 dtab[30] (copy inflate_ldtabs there)
 *   InflateSm (0x1C0 bytes) at INFLATE_SM_ADDR; tb->lsub (640 u16) is required
 *   (the asm loop walks the 2nd-level subtables). See chronoplus hooks.c
 *   stream_inflate(): save the scratchpad, copy the tables, inflate, restore.
 *   HOST_TEST: pass lsub = 0 (the C loop falls back to bit-by-bit decoding).
 * Build with -DHOST_TEST for a portable C-only version (host unit tests).
 */
#ifndef PEPA_INFLATE_H
#define PEPA_INFLATE_H
#include "inflate_cfg.h"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

/* inflate's direct lookup tables: lfast 1 << lfb entries (lfb >= 7), dfast
 * 1 << dfb, lsym 288, lsub 640 (2nd-level subtables for codes > lfb bits). */
typedef struct {
    u16 *lfast, *dfast, *lsym, *lsub;
    int lfb, dfb;
} Tabs;

/* Supplied by the caller: wait until input past p has arrived, return the
 * new limit (everything before it plus 16 bytes is present). */
const u8 *in_more(const u8 *p);

/* Returns the number of bytes written, or -1 on a corrupt stream. */
int inflate(u8 *out, const u8 *in, const u8 *lim, const Tabs *tb);

#ifndef HOST_TEST
extern const u32 inflate_ldtabs[59];   /* LT(base,extra) x29 + DT(base,extra) x30 */
#endif
#endif
