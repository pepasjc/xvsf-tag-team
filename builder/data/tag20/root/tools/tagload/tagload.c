/* Four-full-character battle loader for X-Men vs. Street Fighter (SLUS-00627).
 *
 * Two entries from the battle loader 0x8002ac38 (both get &list = caller sp+0x38 from the glue:
 * the four deduped character numbers P1 main, P1 partner, P2 main, P2 partner; -1 = shares data):
 *
 *   effglue  (jal at 0x8002b154, was jal 0x80054054 = load sprite set 0x26 = SP_EFF1, the last file
 *            below the heap top).  Reads the directory sector, then loads the STOCK (RLE) effects
 *            file instead of the in-place XVM1 one when the default team still fits with it.
 *   glue     (jal at 0x8002b1ac, was jal 0x80054fe4 = battle pool init).  Fixed pool, then every
 *            listed character is loaded FULL, packed:  [code, relocated at load][sprite file] 8-aligned,
 *            its list entry set to -1 so the stock slot loop that follows does nothing.
 *
 * Boss team (any id == 0x10): both hooks fall through to the stock behaviour.
 *
 * Sprite tiers per character, smallest to largest:
 *      strong (1, XVH1)  <  base (0, XVM1, the in-place A/A0 file)  <  mid (3)  <  fat (2)
 * (a character without a separate mid file has its in-place entry in the mid table: cost 0).
 *
 * Policy (model: tools/tagpolicy.py):
 *   1. base characters + XVM1 effects must fit; else characters go STRONG in the order P2 partner,
 *      P1 partner, P2 main, P1 main; else the last partner is dropped.  No upgrades in that case.
 *   2. slack, greedy, skipping what does not fit, always in the order P1 main, P2 main, P1 partner,
 *      P2 partner:  MID for everybody -> effects file = stock RLE (decided in effglue, with the same
 *      MID choice) -> FAT.
 *
 * All file locations/sizes of the variants live in one directory sector on the disc, read to DIR
 * (the 2 KB CD-spill zone above LIMIT) once per battle by effhook.  The same sector carries the
 * policy code (section .ram: need, choose, guard, fatten), linked to run right there; it is only
 * called before the first character is loaded (a later CD spill may overwrite it).
 * Code file = P0 overlay + relocation table.
 *
 * Robustness (tag16/17):
 *   - BIOS FlushCache is only called inside a critical section (glue.S).  Called with interrupts
 *     enabled it hangs when an interrupt (here: the CD drive finishing the code-file read) is taken
 *     while the cache is isolated - the cause of the "NOW LOADING" freeze of tag14.
 *   - the directory sector carries a magic and a checksum; it is re-read up to 3 times, and if it
 *     never validates this battle takes the STOCK loading path (reduced partners), like a boss team.
 *     tl_dbg.dropped = 0xFD marks that fallback.
 *
 * Boss fight at stock speed (tag20): a boss team keeps the stock loading path, but the files that
 * path reads through the game file table are the re-encoded ones.  effhook reads a second
 * directory sector (bossdirent: stock RLE sprite files in the var[T_MID-1] table, stock effects
 * file in eff, and bossprep() as code), loads the stock effects file, and bossprep() exchanges the
 * file-table entries of the two main characters with their stock RLE entries for the stock slot
 * loop.  bossfin() (the stock "extra boss file" read at 0x8002b2d0, which exactly the teams that
 * bossprep() accepts reach) exchanges them back.  tl_dbg.dropped = 0xFB: boss path with stock
 * files; 0xFA: boss path, the boss directory did not validate (in-place files, as tag19).
 *
 * Boss fight on the new loader (tag22): when the boss is P2's main, the player's side has no boss,
 * and the fixed layout fits below BOSSLIMIT (the ending renderer draws into 0x801e5000/0x801e6000),
 * bossprep() selects the new loader instead of the stock slots (tl_dbg.dropped = 0xF9): the
 * player's characters FULL at the FAT tier, Apocalypse relocated like any character with his
 * stock RLE sprite file, stock effects, mask 0.  No policy is needed (it always fits), so the boss
 * directory sector carries the tables (code files, fat files, RLE files) and bplan(), which sits
 * at the address of plan() - hook() calls whichever directory is in RAM.  The extra boss file
 * (KANJI.TEX at stock slot + 0x42000) is not loaded on this path.
 *
 * DSR1 (-DDSR, tools/mktagdisc.py --dsr1=VARIANT; test images): a fourth sprite tier, the character's DSR1 file
 * (tools/codec13/xvdsr.py: magic 'XVR1', one global model for the whole game), and a DSR1 effects file.  Their decoder
 * and the global model are one block of DSR_BLK bytes (a multiple of 2048) on the disc, read to DSR_AT = DSR_END -
 * DSR_BLK after the last character (the characters' CD spill may run into that range before).  DSR_END = LIMIT + 2048
 * (tools/codec13/xvdsr.py BLOCK_END): the block's last sector lies in the CD-spill zone above LIMIT, i.e. over the first
 * directory sector, which is dead once the last character is loaded (the next battle reads the directory again; a
 * boss fight has no block).  The characters of a DSR1 plan end at DSR_AT.
 *   - a team that fits on base (XVM1) files is planned exactly as before (no block, no DSR1 file);
 *   - else effplan() tries the DSR1 effects file + the block + DSR1 files for as few characters as needed (order P2
 *     partner, P1 partner, P2 main, P1 main): tl_dbg.fat = 0x40 | DSR1 mask, tl_dbg.strong = 0;
 *   - only when that does not fit either: the STRONG plan as before (tl_dbg.strong != 0: the slow tier, last resort).
 * The directory is two sectors (tables: + dsr[19], deff, blk[19] = a copy of the block behind every character's DSR1
 * file; the policy code incl. need() lives there), magic + sum at its end.  Resident additions: hook2() (glue's
 * target; after hook() it reads the block through the entry plan() left in bk).
 *
 * Tag frames (-DTAGFRAMES, tools/mktagdisc.py --tag-frames=DIR, tools/tagframes.py; docs/SPRITE3.md): three more files per
 * character on top of MID, the DSM3 file with part of the restored arcade animations.  The directory sector has another
 * layout (struct fdir): every size, and per character and tier its share of the restored animation (3 bits) and its decode
 * cost (5 bits).  search() goes through every combination of tiers that fits: first the cheapest plan without frames, then
 * the most restored animation at (nearly) that cost.  The stock effects file is taken when the team fits next to it with
 * RLE tiles for the mains and no compact file (tools/tagframes.py; its survey checks every team).
 * The chosen files go into var[T_MID-1], so hook() and load_one() work as before.  Such a file ends with the frame table
 * and the changed halfwords of the character's overlay (animation records), which tfload() writes.
 * tl_dbg.strong: compact files in the low nibble, characters with restored frames in the high one.
 */
