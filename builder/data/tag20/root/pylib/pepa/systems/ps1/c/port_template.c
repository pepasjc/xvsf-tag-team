/* port_template.c: starting point for a game's ex_ach port (copy into the project).
 *
 * The runtime (ex_ach.c) is entered from the game's PutDispEnv call site:
 * patch that `jal PutDispEnv` to `jal ex_ach_putdispenv` (build_ex returns its
 * address). ex_ach reads the pad, runs port_tick(), draws its overlay with the
 * GP0 renderer (psx_osd.c) on the buffer about to be shown, then calls the
 * original PutDispEnv through port_orig_putdispenv().
 *
 * Fill in the GAME_* addresses (or pass them with -D) and the achievement list.
 * Optional hooks (weak in ex_ach.c): port_in_native_menu(), port_native_popup().
 * Override port_popup_y(dw, dh) to clear the HUD and action. See docs/popup.md.
 */
#include "ex_ach.h"

#ifndef GAME_PUTDISPENV
#define GAME_PUTDISPENV 0x80000000u   /* PsyQ PutDispEnv(DISPENV *) */
#endif
#ifndef GAME_DRAWSYNC
#define GAME_DRAWSYNC   0x80000000u   /* PsyQ DrawSync(int) */
#endif
#ifndef GAME_PAD_ADDR
#define GAME_PAD_ADDR   0x80000000u   /* u16 buttons held, active high */
#endif
#ifndef GAME_VSYNC_CNT
#define GAME_VSYNC_CNT  0x80000000u   /* u32 vblank counter */
#endif

const char port_game_title[] = "GAME TITLE";
const char port_card_file[]  = "BESLUS-00000EXACH";

const ach_def_t port_achs[] = {
    { "FIRST WIN", "WIN A MATCH", 5 },
    { "PERFECT",   "WIN A ROUND WITHOUT DAMAGE", 10 },
};
const uint8_t port_ach_count = sizeof(port_achs) / sizeof(port_achs[0]);

void port_orig_putdispenv(psx_dispenv_t *env) {
    ((void (*)(psx_dispenv_t *))GAME_PUTDISPENV)(env);
}

void port_orig_drawsync(int mode) {
    ((int (*)(int))GAME_DRAWSYNC)(mode);
}

uint16_t port_read_pad(void) {
    return *(volatile uint16_t *)GAME_PAD_ADDR;
}

uint32_t port_vblank_count(void) {
    return *(volatile uint32_t *)GAME_VSYNC_CNT;
}

void port_tick(uint8_t hidden_on, uint8_t inf_super_on, uint8_t ach_enabled) {
    (void)hidden_on; (void)inf_super_on;
    if (!ach_enabled) return;
    /* read game RAM here and call ex_ach_unlock(i) when a condition is met */
}

uint8_t port_need_osd(void) {
    return 0u;
}

void port_draw_osd(int dw, int dh) {
    (void)dw; (void)dh;
}
