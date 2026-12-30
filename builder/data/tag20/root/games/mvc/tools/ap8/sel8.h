/* sel8: MvC 8 MB select-screen engine (sel8.c; docs/LOADTIME.md 14).  Shared by sel8.c and the tests (layout of the
 * state the tests read: keep in sync with tools/loadtime/sel8st.py FIELDS). */
#ifndef SEL8_H
#define SEL8_H
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef signed short s16;

#define SEL8_BASE  0x807f0000u                  /* image (text, data, bss), linked here, copied by the boot stub */
#define SEL8_TOP   0x807f8000u
#define SEL8_ST    0x807f8000u                  /* state (struct sel8st), zeroed by the boot stub */
#define SEL8_SM    0x807f8800u                  /* inflate's InflateSm (0x1c0 B) */
#define SEL8_STK   0x807fa000u                  /* inflate coroutine stack top (0x807f9330-0x807fa000); 0x807f90f0: its table lsym (0x240 B) */
                                                /* 0x807f8a00 / 0x807f8d80: the decoder's / the game's scratchpad copies */
#define SEL8_RAMA  0x807fa000u                  /* music RAM ring A, when the arena has no gap (0x807fa000-0x807fe000) */
#define SEL8_RAMAN 8
#define SEL8_HEAD  0x80210000u                  /* music head: the track's first 32 sectors, resident once loaded */
#define SEL8_HEADN 32

#define SEL8D_MAGIC 0x44384c53u                 /* 'SL8D' directory (mkap8.py fills it) */
#define SEL8S_MAGIC 0x31384c53u                 /* 'SL81' state */

struct sel8dir {
    u32 magic, on;
    u32 mus_lba, mus_nsect, mus_nsamp;          /* select BGM stream file (xamus.py): first LBA, sectors, samples / ch */
    u32 xa0, xa1;                               /* stock XA track 2 sectors (head parking: where stock XA would be) */
    u32 delay;                                  /* frames from XACMD(1, 2) to the key-on (stock onset) */
    u32 lead;                                   /* silent ADPCM blocks before the first sample (sub-frame onset) */
    u32 vol_num;                                /* voice volume = CD volume * game volume * vol_num / 2^16 */
    u32 spv_q8;                                 /* 37.8 kHz stream samples per vblank, << 8 */
    u32 flags;                                  /* bit 0 music, bit 1 park, bit 2 picks, bit 3 hover */
    u32 inf_budget;                             /* deflated bytes decoded per frame (the select's idle time) */
    u32 hover_dwell;                            /* frames a hovered character stays before it is prefetched */
    u32 inf_line;                               /* decode only while root counter 1 (hblanks since the main loop's
                                                   start of frame) is below this line */
    u32 stall;                                  /* vblanks the confirm's RD waits (stock: its XA pause blocks) */
    u32 c8[0x17][8];                            /* rc.c c8d: msf | nsect << 24, msf of the R8 file (ap8r.c r8d.f), zmsf,
                                                   zsize, raw (= the R8 file's size), resv, sent, rsum */
    u32 stg[10][2];                             /* stage files BG00-BG09 (file table entries 0-9): stock msf, the copy's
                                                   msf next to the 8 MB data (the confirm's stage seek = stock length) */
    /* (docs/LOADTIME.md 15) */
    u32 vs_line;                                /* decode deadline line on the VS screen (after the confirm) */
    u32 d_line;                                 /* deferred partner records: decode deadline line in the fight intro */
    u32 d_flags;                                /* bit 0 deferral on, bit 1 (dev) never start in the intro: the gate does
                                                   it all, bit 2 PIO only (no CD DMA), bit 4 (dev) DMA only */
    u32 com_msf, com_lba, com_size;             /* COMMON.SN8 (s8.h S8_COM): read at the menus after the music head */
};