typedef unsigned int u32;
typedef unsigned short u16;
typedef short s16;
typedef unsigned char u8;

/* game addresses: US values; another region passes -DA_xxx=... (tools/mktagdisc.py + tools/regionmap.py) */
#ifndef A_FTABLE
#define A_FTABLE    0x8003d91c
#define A_D130      0x8003d130
#define A_POOLSIZE  0x8004382c
#define A_IDS       0x800423b2
#define A_INITTAB   0x8003d83c
#define A_LOADFILE  0x8002de3c
#define A_SPRLOAD   0x80053f78
#define A_SETLOAD   0x80054054
#define A_POOLINIT  0x80054fe4
#endif
#define FTABLE      A_FTABLE
#define FT(i)       ((struct xent *)(FTABLE + 8 * (i)))
#define FT_SIZE(i)  (FT(i)->size)
#define D130        (*(u32 *)A_D130)
#define POOLSIZE    (*(u32 *)A_POOLSIZE)
#define IDS         ((s16 *)A_IDS)
#define INITTAB     ((u32 *)A_INITTAB)
#define LOADFILE    ((int (*)(int, u8 *))A_LOADFILE)
#define SPRLOAD     ((u32 (*)(int, u32))A_SPRLOAD)
#define SETLOAD     ((u32 (*)(int, u32))A_SETLOAD)
#define POOLINIT    ((void (*)(int, int, int, u8 *, u32))A_POOLINIT)
#define LINKBASE    0x800d1000u
#define HEAPBASE    0x80098000u
#ifndef POOL
#define POOL        19296u          /* 402 entries of 48 bytes = the original game smallest pool (stage 0) */
#endif
#define LIMIT       0x801fe000u     /* end of data; + <=2047 bytes CD sector spill stays below 0x801fe800 */
#define DIR         ((struct dir *)0x801fe004)      /* == FTABLE mod 8: reachable as a fake file index */
#define FAKE(p)     ((int)((u32)(p) - FTABLE) >> 3)

struct xent { u32 msf; u32 size; };
#ifdef DSR
struct dir { struct xent code[19], var[4][19], eff, deff, blk[19]; };   /* var[3] = DSR1 files; DSR1 effects; block copies */
#define T_DSR    4
#define DIRW     1022               /* two sectors: magic at word 1022, sum of words 0..1021 at 1023 */
#define DSRFLAG  0x40               /* tl_dbg.fat: DSR1 plan (block + DSR1 effects), low nibble = DSR1 mask */
#elif defined(HOT)
struct dir { struct xent code[19], var[3][19], eff, hdir; };   /* + the hot directory sector (1.1) */
#else
struct dir { struct xent code[19], var[3][19], eff; };   /* var[tier - 1]: 1 strong, 2 fat, 3 mid */
#endif
#if defined(DEFER) && !defined(DIRW)
#define DIRW     1022               /* two sectors: the second one is defer.c */
#endif
#ifndef DIRW
#define DIRW     510
#endif
#define T_STRONG 1
#define T_FAT    2
#define T_MID    3
extern const struct xent dirent;    /* the directory sector itself; filled by the disc builder */
extern const struct xent bossdirent;                /* directory sector of the stock RLE files (boss path) */
extern struct { u32 w[4]; signed char c[2]; } bk;   /* entries exchanged with the file table for main k (c[k] = -1: none) */
void bossprep(int stage, s16 *list, int unused, u8 *heap);
#define BOSSRLE     0xFB
#define BOSSPLAIN   0xFA
#define BOSSNEW     0xF9
#define BOSSLIMIT   0x801e5000u
/* debug block: loaded = loaded-slot mask (low nibble) | MID mask << 4; fat = FAT mask | 0x80 when the
 * stock effects file was loaded; strong = STRONG mask; dropped = 0 / 3 / 1|3 */
