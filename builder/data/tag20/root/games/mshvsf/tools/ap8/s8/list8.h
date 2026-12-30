/* First 8 MB battle load (mkap8.py --list8, docs/LOADTIME.md 25): everything the battle loader wants from the disc comes
 * as ONE list of reads that starts in the VS sequence and goes on while the loader works.  Shared by the loader (../ap8.c:
 * what is read, where it goes) and the resident binary (list8.c: the reader and the decoder). */
#define UP8        0x80200000u
struct ljob {                                   /* sectors that follow each other on the disc, to one place */
    u32 lba; u8 *dst;
    u16 n;
    signed char k;                              /* the packed parts of cache record k (-1: raw) */
    u8 late;                                    /* without the sprite file's tail: that comes in the fight intro */
};
#define NLJ        12
struct lst {                                    /* in the cache header's page, behind the stage cache */
    volatile u32 st, cur, left, lba, bad, t0, seek;             /* cur: jobs below it are complete; left: sectors of job cur */
    u8 *volatile dst;
    u32 nj, com, nlater;                        /* com: COMMON.SN8 is in the list; nlater: ap8.c LATER */
    void *cb;
    u32 w[4];                                   /* the hooked words as they were */
    struct ljob j[NLJ];
    volatile u32 tc;                            /* the last command's time */
};
#define L          ((struct lst *)(UP8 + 0xa00u))
_Static_assert(0xa00 + sizeof(struct lst) <= 0x1000, "list table overlaps the WORK slots");
enum { L_OFF, L_ARMED, L_SEEK, L_READ, L_JUMP };        /* JUMP: the drive reads on, the next job is somewhere else */
#define LTIME      120                          /* vblanks a command's answer may take */
#define LGAP       24                           /* sectors read over instead of a new command */
#define LIST8_TAB  0x80100000u                  /* the decoder's tables (INFLATE_SM_ADDR), 4 KB: ap8.c SND_SCRATCH, used later */

#define L_PUMP     ((void (*)(void))(S8_CODE + 0x50))           /* once a frame, and in every wait */
#define L_STOP     ((void (*)(void))(S8_CODE + 0x58))           /* the drive is needed; the next L_PUMP goes on */
#define L_UNPACK   ((int (*)(u8 *, const u8 *, int))(S8_CODE + 0x60))   /* (out, stream, its job) -> bytes; waits for the sectors */
#define L_WAIT     ((void (*)(int))(S8_CODE + 0x68))            /* until job n is complete */
