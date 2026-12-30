/* LZ4 block decoder of the compressed copies (rdzx.c: the 2 MB mode's, tools/ap8/stream.h: the 8 MB mode's strips) */
typedef struct { u32 v; } __attribute__((packed, may_alias)) uw;

/* LZ4 block sequences from *pip to *pop until oe, starting a sequence only below lim; op <= ip (in place) */
static __attribute__((optimize("O2"))) void rz_decode(const u8 **pip, u8 **pop, const u8 *lim, u8 *oe)
{
    const u8 *ip = *pip;
    u8 *op = *pop;
    while (op < oe && ip < lim) {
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
        else if (off == 1 && n >= 8) {          /* a run of one byte: word stores */
            u32 v = *m * 0x01010101u;
            for (; (u32)op & 3; n--) *op++ = (u8)v;
            for (; n >= 4; n -= 4, op += 4) *(u32 *)op = v;
            m = op - 1;
        }
        while (n--) *op++ = *m++;
    }
    *pip = ip;
    *pop = op;
}