extern struct { u8 dropped; u8 loaded; u8 strong; u8 fat; u32 start, end; } tl_dbg;
void flushcache(void);                              /* EnterCriticalSection + BIOS FlushCache + Exit */
#define DIR_MAGIC   0x31445658u                     /* "XVD1" at word 510 of the sector, word 511 = sum of words 0..509 */
#define FALLBACK    0xFD

#define TF_MAGIC    0x31465658u                     /* "XVF1": last word of a sprite file with restored frames */

#define SEC(s) __attribute__((section(s), noinline))

#if defined(DSR) || defined(TAGFRAMES)
#define NEEDSEC ".ram"                              /* only the policy calls it: in the directory, chunk e is hook2()'s */
#else
#define NEEDSEC ".chunke"
#endif
#ifndef TAGFRAMES
SEC(NEEDSEC) u32 need(int c, int v)                 /* v: tier */
{
    u32 spr = FT_SIZE(0x5a + c);
    if (v) spr = DIR->var[v - 1][c].size;
    return ((((FT_SIZE(3 + c) >> 3) + 1) << 3) + spr + 7) & ~7u;
}
#endif
#if defined(DSR) || defined(TAGFRAMES)
SEC(".ramb") u32 needb(int c, int v)                /* the boss directory's own copy (same address range as .ram) */
{
    u32 spr = FT_SIZE(0x5a + c);
    if (v) spr = DIR->var[v - 1][c].size;
    return ((((FT_SIZE(3 + c) >> 3) + 1) << 3) + spr + 7) & ~7u;
}
#define BNEED needb
#else
#define BNEED need
#endif

#ifdef TAGFRAMES
/* ---- tag frames: the policy (directory sector) ---- */
#define NTIER       7               /* compact, base, mid, fat, three frame sets */
#define NPLAIN      4
struct fdir {
    struct xent code[19];
    u16 size[19][NTIER];            /* / 8; 0 = no such file */
    u8 spare[38];
    struct { u32 lba, lba2; } file[19];     /* (lba + 150) mid, fat, frames; compact, base.  == var[T_MID-1]: the chosen entries */
    struct xent eff;
};
#define FDIR        ((struct fdir *)DIR)
struct tfval { u8 v[19][NTIER]; };      /* share << 5 | cost */
const struct tfval tf_val __attribute__((section(".ramd"), used)) = { { { 1 } } };     /* filled by the disc builder */

/* Best combination with everything inside cap (tier per slot in pick), 0: nothing fits.  Cost: a main counts three times.  The
 * plain files go first; frames may cost FRCOST more than their best plan.  Next to the stock effects (tl_dbg.fat != 0) a
 * main keeps RLE tiles (mid), a partner is no compact file and the plan costs EFFCOST at most. */
#ifdef APO8     /* EX OPTIONS, ARCADE FRAMES OFF: 8 MB console only (tl_dbg.title, with 8MB MODE OFF); 2 MB has the row with TAG OFF */
#define FRAMESOFF   (*(volatile u8 *)AFOPT & ((volatile u8 *)&tl_dbg)[13] >> 1)     /* title: 0, or 2 + 1 frames off + 4 mode off */
#else
#define FRAMESOFF   0
#endif
#define FRCOST      4
#define EFFCOST     73
SEC(".ram") int search(s16 *list, u32 cap, u8 *pick)
{
    u8 t[4], lo[4];
    int i, best = 0, nt = NPLAIN, lim = tl_dbg.fat ? EFFCOST : 999;
    *(u32 *)lo = tl_dbg.fat ? 0x01020102 : 0;
    *(u32 *)t = *(u32 *)lo;
    for (;;) {
        u32 n = 0;
        int v = 512;
        int k = 0;
        for (i = 0; i < 4; i++) {
            int c = list[i];
            if (c >= 0) {
                u32 s = FDIR->size[c][t[i]];
                int x = tf_val.v[c][t[i]];
                if (!s) s = 0x40000;
                n += s + (FT_SIZE(3 + c) >> 3) + 1;
                k += (x & 31) * (i & 1 ? 1 : 3);
                v += x >> 5 << 3;
            }
        }
        v -= k;
        if (k <= lim && v > best && n <= cap >> 3) {
            best = v;
            *(u32 *)pick = *(u32 *)t;
        }
        for (i = 0; i < 4; i++) {
            if (list[i] >= 0 && ++t[i] < nt) break;
            t[i] = lo[i];
        }
        if (i < 4) continue;
        if (nt == NTIER || !best || FRAMESOFF) return best;
        nt = NTIER;
        lim = 512 - best + FRCOST;
    }
}

SEC(".ram") u32 top(u32 off, u32 size)              /* heap top behind an effects file of size bytes at offset off */
{
    return HEAPBASE + ((((off + ((size + 3) & ~3u)) >> 3) + 1) << 3);
}

SEC(".ramv") const struct xent *effplan(s16 *list, u32 off)
{
    u32 cap = LIMIT - POOL - top(off, DIR->eff.size);
    u8 pick[4];
    tl_dbg.fat = 0x80;
    if (search(list, cap, pick)) return &DIR->eff;
    tl_dbg.fat = 0;
    return 0;
}

SEC(".ram") u32 bcd(u32 v) { return v / 10 << 4 | v % 10; }

