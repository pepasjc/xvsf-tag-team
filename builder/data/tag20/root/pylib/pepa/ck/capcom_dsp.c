/* Capcom PS1 sprite engine (pepa.engines.capcom_dsp): the stock tile RLE (the game's decoder 0x8001b5b0 in XvSF,
 * the same in MSHvSF / MvC .DSP files).
 *   dsp_rle_decode_all  dsp.rle_decode / nsp.rle_decode over every tile of a file (DSP.decode_all, NSP.decode_all)
 *   dsp_rle_encode      dsp.stock_rle_encode (the stock encoder: runs of 2..16 nibble-pair bytes, literals of 1..16) */
#include "ck.h"

/* out[ooff[i] ..] gets tn[i] bytes of tile i (stream at src + toff[i]), clen[i] the source bytes used, over[i] the
 * bytes the last token wrote past tn[i].  -> 0, or -1 - i when tile i reads outside src (the Python model raises or
 * indexes from the end there: the caller runs it) */
EXPORT i32 dsp_rle_decode_all(const u8 *src, i32 slen, const i32 *toff, const i32 *tn, i32 count, u8 *out, const i32 *ooff, i32 *clen, i32 *over) {
    for (i32 i = 0; i < count; i++) {
        i32 p = toff[i], n = tn[i], k = 0; i64 o = ooff[i];
        while (k < n) {
            if (p >= slen || p < 0) return -1 - i;
            i32 b = src[p++];
            if (b & 0xF0) {
                i32 c = (b >> 4) + 1; u8 v = (u8)((b & 15) * 0x11);
                for (i32 j = 0; j < c; j++) { if (k < n) out[o + k] = v; k++; }
            } else {
                i32 c = (b & 15) + 1;
                if (p + c > slen) {                 /* src[p:p+c] is short in Python: fewer bytes, no error */
                    i32 m = slen - p;
                    for (i32 j = 0; j < m; j++) { if (k < n) out[o + k] = src[p + j]; k++; }
                    p += c;                         /* (as Python: p moves on by c; the next token read fails) */
                } else {
                    for (i32 j = 0; j < c; j++) { if (k < n) out[o + k] = src[p + j]; k++; }
                    p += c;
                }
            }
        }
        clen[i] = p - toff[i]; over[i] = k - n;
    }
    return 0;
}

/* out: n + n / 16 + 16 bytes.  -> output length */
EXPORT i32 dsp_rle_encode(const u8 *raw, i32 n, u8 *out) {
    i32 o = 0, i = 0, l0 = 0, ln = 0;          /* pending literals: raw[l0 .. l0 + ln) (always contiguous) */
    while (i < n) {
        i32 b = raw[i];
        if ((b >> 4) == (b & 15)) {
            i32 j = i;
            while (j < n && raw[j] == b && j - i < 16) j++;
            if (j - i >= 2) {
                for (i32 k = 0; k < ln; k += 16) { i32 c = ln - k < 16 ? ln - k : 16; out[o++] = (u8)(c - 1); for (i32 m = 0; m < c; m++) out[o++] = raw[l0 + k + m]; }
                ln = 0;
                out[o++] = (u8)(((j - i - 1) << 4) | (b & 15)); i = j; continue;
            }
        }
        if (ln == 0) l0 = i;
        ln++; i++;
    }
    for (i32 k = 0; k < ln; k += 16) { i32 c = ln - k < 16 ? ln - k : 16; out[o++] = (u8)(c - 1); for (i32 m = 0; m < c; m++) out[o++] = raw[l0 + k + m]; }
    return o;
}