struct sel8st {
    u32 magic, installed, finish, frames, scene; /* finish: sel8_finish(drop) for the module (ap8r.c r8_prefetch) */
    u32 lastvc;
    /* music */
    u32 mon, mstate;                            /* mstate 0 off, 1 wanted (XACMD seen), 2 playing */
    u32 t_cmd, t_on, kon_late;                  /* VCOUNT at XACMD, at key-on; frames the key-on was late */
    u32 fetched, uploaded;                      /* stream sectors read into RAM (total), uploaded to the SPU ring */
    u32 ring_lo, ring_n;                        /* RAM ring B (arena gap): address, sectors */
    u32 head_ok, head_sum;                      /* head resident (word sum) */
    u32 starve, underrun, maxlead, minlead;     /* SPU ring lead (chunks) */
    u32 vol;
    /* CD */
    u32 cdst, cdjob, cd_lba, cd_n, cd_dst, cd_t0;   /* 0 idle, 1 reading, 2 setloc, 3 seek */
    u32 reads, sectors, aborts, errors, seeks;
    u32 busy_frames, game_cd;                   /* frames our job held the drive; frames the game's CD was busy */
    u32 park_lba;
    u32 rd_calls, xa_calls, last_rd, quiet;
    /* picks (phase B) */
    u32 want, done, failed;                     /* character bit masks (bit c) */
    u32 hov[4], hovt[4];                        /* hovered character per slot, frames it has stayed */
    u32 pc, pstate, pa, prs, pz0, pzn, pblk, pblkn, pt0;   /* current character, step, record base, reserve, deflated at, sectors */
    u32 inf_on, inf_res, inf_frames, inf_bytes; /* coroutine running, result */
    u32 n_pre, n_hit, n_evr, n_evc, n_noroom;   /* preloaded, already resident, records / cache entries evicted */
    u32 vs, vs_idle, rd_waits, fin_calls, ret_lba, idle;       /* after the confirm (VS screen); RD waits for our read; finish */
    u32 t_done[0x17];                           /* VCOUNT when each character became resident */
    u32 dbg[16];
};

#define ST  ((volatile struct sel8st *)SEL8_ST)

/* Deferred partner records (docs/LOADTIME.md 15): the battle module (ap8r.c r8fill) queues a partner's R8 record whose
 * head (header, patches, frame table, sprite-file header) it copied from the character's block; sel8 reads the
 * deflated rest while the drive idles in the fight intro, decodes it into place and sets the arena entry's sum.  The
 * gate (the battle phase 8 handler, the battle music's XA command, any RD, leaving the battle) completes whatever is
 * left synchronously first.  Fixed address: the module writes it (keep ap8r.c DJ_* in sync, and sel8st.py). */
#define SEL8_SETS  (SEL8_ST + 0x4f0)               /* 1 = TAG OFF's words are in c8, then those of the other set (sel8.c
                                                   sets()): from the disc, behind the image */
#define SEL8_DJ    (SEL8_ST + 0x400)
#define DJ_MAGIC   0x4a443853u                  /* 'S8DJ' */
#define NDJ        2
struct dj1 {
    u32 c, k, a, rs;                            /* character, arena slot, record base, reserve (bytes) */
    u32 zlba, zn, zsize, raw, sent, rsum;       /* deflated R8: first LBA, sectors, bytes; raw size; sentinel; word sum */
    u32 st;                                     /* 0 none, 1 queued, 2 read issued, 3 read in, 4 decoded + registered,
                                                   5 failed (the gate reads the R8 file) */
    u32 got, t_q, t_rd, t_in, t_dec;            /* sectors in; VCOUNT queued, read start, read complete, decoded */
};
struct sel8dj {
    u32 magic, n, state;                        /* state 0 idle, 1 queued, 2 reading, 3 restoring the drive, 4 decoding,
                                                   5 done */
    u32 mode, loc, seekcmd;                     /* the drive as the game left it: CdMode(), the XA player's position */
    u32 gate, gate_t, gate_vc, gated;           /* gate calls; VCOUNT spent in the last synchronous completion; why
                                                   (1 phase 8, 2 XA command, 3 RD, 4 scene change); completions it did */
    u32 pio, dma, bad, errors, fallback;        /* sectors taken by PIO / DMA, header mismatches, errors, R8 file reads */
    u32 t_start, t_restored, t_done, phase0;    /* VCOUNT: first read, drive back, all done; PHASE when the read began */
    u32 dbg[8];                                 /* [0] [1] the module's (ap8r.c: the partner chosen, why none was
                                                   queued), the rest sel8's */
    struct dj1 j[NDJ];
};
#define DJS ((volatile struct sel8dj *)SEL8_DJ)
#endif