SEC(".ram0") void plan(s16 *list, u32 cap, u8 *tier)
{
    u8 pick[4];
    u32 mid = 0, fat = 0, low = 0;
    int i, k;
    search(list, cap, pick);
    for (i = 0; i < 4; i++) {
        int c = list[i], t = pick[i];
        struct xent *e;
        u32 lba;
        if (c < 0) continue;
        tier[i] = T_MID;
        k = t < 2 ? 0 : 2;
        lba = k ? FDIR->file[c].lba : FDIR->file[c].lba2;
        for (; k < t; k++) lba += (FDIR->size[c][k] * 8 + 2047) >> 11;
        e = &DIR->var[T_MID - 1][c];
        e->msf = bcd(lba / 4500) | bcd(lba / 75 % 60) << 8 | bcd(lba % 75) << 16;
        e->size = FDIR->size[c][t] * 8;
        if (t == 0) low |= 1 << i;
        if (t >= NPLAIN) low |= 16 << i;
        if (t == 2) mid |= 16 << i;
        if (t == 3) fat |= 1 << i;
    }
    tl_dbg.strong = low;
    tl_dbg.loaded = mid;
    tl_dbg.fat |= fat;
}
#else
static const signed char order[4] = { 3, 1, 2, 0 };

/* strong mask that makes the team fit in cap; 0 = all default fits; -1 = not even all strong */
#ifdef DSR
#define choose(list, cap) choose2(list, cap, T_STRONG)
SEC(".ram") int choose2(s16 *list, u32 cap, int to) /* to: the smaller tier (T_STRONG / T_DSR) */
#else
#define to 1
SEC(".ram") int choose(s16 *list, u32 cap)
#endif
{
    u32 t = 0, save[4];
    int i, k, m = 0;
    for (i = 0; i < 4; i++) {
        save[i] = 0;
        if (list[i] >= 0) {
            u32 f = need(list[i], 0);
            t += f;
            save[i] = f - need(list[i], to);
        }
    }
    if (t <= cap) return 0;
    for (k = 0; k < 4; k++) {
        i = order[k];
        if (save[i] && t - save[i] <= cap) return 1 << i;
    }
    for (k = 0; k < 4; k++) {
        i = order[k];
        if (save[i]) {
            t -= save[i];
            m |= 1 << i;
            if (t <= cap) return m;
        }
    }
    return -1;
}
#ifndef DSR
#undef to
#endif

#ifndef FORCETIER
SEC(".ram") int guard(s16 *list, u32 cap)
{
    s16 *ids = IDS;
    int i, j, m;
    tl_dbg.dropped = 0;
    for (i = 3; ; i -= 2) {
        m = choose(list, cap);
        if (m >= 0) break;
        if (list[i] >= 0) {                         /* overflow guard: last partner first */
            s16 v = ids[i];
            list[i] = -1;
            tl_dbg.dropped |= i;
            for (j = 1; j < 4; j += 2)              /* everybody who used that data becomes his own main */
                if (ids[j] == v) ids[j] = ids[j - 1];
        }
    }
    tl_dbg.strong = m;
    return m;
}
#endif

SEC(".ram") u32 total(s16 *list, u8 *tier)
{
    u32 t = 0;
    int i;
    for (i = 0; i < 4; i++)
        if (list[i] >= 0) t += need(list[i], tier[i]);
    return t;
}

/* spend slack on tier `to`: P1 main, P2 main, P1 partner, P2 partner; greedy, skip what does not fit */
SEC(".ram") u32 upgrade(s16 *list, u8 *tier, u32 slack, int to)
{
    int i, k;
    for (k = 3; k >= 0; k--) {
        i = order[k];                               /* reversed order[] = 0, 2, 1, 3 */
        if (list[i] >= 0) {
            u32 d = need(list[i], to) - need(list[i], tier[i]);
            if (d <= slack) {
                slack -= d;
                tier[i] = to;
            }
        }
    }
    return slack;
}

/* effects file decision (before SP_EFF1 is loaded at heap offset off): 0 = keep the in-place XVM1
 * file, else the stock file entry */
SEC(".ram") const struct xent *effplan(s16 *list, u32 off)
{
    u32 topx = HEAPBASE + ((((off + ((FT_SIZE(0x5a + 0x26) + 3) & ~3u)) >> 3) + 1) << 3);
    u32 tops = HEAPBASE + ((((off + ((DIR->eff.size + 3) & ~3u)) >> 3) + 1) << 3);
    u32 cap = LIMIT - POOL - topx;
    u8 tier[4];
    tl_dbg.fat = 0;
    *(u32 *)tier = 0;
#ifdef DSR
    if (choose(list, cap) != 0) {                   /* not on base files: DSR1 (effects, block, characters) if that fits */
        u32 topd = HEAPBASE + ((((off + ((DIR->deff.size + 3) & ~3u)) >> 3) + 1) << 3);
        if (choose2(list, DSR_AT - POOL - topd, T_DSR) < 0) return 0;
        tl_dbg.fat = DSRFLAG;
        return &DIR->deff;
    }
#else
    if (choose(list, cap) != 0) return 0;
#endif
    if (upgrade(list, tier, cap - total(list, tier), T_MID) < tops - topx) return 0;
    tl_dbg.fat = 0x80;
    return &DIR->eff;
}

