/* The announcer's hyper-finish calls on 2 MB (mktag.py --calls; games/mshvsf/docs/SOUND.md "Hyper-finish calls on 2 MB"):
 * tools/tagload/tagload.c <-> calls.c <-> tools/snd/snd.c, mktag.py */
#ifndef CALLS_H
#define CALLS_H
/* two pieces, copied out of the loader blob at the end of every battle load (mktag.py checks the sizes) */
#define CALLS_A      0x80007600u    /* a span of kernel RAM the achievements core has given back (tools/ach/mshach.py SPANS) */
#define CALLS_A_N    0x6c0u
#define CALLS_B      0x801ff300u    /* behind the sound entries that found no room in the game's table */
#define CALLS_B_N    0x4b0u
#define CALLS_GATE   CALLS_B            /* calls.c .bfirst: instead of the music driver's tick, every frame */
#define CALLS_ASK    (CALLS_B + 8)      /* instead of the finish task's delayed sound request */
#define CALLS_UP     (CALLS_B + 24)     /* the intro's reader: COMMON's calls are in RAM */
#define CALLS        ((struct calls *)(CALLS_B + 32))

/* the loader -> snd_plan (snd.c) -> the loader */
#define CALLS_COMMON 21120u             /* COMMON's two calls */
#define CALLS_LONG   11264u             /* the longer one */
#define CALLS_FIRST  9872u              /* the first one, 0x62e: every hyper without a name of its own */
struct cplan {
    int on;                             /* in: a fight with calls */
    int room;                           /* in: RAM the loader leaves free */
    unsigned int need, cs, dst;         /* out: struct calls */
    unsigned int over[4];               /* out: struct ctab */
};

#define NCALLCH 24                      /* file characters 0 .. 0x16, COMMON */
struct sent { short id; unsigned short vol, off; unsigned char rest[14]; };     /* a sound entry of the game, 20 bytes */
/* a calls file: u32 words of the whole file, u32 n, n records, samples; whole sectors on the disc, in the empty sectors
 * between the music's (7 of 8), all of them CALLS_COPIES times, each time in another order (order.py) */
struct crec { unsigned short at, len; struct sent e; };                         /* bytes / 16, from the file's start */
struct calls {
    unsigned short id;                  /* the call the finish task has asked for (60 ticks ahead) */
    unsigned char st, seen;
    unsigned int *lib;                  /* calls files in RAM, one behind the other up to end; 0: none */
    unsigned int *end;
    unsigned int dst;                   /* sound RAM where a clip from there goes: nothing in it is played any more */
    unsigned char *src; unsigned int at; int left;                              /* the clip on its way */
    unsigned int cs;                    /* COMMON's two calls stay in sound RAM here (0: they do not) */
    unsigned int tc;                    /* 1: the cache of decoded tiles (TAG OFF) starts when they are there */
                                        /* (left, tc: also the counters of calls.c rest()) */
    unsigned int reg[4];                /* per slot: RAM of the fighter's sprite file for the calls (0: none, or an earlier slot's) */
    unsigned char ch[4];                /* per slot: character */
    unsigned int need;                  /* bits 0..3: this slot's calls are only on the disc, bit 4: COMMON's */
    struct sent e[3];                   /* the entries of calls that are not in a bank */
    const unsigned char *body;          /* the one on the floor */
};
/* At the start of CALLS_A.  callsbuild.py: the first sector, the number of the one behind the copies.  There: COMMON's samples
 * alone, once in whole sectors and once CALLS_BIT bytes per sector, for the way to sound RAM through whatever RAM the
 * sprites leave: n sectors at a time (loader -> calls.c up()). */
#define CALLS_BIT    704u
#define CALLS_SECTORS 11
struct ctab {
    unsigned int lba; unsigned short raw;
    unsigned short k, n, size;          /* the reads: next sector, sectors, bytes of each */
    unsigned char *buf; int rem;        /* where to, bytes that are not in yet */
    unsigned int over[4];               /* per slot: sound RAM of his own calls, room for COMMON's (+ 1: for the first one) */
    unsigned int rd[4][4];              /* per slot that can be out first: what to read then, as it lies on the disc (0: end).
                                           Bits 0..11 sector, 12..25 words, 26..30 for whom (struct calls need) */
};
#define CALLS_TAB    100u               /* bytes of it: the loader writes what is used of it, its blob has only the code */
#define CALLS_LAST   (CALLS_A + CALLS_TAB)  /* calls.c last(): the reader has all of a file */
#define CALLS_COPIES 14
#define CALLS_NEAR   25                 /* sectors that are read over; a seek takes as long */
/* What is still drawn of a fighter when the place of his sprites is taken: his body on the floor, one frame (decoded again
 * when it moves to the edge of the picture or the decoded tiles are thrown away), and Captain America's shield with its
 * mark.  mktag.py puts those tiles in front (callsbuild.py front()), behind the codec's tables, and the ones kept in the
 * game's RLE at the end. */
#define CALLS_FRONT  0x5800u            /* of the file */
#define CALLS_BACK   0x1000u            /* in front of the frame groups */
#define CALLS_RAW    0x14u              /* the game's own file (its tiles stay where they are): free from here, */
#define CALLS_RAW_8  0x21000u           /* here for Shuma-Gorath, */
#define CALLS_RAW_C  0xb000u            /* and here for character 0xc */
#define CALLS_RAW_N  0x29c00u
#define CALLS_RAW_AT(c) ((c) == 8 ? CALLS_RAW_8 : (c) == 0xc ? CALLS_RAW_C : CALLS_RAW)
#define CTAB         ((struct ctab *)CALLS_A)
#define CALLS_LBA(k) (CTAB->lba + (k) + (k) / 7)
#endif
