/* --stagez (stagez.py), --blkz (blkz.py): LZ4 block stream at ip -> op .. oe, forwards; the output may run over input already
 * used.  Returns the end of the stream. */
#ifndef STAGEZ_FN
#define STAGEZ_FN
typedef unsigned int u32;
typedef unsigned char u8;
#endif
typedef struct { u32 v; } __attribute__((packed, may_alias)) uw;

STAGEZ_FN const u8 *stagez(const u8 *ip, u8 *op, u8 *oe)
{
    while (op < oe) {
        u32 t = *ip++, n = t >> 4, b, off;
        const u8 *m;
        if (n == 15) do { b = *ip++; n += b; } while (b == 255);
        for (; n >= 4; n -= 4, op += 4, ip += 4) ((uw *)op)->v = ((const uw *)ip)->v;
        while (n--) *op++ = *ip++;
        if (op >= oe) break;
        off = ip[0] | ip[1] << 8;
        ip += 2;
        n = (t & 15) + 4;
        if ((t & 15) == 15) do { b = *ip++; n += b; } while (b == 255);
        m = op - off;
        if (off >= 4)
            for (; n >= 4; n -= 4, op += 4, m += 4) ((uw *)op)->v = ((const uw *)m)->v;
        while (n--) *op++ = *m++;
    }
    return ip;
}
