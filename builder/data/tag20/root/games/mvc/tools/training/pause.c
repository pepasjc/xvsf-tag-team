/* Marvel vs. Capcom: the command list in the pause of the other modes. load.c reads this module to the
 * tile decode arena (0x80092C40), which nobody uses while the picture stands still, when the player takes the
 * row COMMAND LIST of the pause menu. */
#include "core.c"
#include "flush.h"

#define fn_flip ((void (*)(void))0x80022A0Cu)           /* wait for the GPU, show the picture */
#define HOOK    0x800230ACu                             /* its call in the main loop */
#define fn_cd   ((int (*)(int, const void *, u8 *))0x80014844u)     /* CdControl */
#define XA_CMD  SH(0x80089B98u)                         /* the music driver: 3 = paused */
#define XA_POS  (0x80095C38u + 5u)                      /* minute, second, sector it stopped at (load.c first()) */
#define XA_FROM W(0x80089BA4u)                          /* first and last sector of the track */
#define XA_TO   W(0x80089BA8u)
#define XA_LOOP 0x8008A0DCu                             /* minute, second, sector of the first one */
#define fn_int  ((int (*)(const u8 *))0x80014DA8u)      /* CdPosToInt */

static u8 s_side;
static u16 s_prev;

static void list_close(void) {
    core_list_on = 0;
    W(HOOK) = JAL(fn_flip);
    psx_flush_cache();
}

/* Before the main loop shows the picture */
static void list_present(void) {
    u8 *st = (u8 *)GAME;
    port_drawsync();
    u16 now = raw_pad(H(0x800287B0u + s_side * 2u)), edge = now & (u16)~s_prev;
    s_prev = now;
    if (edge & P_START) {                               /* as the game's own START in the pause */
        for (u32 i = 0; i < 4u; i++) B(W(0x8007B8C8u + i * 4u) + 0x171u) = 4;
        port_sfx(SFX_PAUSE);
        st[2] = 2;
        st[3] = 0;
        draw_page();
        list_close();
    } else if (core_list_step(now, edge)) list_close();
    fn_flip();
}

/* The music waits at the place where it stopped; reading this module has moved the drive away. The drive goes back
 * there, as in the driver's own seek, so that it gives the same answer when the list is asked for again. */
static void music_back(void) {
    if (XA_CMD != 3) return;
    u8 at[4] __attribute__((aligned(4))), r[8];
    for (u32 i = 0; i < 3u; i++) at[i] = B(XA_POS + i);
    at[3] = 0;
    u32 n = (u32)fn_int(at);
    if (n < XA_FROM || n > XA_TO) for (u32 i = 0; i < 3u; i++) at[i] = B(XA_LOOP + i);
    ((void (*)(void))0x80087AF4u)();                    /* drive mode for the music */
    fn_cd(0x0D, (const void *)0x8008A0D8u, r);          /* its file and channel */
    fn_cd(0x02, at, r);
    fn_cd(0x16, 0, r);
}

void list_open(u32 side) {
    s_side = (u8)side;
    s_prev = 0xFFFF;
    music_back();
    W(HOOK) = JAL(list_present);
    psx_flush_cache();
    s_v.top = 0;
    s_v.view = (u8)((side & 1u) * 2u);
    core_list_on = 1;
}
