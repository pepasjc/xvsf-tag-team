/* X-Men vs. Street Fighter: the command list in the pause of the other modes, read by pause_res.c while
 * it is open. Words of the image: the entry, then its state. */
#include "core.c"
#include "flush.h"
#include "pause.h"

extern u32 list_state, list_start;
#define HOOK 0x80028BF4u                    /* the present's call of the game's own menus */
static u32 s_side, s_stock;
static u16 s_prev;

static void pause_present(void) {
    port_present();
    u16 raw = RAW_PAD(s_side), edge = raw & (u16)~s_prev;
    s_prev = raw;
    int end = core_list_step(raw, edge);
    list_start = (edge & P_START) != 0;
    B(0x800421C6u) = B(0x800421C7u) = 0;    /* the reset of SELECT + START on either pad waits: its program would
                                               be read over this one */
    if (!end && !list_start) return;
    PAD_LAST(s_side) = PAD_WORD(s_side);    /* the pause does not see this press as a new one */
    W(HOOK) = s_stock;
    psx_flush_cache();
    list_state = 0;
}

/* pos: where the music stood before this was read (CdlGetlocP). The game's driver sets its speed, its
 * channel and the start of the track; the end of the pause then only starts to read. */
void pause_init(u32 side, const u8 *pos) {
    ((int (*)(int))0x8004F0A0u)(H(0x80053DC4u));
    ((int (*)(u32, const void *, void *))0x800128F0u)(2, pos + 5, 0);
    s_side = side;
    s_prev = 0xFFFF;
    list_state = 1;
    core_list_open((int)side * 2);
    s_stock = W(HOOK);
    W(HOOK) = JAL(pause_present);
    psx_flush_cache();
}
