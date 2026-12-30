/* X-Men vs. Street Fighter: the game's pause menu with COMMAND LIST as its second row. Each of the two functions
 * has the place of the game's own one (build.py): the input at 0x800294A4, the picture at 0x80029278. */
#include "trn.h"
#include "pause.h"

void pl_text(const char *, int, int, int, int, int);    /* the game's large letters */
#define CURSOR  st[0x21]
enum { CONTINUE, COMMANDS, KEYS, QUIT, ROWS };

/* 13 bytes each, from the game's own table with one letter more on the left, where COMMAND LIST starts (build.py) */
const char pl_names[] = PL_NAMES;

/* PAD_OK: the button of this disc, from the word of the game's own routine (build.py) */
void pl_input(u8 *st) {
    u32 side = st[0xE], now = H(0x8004C2B0u + side * 2u), edge = now & ~(u32)H(0x800420D0u + side * 2u);
    B(0x8004218Fu) = 3;                 /* the present draws the menu */
    if (edge & 0x5000u) {               /* up, down */
        u32 up = edge >> 12 & 1u;
        CURSOR = (CURSOR + (up ? ROWS - 1u : 1u)) % ROWS;
        port_sfx(0x85 - (int)up);
    }
    if (!(edge & PAD_OK)) return;
    port_sfx(SFX_CONFIRM);
    if (CURSOR == COMMANDS) pl_open(st);
    else if (CURSOR == KEYS) {
        st[0x76] = st[0x77] = 0;
        st[3] = 3;
    } else if (CURSOR == QUIT) {
        st[0x16] = 2;                   /* the question starts on NO */
        st[3] = 2;
    } else st[3] = 0;
}

void pl_draw(const u8 *st) {
    for (int i = 0; i < ROWS; i++) pl_text(pl_names + i * 13, 0xA0, 0x50 + i * 0x20, 0x10, CURSOR == i ? 0x30 : 0x33, 1);
}
