/* Marvel Super Heroes vs. Street Fighter: the command list in the pause of the modes without a training module.
 * pause_menu.c reads it over the upper half of the arena of the ahead-of-time sprite decoder. The fight stands
 * still, so nothing is decoded; the decoder is held all the same until the list is closed. */
#include "core.c"
#include "flush.h"
#include "pause.h"

#define MENU_CALL     W(0x80020BE8u)    /* end of a frame: the call that draws the game's own menus */
#define DECODER_CALL  W(0x80020C44u)    /* the call that decodes ahead of time */
#define SCREEN        W(0x80065060u)    /* what the pause runs in its second state: the pause menu */
#define SCREEN_NONE   0x80029A94u       /* nothing: the way out behind every state */
#define SCREEN_RESUME 0x80029A4Cu       /* the end of the pause */
#define ARENA_SIZE    W(0x80087DFCu)
#define ARENA         0x80087E10u
#define fn_flush_arena ((void (*)(void))0x80083A2Cu)
#define fn_store_image ((int (*)(const s16 *, void *))0x80010EF0u)
#define fn_cd         ((int (*)(u32, const void *, void *))0x80014B34u)
#define fn_cd_music   ((void (*)(void))0x8007C824u)     /* speed, channel and start of the music */
#define CD_CHANNEL    ((const void *)0x8007FC88u)

static const s16 s_at[4] __attribute__((aligned(4))) = { PORT_ARROW_X, PORT_ARROW_Y, 20, 8 };
static u32 s_vram[80];                  /* what the arrows lie over */
static struct { u32 menu, decoder, screen, size; u8 *st; } s_old;
static u16 s_prev;
static u8 s_go;                         /* START: the pause ends in the next frame, then the program goes */
extern u32 _k0_data_end[] __attribute__((weak)), _k0_end[] __attribute__((weak));     /* the variables: not in the file on the disc */

static void pause_close(void) {
    port_drawsync();
    port_loadimage(s_at, s_vram);
    port_drawsync();
    MENU_CALL = s_old.menu;
    DECODER_CALL = s_old.decoder;
    SCREEN = s_old.screen;
    ARENA_SIZE = s_old.size;
    fn_flush_arena();
    psx_flush_cache();
}

static void pause_present(void) {
    port_present();
    if (s_go) { pause_close(); return; }
    u16 raw = RAW_PAD(s_old.st[0x6E]), edge = raw & (u16)~s_prev;
    s_prev = raw;
    if (edge & P_START) {               /* the button is no attack */
        B(W(0x80070818u) + 0x14Du) = B(W(0x80070820u) + 0x14Du) = 4;
        s_go = 1;
        SCREEN = SCREEN_RESUME;
        psx_flush_cache();
        draw_page();                    /* the last picture before the fight's */
    } else if (core_list_step(raw, edge)) pause_close();
}

/* First in the program: pause_menu.c calls its address. The music stands: give the drive its place back, so that
 * the end of the pause only has to read. */
__attribute__((section(".text.start"))) void pause_open(u8 *st) {
    for (u32 *p = _k0_data_end; p < _k0_end; p++) *p = 0;
    fn_cd_music();
    fn_cd(0x0D, CD_CHANNEL, 0);
    fn_cd(0x02, (const u8 *)LIST_POS + 5, 0);
    fn_cd(0x15, 0, 0);
    fn_store_image(s_at, s_vram);
    port_drawsync();
    s_old.menu = MENU_CALL;
    s_old.decoder = DECODER_CALL;
    s_old.screen = SCREEN;
    s_old.size = ARENA_SIZE;
    s_old.st = st;
    s_prev = 0xFFFF;
    MENU_CALL = JAL(pause_present);
    DECODER_CALL = 0;
    SCREEN = SCREEN_NONE;
    ARENA_SIZE = LIST_AT - ARENA;
    core_list_open(st[0x6E] * 2);
    psx_flush_cache();
}
