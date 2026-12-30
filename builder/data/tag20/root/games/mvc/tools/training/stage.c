/* Marvel vs. Capcom: how the training module (training.c) gets into RAM. TRAINING always has stage 9, and the
 * code of the game's own training mode is in that stage's file. build.py puts this in the place of its two
 * displays, which the module takes away.
 *
 * Nothing waits for the read. It runs while the fight is announced and the fighters come in, 240 frames in which
 * the drive has nothing to do but the tag loader's deferred reads (common/tagload/defer.c) and the way to the
 * music. If that reader has something to do, the module is one more file in its list. If not (a console with 8 MB;
 * TAG OFF with a second fighter), the read below comes first, then the way to the music. */
#include "trn.h"
#include "trn_port.h"

void game_training_init(void);
void game_flush(void);
void cd_flush(void);                            /* libcd's CD_flush: forget the command that runs */
int cd_sync(int poll, u8 *result);              /* libcd, by address in build.py: CdSync, CdReadyCallback, */
void *cd_readycb(void *f);                      /* CdControlF, CdGetSector, CdIntToPos, CdPosToInt */
int cd_controlf(int command, const void *arg, u8 *result);
int cd_getsector(void *to, int words);
u8 *cd_inttopos(int sector, u8 *pos);
int cd_postoint(const u8 *pos);

#define MAGIC    0x314E5254u
#define TICK     0x80022F8Cu                    /* the call of the music driver, every frame; hooked while the */
#define DRIVER   0x80087BACu                    /* tag loader has something left to read */
typedef struct { u32 msf, words, to, kind; } job_t;     /* struct djob of tools/tagload/defer.h */
#define JOBS     ((volatile job_t *)0x80097F60u)
#define N_JOBS   6u                             /* and an empty one */
#define TEAM(i)  H(0x8007B8AAu + (i) * 2u)
#define ANNOUNCE 108u                           /* frames; the fighters come in after 110 */
#define MUSIC    H(0x80089B94u)                 /* the music driver's command, 2 = go to the place of the music */
#define AGAIN    H(0x8008A0E2u)                 /* it sends the command (again) when the drive is ready */

/* Three links of the module for three places (build.py):
 *   0  the room of the dummy's second fighter, where the tag loader keeps it free (tagload.c, trn_rlim)
 *   1  TAG OFF with a second fighter: the game's own places for fighters. Behind the player's second
 *      fighter, 1P's side. The dummy's special partner is in the place of his second fighter.
 *   2  the same for a player on the second pad */
u32 stage_files[3] __attribute__((section(".data"))) = { 1, 1, 1 };     /* build.py: their first sectors */
static const u32 s_at[3] = { TRN_AT_0, TRN_AT_1, TRN_AT_2 };
static u32 s_to __attribute__((section(".data"))), s_frames __attribute__((section(".data")));

/* The reader: common/tagload/defer.c for one file. libcd's own CdRead waits for the drive.
 * D_FIRST: the way to the module is a command of its own. The game sends its command for the music in the same frame, and
 * the music driver takes it in the next one if the drive has nothing to do. This keeps the drive busy for longer. */
enum { D_IDLE, D_ARMED, D_SEEK, D_READ, D_PAUSE, D_FIRST };
static volatile struct { u32 st, words, sector, t0, to, bad, lost; void *cb; } s_cd __attribute__((section(".data")));
#define VCOUNT W(0x8001E214u)
#define FIRST __attribute__((section(".first"), noinline))        /* in the place of the first display */

FIRST static void ready(int intr, u8 *result) {         /* the data-ready callback */
    u32 h[3];
    (void)result;
    if (s_cd.st != D_READ || s_cd.bad) return;
    if (intr != 1) { s_cd.bad = 1; return; }
    cd_getsector(h, 3);
    int at = cd_postoint((u8 *)h) - (int)s_cd.sector;
    if (at) {                                   /* before the first sector: wait for it; one was missed: again from there */
        if (at > 0) s_cd.bad = 1;
        return;
    }
    cd_getsector((void *)s_cd.to, 512);
    s_cd.t0 = VCOUNT;
    s_cd.to += 2048u;
    s_cd.sector++;
    if (s_cd.words -= 512u) return;
    s_cd.st = D_PAUSE;
    cd_controlf(9, 0, 0);
    cd_readycb(s_cd.cb);
}

FIRST static int step(void) {                   /* 1: it is in */
    u8 b[4];
    if (s_cd.st == D_READ) {
        /* signed: a sector that comes between the two loads, with a new frame, makes it -1 */
        if (!s_cd.bad && (int)(VCOUNT - s_cd.t0) < 90) return 0;
        cd_readycb(s_cd.cb);
        if (!s_cd.words) return 0;              /* the last one came just now; the callback has sent the pause */
        s_cd.st = D_ARMED;                      /* again, from the first sector that is missing */
        cd_controlf(9, 0, 0);
        return 0;
    }
    if (!cd_sync(1, 0)) {                       /* an answer that never comes: cd_sync(1) has no time limit of its own */
        if (!s_cd.lost) s_cd.lost = VCOUNT;
        else if ((int)(VCOUNT - s_cd.lost) >= 120) cd_flush();
        return 0;
    }
    s_cd.lost = 0;
    if (s_cd.st == D_PAUSE) { s_cd.st = D_IDLE; return 1; }
    if (s_cd.st == D_ARMED) {
        b[0] = 0xA0;                            /* double speed, sectors with their headers */
        s_cd.st = D_SEEK;
        cd_controlf(0x0E, b, 0);
        return 0;
    }
    cd_inttopos((int)s_cd.sector, b);
    if (s_cd.st == D_FIRST) {
        s_cd.st = D_ARMED;
        cd_controlf(0x15, b, 0);
        return 0;
    }
    s_cd.bad = 0;
    s_cd.t0 = VCOUNT;
    s_cd.st = D_READ;
    s_cd.cb = cd_readycb(ready);
    cd_controlf(6, b, 0);
    return 0;
}

static void read(u32 i) {
    s_frames = 0;
    s_cd.sector = (u32)cd_postoint((const u8 *)&stage_files[i]);
    s_cd.words = TRN_SECTORS * 512u;
    s_cd.to = s_to;
    s_cd.st = D_FIRST;
}

/* In place of the game's setup of a training fight */
void stage_enter(void) {
    game_training_init();
    u32 p2 = PLAYERS == 2u, i = TAG_OFF && TEAM(p2 * 2u) != TEAM(p2 * 2u + 1u) ? 1u + p2 : 0;
    volatile job_t *j = JOBS;
    s_to = s_at[i];
    s_cd.st = D_IDLE;
    W(s_to) = 0;
    if (W(TICK) == JAL(DRIVER)) { read(i); return; }
    while (j->words) j++;
    if (j >= JOBS + N_JOBS) { s_to = 0; return; }       /* three fighters never fill it */
    j->msf = stage_files[i];
    j->to = s_to;
    j->kind = 0;
    j->words = TRN_SECTORS * 512u;
    j[1].words = 0;
}

/* Every frame of the fight (an empty function of the game's) */
void stage_frame(void) {
    if (!s_to || W(TICK) != JAL(DRIVER)) return;
    if (s_cd.st) {
        AGAIN = 0;                              /* the music waits; it would change the drive's mode, too */
        while (!step()) if (PHASE < 6u && ++s_frames < ANNOUNCE) return;
        if (MUSIC == 2u) AGAIN = 1;
    }
    if (W(s_to) == MAGIC) {
        game_flush();
        ((void (*)(void))W(s_to + 4u))();
    }
    s_to = 0;
}
