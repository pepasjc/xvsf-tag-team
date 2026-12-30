/* Achievement sync QR code: version 3-M (29x29), alphanumeric, mask 0. Freestanding C, about 1.3 KB.
 *
 *   static ach_qr_t q;                              252 bytes, scratch and result
 *   ach_qr_make(&q, game, id, bits, count);         bits: achievement i = bit (i & 7) of byte (i >> 3)
 *                                                   id: the player's number on the site, 8 digits
 *   if (ACH_QR_DARK(&q, x, y)) ...                  x, y in 0..28; leave 4 light modules on every side
 *
 * Link and byte format: pepasoft.com docs/sync-code.md. Format 03.  Up to 128 achievements fit. */
#ifndef ACH_QR_H
#define ACH_QR_H
#include <stdint.h>
void *memset(void *, int, unsigned);
void *memcpy(void *, const void *, unsigned);

#define ACH_QR_SIZE 29
#define ACH_QR_DARK(q, x, y) (((q)->dark[y] >> (x)) & 1u)

typedef struct {
    uint32_t dark[ACH_QR_SIZE];
    uint8_t cw[70];                 /* 44 data code words, 26 error correction */
    uint8_t link[62];               /* the link, each character as its number in the alphanumeric mode */
    uint32_t nbit;
} ach_qr_t;

static void achqr_put(ach_qr_t *q, uint32_t v, int n) {
    while (n--) {
        if ((v >> n) & 1u) q->cw[q->nbit >> 3] |= (uint8_t)(0x80u >> (q->nbit & 7u));
        q->nbit++;
    }
}
static uint32_t achqr_mul(uint32_t a, uint32_t b) {     /* GF(256), polynomial 0x11D */
    uint32_t r = 0;
    while (b) { if (b & 1u) r ^= a; a <<= 1; if (a & 0x100u) a ^= 0x11Du; b >>= 1; }
    return r;
}
/* the modules that are the same in every code: finders, timing, alignment, format word (level M, mask 0) */
static const uint32_t achqr_fixed[ACH_QR_SIZE] = {
    0x1fc0007f, 0x10400141, 0x1740005d, 0x1740005d, 0x1740015d, 0x10400041, 0x1fd5557f, 0x00000000, 0x09000055, 0x00000000,
    0x00000040, 0x00000000, 0x00000040, 0x00000000, 0x00000040, 0x00000000, 0x00000040, 0x00000000, 0x00000040, 0x00000000,
    0x01f00040, 0x01100100, 0x0150007f, 0x01100041, 0x01f0015d, 0x0000005d, 0x0000015d, 0x00000041, 0x0000017f };
/* where they are in row y */
static uint32_t achqr_used(int y) {
    uint32_t u = y < 9 ? 0x1fe001ffu : y > 20 ? 0x1ffu : 0x40u;
    if (y == 6) u = 0x1fffffffu;
    if (y >= 20 && y < 25) u |= 0x01f00000u;
    return u;
}

/* The link in q->link. Returns its length. */
static int ach_qr_link(ach_qr_t *q, uint32_t game, uint32_t id, const uint8_t *bits, int count) {
    static const uint8_t head[23] = { 17, 29, 29, 25, 28, 44, 43, 43, 25, 14, 25, 10, 28, 24, 15, 29, 42, 12, 24, 22, 43, 10, 43 };   /* HTTPS://PEPASOFT.COM/A/ */
    const int bytes = (count + 7) >> 3;
    int n = 23;
    uint32_t acc = 0, crc = 0, have = 0;
    memcpy(q->link, head, 23);
    for (int i = 0; i < bytes + 7; i++) {
        uint32_t b = i == 0 ? 3u : i == 1 ? game : i < 6 ? id >> (40 - 8 * i) & 0xFFu : i < bytes + 6 ? bits[i - 6] : crc;
        if (i == bytes + 5 && (count & 7)) b &= (1u << (count & 7)) - 1u;
        crc ^= b;
        for (int k = 0; k < 8; k++) crc = crc & 0x80u ? ((crc << 1) ^ 7u) & 0xFFu : crc << 1;
        acc = (acc << 8) | b;
        have += 8;
        if (i == bytes + 6) for (; have % 5; have++) acc <<= 1;      /* the last character is filled with zero bits */
        while (have >= 5) {
            have -= 5;
            b = (acc >> have) & 31u;                                 /* base32: A-Z, 2-7 */
            q->link[n++] = (uint8_t)(b < 26u ? b + 10u : b - 24u);
        }
    }
    return n;
}

static void ach_qr_make(ach_qr_t *q, uint32_t game, uint32_t id, const uint8_t *bits, int count) {
    /* error correction: (x - 1)(x - 2)...(x - 2^25) */
    static const uint8_t gen[26] = { 246, 51, 183, 4, 136, 98, 199, 152, 77, 56, 206, 24, 145, 40, 209, 117, 233, 42, 135, 68, 70, 144, 146, 77, 43, 94 };
    memset(q, 0, sizeof *q);
    int len = ach_qr_link(q, game, id, bits, count), i, k;
    memcpy(q->dark, achqr_fixed, sizeof q->dark);

    achqr_put(q, 2, 4);                                 /* alphanumeric */
    achqr_put(q, (uint32_t)len, 9);
    for (i = 0; i + 1 < len; i += 2) achqr_put(q, q->link[i] * 45u + q->link[i + 1], 11);
    if (i < len) achqr_put(q, q->link[i], 6);
    q->nbit += 4;                                       /* terminator: always fits up to 128 achievements */
    for (i = (int)((q->nbit + 7) >> 3), k = 0; i < 44; i++, k ^= 1) q->cw[i] = k ? 0x11 : 0xEC;

    for (i = 0; i < 44; i++) {
        uint32_t f = q->cw[i] ^ q->cw[44];
        for (k = 0; k < 26; k++) q->cw[44 + k] = (uint8_t)((k < 25 ? q->cw[45 + k] : 0) ^ achqr_mul(gen[k], f));
    }

    i = 0;
    for (int right = 28; right > 0; right -= 2) {
        if (right == 6) right = 5;
        for (int v = 0; v < ACH_QR_SIZE; v++) {
            int y = ((right + 1) & 2) ? v : 28 - v;
            for (int x = right; x > right - 2; x--) {
                if ((achqr_used(y) >> x) & 1u) continue;
                uint32_t b = i < 560 ? (uint32_t)(q->cw[i >> 3] >> (7 - (i & 7))) : 0u;
                i++;
                q->dark[y] |= ((b ^ (uint32_t)(x + y) ^ 1u) & 1u) << x;
            }
        }
    }
}
#endif
