/* The battle loader's directory for TAG OFF (tools/tagoff.py; docs/ENGINE_NOTES.md "TAG OFF against the original disc").
 *
 * As on the original disc a partner is loaded with his assist moves only: the disc's own short overlay and sprite set.  In the
 * loader he is character number 19 + c, which makes the disc's file sizes, start code and sprite set number come out by
 * themselves.  The rest of the RAM goes to the restored animations of the two point fighters.
 *
 * Read by dirload() in place of the TAG directory: struct dir's tables and plan() at the same addresses, the rest in the second
 * sector (0x801fe804), whose first word is the sprite loader as in defer.c. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef short s16;
typedef unsigned char u8;
struct xent { u32 msf, size; };
/* a point fighter's sprite file: lba | n << 20, n = trailer / 16, or the number of the packed copy (tools/rdzpatch.py) of a file
 * without restored frames; size / 16 without the trailer; lost frames << 4 | slow << 1 | frames */
struct var { u32 lba; u16 size, val; };
struct off {                                        /* 0x801fe804 = 4 mod 8, as the game's file table */
    u32 spr, pad;
    struct xent cache;                              /* the tile cache's code (tools/solo.py) */
    u8 first[20];                                   /* the first file of every fighter in v[] */
    u32 part[19];                                   /* partners: DSM5 sprite file, the disc's own behind it (lba + 150) */
    struct var v[];
};
#define OFF         ((struct off *)0x801fe804u)
#define DIRX        ((struct xent *)0x801fe004u)
#define CODE        DIRX                            /* [38]: 0..18 point fighters, 19..37 partners (code[], var[0]) */
#define PSPR        (DIRX + 38)                     /* [19]: partners' sprite files (var[0][19 + c]) */
#define MSPR        (DIRX + 57)                     /* [19]: point fighters' sprite files (var[2]) */
#define EFF         (DIRX + 76)
#define FT          ((struct xent *)FTABLE)
#define FAKE(p)     ((int)((u32)(p) - FTABLE) >> 3)
#define LOADFILE    ((int (*)(int, u8 *))0x8002de3cu)
#define SPRLOAD     ((u32 (*)(int, u32))0x80053f78u)
#define D130        (*(u32 *)0x8003d130u)
#define PLAIN       (*(volatile u8 *)AFOPT)         /* EX OPTIONS, ARCADE FRAMES: 1 = OFF */
#define CODESIZE(c) (((FT[3 + (c)].size >> 3) + 1) << 3)
extern u8 tl_dbg[16];                               /* tagload.c: dropped, loaded, strong, fat, start, end */
u32 varload(u32 (*fn)(int, u32), int set, u32 off, const struct xent *var);
#define TF_MAGIC    0x31465658u

#define SECOND  __attribute__((section(".text.hspr"), noinline))    /* in the second sector, behind the tables */
static u32 bcd(u32 v) { return v / 10 << 4 | v % 10; }
SECOND static void put(struct xent *e, u32 lba, u32 size)
{
    e->msf = bcd(lba / 4500) | bcd(lba / 75 % 60) << 8 | bcd(lba % 75) << 16;
    e->size = size;
}

SECOND static void main_file(int c, int k)
{
    const struct var *v = OFF->v + k;
    u32 n = v->lba >> 20, f = v->val & 1;
    put(MSPR + c, v->lba & 0xfffff, (v->size + (f ? n : 0)) * 16);
    if (!f) MSPR[c].msf |= n << 24;
}

/* The partners first, then the pair of files for the point fighters that loses the fewest restored frames; among those the
 * faster pixels, then the disc's own pixels for the partners. */
__attribute__((section(".text.entry"))) void plan(s16 *list, u32 cap, u8 *tier)
{
    const struct off *o = OFF;
    u32 marks = 0, best = ~0u, rle[2];
    int i, x, y, a = list[0], b = list[2], bx = 0, by = 0, up = 0, plain = PLAIN;
    int room = (int)cap - ROOM;
    for (i = 0; i < 2; i++) {
        int c = list[2 * i + 1];
        rle[i] = 1u << 30;
        if (c < 0) continue;
        marks |= 1u << c;
        list[2 * i + 1] = c + 19;
        tier[2 * i + 1] = 1;
        room -= CODESIZE(19 + c) + PSPR[c].size;
        rle[i] = FT[0x6d + c].size + 7 - PSPR[c].size;
    }
    *(u32 *)(list - 2) = marks;                     /* -> the loader's word of reduced partners (tools/stockrules.py) */
    tier[0] = tier[2] = 3;
    room -= CODESIZE(a);
    if (b >= 0) room -= CODESIZE(b);
    for (x = o->first[a]; x < o->first[a + 1]; x++)
        for (y = b < 0 ? 0 : o->first[b]; y < (b < 0 ? 1 : o->first[b + 1]); y++) {
            int left = room - o->v[x].size * 16, u = 0;
            u32 k = o->v[x].val, f = k;
            if (b >= 0) { left -= o->v[y].size * 16; k += o->v[y].val & ~1u; f |= o->v[y].val; }
            if (left < 0 || (plain && f & 1)) continue;
            k = plain ? k & 15 : k & ~1u;
            for (i = 0; i < 2; i++) if ((int)rle[i] <= left) { left -= rle[i]; u |= 1 << i; }
            k = k * 4 + 2 - (u & 1) - (u >> 1);
            if (k < best) { best = k; bx = x; by = y; up = u; }
        }
    main_file(a, bx);
    if (b >= 0) main_file(b, by);
    for (i = 0; i < 2; i++)
        if (up >> i & 1) {
            int c = list[2 * i + 1] - 19;
            put(PSPR + c, o->part[c] + ((PSPR[c].size + 2047) >> 11), FT[0x6d + c].size);
        }
    tl_dbg[1] = 0x50;
    tl_dbg[2] = (bx - o->first[a]) | (b < 0 ? 0 : by - o->first[b]) << 4;
    LOADFILE(FAKE(&o->cache), (u8 *)CACHE);
}

/* the stock effects file only without restored frames (that always fits, tools/tagoff.py) */
const struct xent *effplan(s16 *list, u32 off)
{
    (void)list; (void)off;
    tl_dbg[3] = 0;
    return PLAIN ? EFF : 0;
}

/* load_one()'s sprite load.  A file with restored frames ends in { u16 0, u16 0xffff }, (value, offset / 2) pairs = halfwords
 * of the overlay, u32 magic; the next fighter may take their place.  In the second sector: a file read may end in the first. */
SECOND u32 spr(int set, u32 off, const struct xent *var)
{
    u32 n = varload(SPRLOAD, set, off, var), a, base = D130;
    u16 *h = (u16 *)base, *p = (u16 *)(base + off + n - 4);
    if (*(u32 *)p != TF_MAGIC) return n;
    while ((a = *--p) != 0xffff) h[a] = *--p;
    return (u32)(p - 1) - base - off;
}