/* tier per slot for the real heap top (after the effects file) */
#ifdef HOT
void hotplan(s16 *list, u32 slack, u8 *tier);
SEC(".ram0") void plan(s16 *list, u32 cap, u8 *tier)
{
    int i, m = guard(list, cap);
    for (i = 0; i < 4; i++) tier[i] = (m >> i) & 1;
    tl_dbg.loaded = 0;
    hotplan(list, cap - total(list, tier), tier);       /* base characters only; also next to strong ones */
}
#elif defined(FORCETIER)
/* measurement-only builds (mktagdisc --forcetier=c:t,..., default off): tier per character from FT0..FT2 (nibble per
 * character id, 0 base / 1 strong / 2 fat / 3 mid).  No guard / fit check: the builder's caller checks the fit offline
 * (work/x14/l2/tiers.py); tl_dbg as plan() writes it. */
SEC(".ram0") void plan(s16 *list, u32 cap, u8 *tier)
{
    int i;
    u32 mid = 0, fat = 0, m = 0;
    for (i = 0; i < 4; i++) {
        int c = list[i], t = 0;
        if (c >= 0) t = ((c < 8 ? FT0 : c < 16 ? FT1 : FT2) >> 4 * (c & 7)) & 15;
        tier[i] = t;
        if (t == T_MID) mid |= 16 << i;
        if (t == T_FAT) fat |= 1 << i;
        if (t == T_STRONG) m |= 1 << i;
    }
    tl_dbg.dropped = 0;
    tl_dbg.strong = m;
    tl_dbg.loaded = mid;
    tl_dbg.fat |= fat;
}
#else
#ifdef DSR
SEC(".ram0") void plan(s16 *list, u32 cap, u8 *tier)
{
    int i, m;
    u32 mid = 0, fat = 0;
    if (tl_dbg.fat & DSRFLAG) {                     /* effplan() chose DSR1: the block is resident in any case */
        int last = 0;
        cap -= LIMIT - DSR_AT;                      /* the characters end at the block */
        for (i = 0; i < 4; i++)
            if (list[i] > last) last = list[i];
        bk.w[0] = DIR->blk[last].msf;               /* characters load in ascending order: the copy behind the last one; */
        bk.w[1] = DIR->blk[last].size;              /* its entry goes to bk (resident, free outside a boss fight) for hook2() */
        m = choose2(list, cap, T_DSR);
        if (m >= 0) {
            for (i = 0; i < 4; i++) tier[i] = (m >> i) & 1 ? T_DSR : 0;
            tl_dbg.dropped = 0;
            tl_dbg.strong = 0;
            tl_dbg.loaded = 0;
            tl_dbg.fat = DSRFLAG | m;
            return;
        }                                           /* (never: effplan() saw the same sizes) -> the STRONG plan below */
    }
    m = guard(list, cap);
#else
SEC(".ram0") void plan(s16 *list, u32 cap, u8 *tier)
{
    int i, m = guard(list, cap);
    u32 mid = 0, fat = 0;
#endif
    for (i = 0; i < 4; i++) tier[i] = (m >> i) & 1;
    if (m == 0) upgrade(list, tier, upgrade(list, tier, cap - total(list, tier), T_MID), T_FAT);
    for (i = 0; i < 4; i++) {
        if (tier[i] == T_MID) mid |= 16 << i;
        if (tier[i] == T_FAT) fat |= 1 << i;
    }
    tl_dbg.loaded = mid;
    tl_dbg.fat |= fat;
}
#endif
#endif  /* TAGFRAMES */

SEC(".chunkb") int isboss(void)
{
    s16 *ids = IDS;
    return ids[0] == 0x10 || ids[2] == 0x10 || ids[1] == 0x10 || ids[3] == 0x10;
}

/* read + validate a directory sector; 0 = it never validated */
SEC(".chunkc") int dirload(const struct xent *ent)
{
    int n, i;
    for (n = 0; n < 3; n++) {
        u32 *p = (u32 *)DIR, sum = 0;
        LOADFILE(FAKE(ent), (u8 *)DIR);
        for (i = 0; i < DIRW; i++) sum += p[i];
        if (p[DIRW] == DIR_MAGIC && p[DIRW + 1] == sum) {
#ifndef NOFLUSH
            flushcache();                           /* policy code was just loaded */
#endif
            return 1;
        }
    }
    return 0;
}

/* this battle uses the stock loading path: boss team, or the directory could not be read */
SEC(".chunkf") int stockpath(int stage, s16 *list, int unused, u8 *heap)
{
    if (tl_dbg.dropped == BOSSRLE) bossprep(stage, list, unused, heap);    /* may turn it into BOSSNEW */
    return tl_dbg.dropped >= BOSSPLAIN;             /* 0xFA boss/in-place, 0xFB boss/stock files, 0xFD directory unreadable */
}

/* ---- boss on the new loader: plan() of the boss directory (same address as plan()) ---- */
SEC(".ramb0") void bplan(s16 *list, u32 cap, u8 *tier)
{
    int i;
    u32 fat = 0x80, mid = 0;                        /* stock effects were loaded by effhook */
    for (i = 0; i < 4; i++) {
        tier[i] = T_FAT;                            /* player characters: fat files (var[T_FAT-1]) */
        if (list[i] == 8) {
            tier[i] = T_MID;                        /* boss: var[T_MID-1] = stock RLE */
            mid |= 16 << i;
        } else if (list[i] >= 0) fat |= 1 << i;
    }
    tl_dbg.strong = 0;
    tl_dbg.loaded = mid;
    tl_dbg.fat = fat;
}

/* ---- boss path: stock RLE files ---- */
/* exchange the file-table entries of the characters in bk.c with bk.w (self-inverse) */
SEC(".ramb") void bossswap(void)
{
    int k;
    for (k = 0; k < 2; k++) {
        int c = bk.c[k];
        if (c >= 0) {
            u32 *a = (u32 *)FT(0x5a + c), *b = &bk.w[2 * k], t;
            t = a[0]; a[0] = b[0]; b[0] = t;
            t = a[1]; a[1] = b[1]; b[1] = t;
        }
    }
}

/* stock slot loop over: entries back, nothing pending */
SEC(".ramb") void bossdone(void)
{
    bossswap();
    bk.c[0] = bk.c[1] = -1;
}

/* replaces LOADFILE(0x10c, slot base + 0x42000) at 0x8002b2d0: the stock slot loop is over */
#ifndef APODLG
SEC(".chunkg") int bossfin(int idx, u8 *dest)
{
    if (tl_dbg.dropped == BOSSNEW) return 0;        /* new loader: no stock slots, the extra file is not loaded */
    if (tl_dbg.dropped == BOSSRLE) bossdone();      /* the boss directory (with its code) is still in RAM */
    return LOADFILE(idx, dest);
}
#else
/* 1.4 --apodlg (tools/apodlg.py): Apocalypse pre-fight dialogue.  The speaker's 16 KB tile file (in the boss
 * directory's apoent[]) replaces the extra boss file KANJI.TEX: on the new loader at APOFONT (free during the load
 * and the intro), on the stock-file path at the stock address.  apo_ptr = glyph base read by PL08's text routine.
 * Directory unreadable (0xFA): KANJI.TEX as stock, apo_ptr = its address (no English text in that fallback). */
#define APOFONT     0x801f0000u
extern u8 *apo_ptr;
void apofont(u8 *dest);
SEC(".chunkg") int bossfin(int idx, u8 *dest)
{
    if (tl_dbg.dropped == BOSSNEW) dest = (u8 *)APOFONT;
    else if (tl_dbg.dropped == BOSSRLE) bossdone();
    else {
        apo_ptr = dest;
        return LOADFILE(idx, dest);
    }
    apofont(dest);                                  /* in the boss directory sector: still in RAM */
    return 0;
}

extern const struct xent apoent[19];
SEC(".ramb") void apofont(u8 *dest)
{
    s16 *ids = IDS;
    int c = (ids[2] == 0x10 ? ids[0] : ids[2]) >> 1;    /* the player's point character (main) */
    if ((unsigned)c < 19) LOADFILE(FAKE(&apoent[c]), dest);
    apo_ptr = dest;
}
#endif

/* in the boss directory sector: main characters -> stock RLE files, until bossfin() */
SEC(".ramb") void bossprep(int stage, s16 *list, int unused, u8 *heap)
{
    s16 *ids = IDS;
    int k;
#ifdef TAGFRAMES
    *(volatile u32 *)0x801fd004u = 0;               /* TAG OFF's tile cache (tools/solo.py CACHE + 4) off: the files of this battle go
                                                       over the tiles of the last one.  A battle with a plan: solo.py redirect() */
#endif
    /* new loader: boss = P2 main only (its "partner" is the boss id again = no list entry), a normal
     * player side, and the fixed layout must end below the ending renderer's buffers */
#ifdef BOSSP1
    /* 1.3: the same with the player on pad 2 (arcade started from pad 2: the CPU boss is P1 main, the player's
     * team P2).  Before, that fight took the stock slots: the player's partner was a reduced assist set (no tag). */
    int b = -1;
    if (ids[2] == 0x10 && ids[0] != 0x10 && ids[1] != 0x10 && list[0] >= 0 && list[2] == 8 && list[3] < 0) b = 0;
    if (ids[0] == 0x10 && ids[2] != 0x10 && ids[3] != 0x10 && list[2] >= 0 && list[0] == 8 && list[1] < 0) b = 2;
#ifdef TAGFRAMES
    if (*(volatile u8 *)(AFOPT - 2)) b = -1;        /* TAG OFF (EX OPTIONS): the disc's own path, with its assist partner */
#endif
    if (b >= 0) {
        u32 t = (u32)heap + POOL + BNEED(8, T_MID);
        for (k = b; k < b + 2; k++)
            if (list[k] >= 0) t += BNEED(list[k], T_FAT);
        if (t <= BOSSLIMIT) {
            tl_dbg.dropped = BOSSNEW;
            return;
        }
    }
#else                                               /* 1.0.1 .. 1.2 (tools/tagload/r12: --nospeed, --nosound) */
    if (ids[2] == 0x10 && ids[0] != 0x10 && ids[1] != 0x10 && list[0] >= 0 && list[2] == 8 && list[3] < 0) {
        u32 t = (u32)heap + POOL + BNEED(8, T_MID);
        for (k = 0; k < 2; k++)
            if (list[k] >= 0) t += BNEED(list[k], T_FAT);
        if (t <= BOSSLIMIT) {
            tl_dbg.dropped = BOSSNEW;
            return;
        }
    }
#endif
    if (ids[0] != 0x10 && ids[2] != 0x10) return;   /* the stock test for the extra boss file: bossfin() will run */
    for (k = 0; k < 2; k++) {
        int c = list[2 * k];
        bk.c[k] = c;
        if (c >= 0) {
            bk.w[2 * k] = DIR->var[T_MID - 1][c].msf;
            bk.w[2 * k + 1] = DIR->var[T_MID - 1][c].size;
        }
    }
    bossswap();
}

/* load a sprite file through the game loader fn(set, off) with the file table entry 0x5a+set
 * temporarily replaced by *var (var == 0: as is).  The entry is restored from the stack, so the
 * directory may be overwritten by the CD spill of this very read. */
SEC(".chunka") u32 varload(u32 (*fn)(int, u32), int set, u32 off, const struct xent *var)
{
    struct xent *fe = FT(0x5a + set), keep = *fe;
    u32 n;
    if (var) *fe = *var;
    n = fn(set, off);
    *fe = keep;
    return n;
}

/* replaces SETLOAD(0x26, off): the resident effects file */
SEC(".chunka") u32 effhook(int set, u32 off, s16 *list)
{
    const struct xent *var = 0;
    if (!isboss()) {
        tl_dbg.dropped = FALLBACK;
        if (dirload(&dirent)) {
            tl_dbg.dropped = 0;
            var = effplan(list, off);
        }
    } else {
        tl_dbg.dropped = BOSSPLAIN;
        if (dirload(&bossdirent)) {
            tl_dbg.dropped = BOSSRLE;
            var = &DIR->eff;
        }
    }
    return varload(SETLOAD, set, off, var);
}

#ifdef HOT
u32 hotspr(int set, u32 off);
#endif
#ifdef TAGFRAMES
/* load the sprite file; one with restored frames ends in: frame table, { u16 0, u16 0xffff }, (value, offset / 2) pairs
 * = halfwords of the overlay (the records' new frames and the offset of the frame table), u32 magic */
static inline __attribute__((always_inline)) void tfpatch(u16 *h, u8 *end)
{
    u16 *p = (u16 *)(end - 4);
    u32 a;
    if (*(u32 *)p == TF_MAGIC)
        while ((a = *--p) != 0xffff) h[a] = *--p;
}
SEC(".chunke") u32 tfload(int set, u32 off, const struct xent *var)
{
    u32 n = varload(SPRLOAD, set, off, var);
    tfpatch((u16 *)D130, (u8 *)D130 + off + n);
    return n;
}
#ifdef DEFER                                        /* the second sector's first word: dspr(), boss directory: tfload() */
#define tfload_ (*(u32 (**)(int, u32, const struct xent *))0x801fe804u)
#else
#define tfload_ tfload
#endif
#endif
SEC(".chunkb") u32 load_one(int c, u8 *base, const struct xent *var)
{
    u32 code = FT_SIZE(3 + c), delta = (u32)base - LINKBASE, off, n, t;
    u16 *p;
    int k;
    LOADFILE(FAKE(&DIR->code[c]), base);
    p = (u16 *)(base + ((code + 3) & ~3u));
    for (k = 0; k < 3; k++) {
        while ((t = *p++) != 0xffff) {
            u32 *w = (u32 *)(base + t * 4), v = *w;
            if (k == 0) v += delta;                                 /* pointer word */
            else if (k == 1) v = (v & 0xfc000000) | ((v + (delta >> 2)) & 0x03ffffff);   /* j / jal */
            else {                                                  /* lui + lo16 pair */
                u32 *l = (u32 *)(base + *p++ * 4), lv = *l;
                u32 a = (v << 16) + (s16)lv + delta;
                *l = (lv & 0xffff0000) | (a & 0xffff);
                v = (v & 0xffff0000) | ((a + 0x8000) >> 16);
            }
            *w = v;
        }
    }
#ifndef NOFLUSH
    flushcache();
#endif
    ((void (*)(void))(INITTAB[c] + delta))();
    off = ((code >> 3) + 1) << 3;
    D130 = (u32)base;
#ifdef HOT
    n = varload(hotspr, c, off, var);
#elif defined(TAGFRAMES)
    n = tfload_(c, off, var);
#else
    n = varload(SPRLOAD, c, off, var);
#endif
#ifndef DEFER                                       /* (else in hook(): no room in chunk b) */
    D130 = LINKBASE;
#endif
    return (off + n + 7) & ~7u;
}

SEC(".chunkd") void hook(int stage, s16 *list, int unused, u8 *heap)
{
    u8 *cur;
    u8 tier[4];
    int i;
    if (stockpath(stage, list, unused, heap)) {
        POOLINIT(stage, list[0], list[2], heap, LINKBASE - (u32)heap);      /* original path */
        return;
    }
    plan(list, LIMIT - POOL - (u32)heap, tier);
    POOLSIZE = POOL;
    POOLINIT(stage, list[0], list[2], heap, POOL);
    cur = heap + POOL;
    tl_dbg.start = (u32)cur;
#ifdef SLOTORDER                                    /* tag14 disc layout: slot order */
    for (i = 0; i < 4; i++) {
        int c = list[i];
        if (c < 0) continue;
        list[i] = -1;
        cur += load_one(c, cur, tier[i] ? &DIR->var[tier[i] - 1][c] : 0);
        tl_dbg.loaded |= 1 << i;
    }
#elif defined(DEFER)
    for (i = 0; ; i = i == 2 ? 1 : i + 2) {         /* the point characters, then the partners (defer.c) */
        int c = list[i];
        if (c >= 0) {
            list[i] = -1;
            cur += load_one(c, cur, tier[i] ? &DIR->var[tier[i] - 1][c] : 0);
            tl_dbg.loaded |= 1 << i;
        }
        if (i == 3) break;
    }
    D130 = LINKBASE;
#else
    for (;;) {                                      /* ascending character number = disc order */
        int c, j = -1;
        for (i = 0; i < 4; i++)
            if (list[i] >= 0 && (j < 0 || list[i] < list[j])) j = i;
        if (j < 0) break;
        c = list[j];
        list[j] = -1;
        cur += load_one(c, cur, tier[j] ? &DIR->var[tier[j] - 1][c] : 0);
        tl_dbg.loaded |= 1 << j;
    }
#endif
    tl_dbg.end = (u32)cur;
}

#ifdef DSR
/* glue's target in a DSR build: hook(), then the block when the plan uses it (dropped == 0: the directory was read and
 * no partner dropped; DSRFLAG is only set by this battle's effplan() then).  The block is a whole number of sectors
 * (no spill) and is read over the directory, which nothing needs any more: this code and the entry (bk) are resident. */
SEC(".chunke") void hook2(int stage, s16 *list, int unused, u8 *heap)
{
    hook(stage, list, unused, heap);
    if (tl_dbg.dropped == 0 && (tl_dbg.fat & DSRFLAG)) {
        LOADFILE(FAKE(&bk), (u8 *)DSR_AT);
#ifndef NOFLUSH
        flushcache();
#endif
    }
}
#endif

#ifdef HOT
/* ---- 1.1 continuous hot-tile tier (format: tools/speed/decode/hotfile.py) ----
 * The hot directory sector (DIR->hdir) is read to HDIR right below LIMIT when the policy runs (nothing is loaded
 * there yet); hplan() in it picks a step per base character from the slack; the chosen region entry and suffix
 * size of each character are copied to hslot[] (resident) because later reads overwrite HDIR.
 * hotspr() replaces the game's sprite-file load for every character: base file minus S bytes, then the region
 * prefix (R bytes) right behind it, truncated sec2 size into the XVM1 header, sec1 of the items -> RLE copies. */
#define HDIR        0x801fd804u                     /* == FTABLE mod 8; ends at DIR */
#define HDIR_MAGIC  0x44485658u                     /* "XVHD" at word 510, word 511 = sum of words 0..509 */
#define SEC0TAB     ((u32 *)0x8006a358)
#define SEC1TAB     ((u32 *)0x8005ce80)
#define SEC2TAB     ((u32 *)0x8005c830)
struct hslot { struct xent reg; s16 c; s16 fake; u32 s; };   /* reg first: must sit at FTABLE mod 8; fake = its file index */
extern struct hslot hslot[4];
typedef void (*hplan_fn)(s16 *list, u32 slack, u8 *tier, struct hslot *out);

/* hotplan(list, slack, tier): tagload/hot/hotspr.S */
/* hotspr(): tagload/hot/hotspr.S */

/* ---- in the hot directory sector (linked at HDIR + table size; called through word 0) ---- */
struct hstep { u16 s, net, g; };
struct hchar { u32 msf; u8 n; u8 pad; struct hstep st[9]; };       /* 60 bytes; msf = the region file */
#define HC(c)   ((struct hchar *)(HDIR + 4 + 60 * (c)))   /* word 0 = &hplan; code from HDIR + 1144 */
/* extra RAM of step k of character c over the base file (as hotspr() and load_one() consume it) */
SEC(".hram") static u32 hcost(int c, int k)
{
    u32 f, s, r;
    if (k == 0) return 0;
    f = FT_SIZE(0x5a + c);
    s = HC(c)->st[k - 1].s;
    r = s + HC(c)->st[k - 1].net;
    return ((f - s + 3) & ~3u) + r - ((f + 3) & ~3u) + 8;
}

SEC(".hram") void hplan(s16 *list, u32 slack, u8 *tier, struct hslot *out)
{
    int step[4], live[4], i;
    for (i = 0; i < 4; i++) {
        step[i] = 0;
        live[i] = list[i] >= 0 && tier[i] == 0 && HC(list[i])->n > 0;
    }
    for (;;) {
        int b = -1;
        u32 bg = 0, bd = 1;
        for (i = 0; i < 4; i++) {
            u32 g, d;
            int c = list[i], k;
            if (!live[i]) continue;
            k = step[i];
            d = hcost(c, k + 1) - hcost(c, k);
            g = HC(c)->st[k].g;
            if (b < 0 || g * bd > bg * d) { b = i; bg = g; bd = d; }
        }
        if (b < 0) break;
        if (bd <= slack) {
            slack -= bd;
            if (++step[b] == HC(list[b])->n) live[b] = 0;
        } else live[b] = 0;
    }
    for (i = 0; i < 4; i++) {
        int c = list[i], k = step[i];
        if (k) {
            out[i].c = c;
            out[i].reg.msf = HC(c)->msf;
            out[i].reg.size = HC(c)->st[k - 1].s + HC(c)->st[k - 1].net;
            out[i].s = HC(c)->st[k - 1].s;
            out[i].fake = FAKE(&out[i].reg);
            tl_dbg.loaded |= 16 << i;
        }
    }
}
#endif

#ifdef DEFER
#include "defer.c"
#endif
