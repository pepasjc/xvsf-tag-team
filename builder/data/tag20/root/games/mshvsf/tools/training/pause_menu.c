/* Marvel Super Heroes vs. Street Fighter: the game's pause menu with COMMAND LIST as its second row. pause_menu() is
 * the input and the picture of the menu, pause_question() the picture of QUIT GAME! / YES / NO. They have the place
 * of the game's own three routines, 0x80029404 to 0x800296BC, and are called in their place (build.py). */
#include "trn.h"
#include "pause.h"

/* Functions of the game by their addresses in build.py (GAME_CALLS): a call of a symbol is two words shorter */
void fn_text(const char *, u32 at, u32 colour);
int  fn_pressed(u32 pad, u32 button);                       /* newly pressed, and nothing else held */
int  fn_cd(u32 command, const void *, void *);
void fn_read(int file, u32 to);
void fn_flush_arena(void);
void fn_flush_cache(void);                                  /* tools/tagload/glue.S */
void fn_sfx(int);
void fn_confirm(int);
#define FILE_TABLE  0x800247DC
#define NAMES       ((const char *const *)0x80065038u)      /* CONTINUE, KEY CONFIG, QUIT, then the question's three */
#define PAD_NOW(p)  H(0x80027D60u + (p) * 2u)
#define PAD_LAST(p) H(0x80027DB8u + (p) * 2u)
#define CURSOR      st[0x1C]
#define ANSWER      st[0x10]
#define STATE       st[3]                                   /* 0 PAUSE screen, 1 menu, 2 question, 3 KEY CONFIG */
enum { CONTINUE, COMMANDS, KEYS, QUIT, ROWS };

/* A row in the large letters: bright for the row of the cursor */
static void row(const char *name, u32 at, int dim) {
    fn_text(name, at, dim ? 0x10274001u : 0x10244001u);
}

static void list_open(u8 *st) {
    fn_cd(0x11, 0, (void *)LIST_POS);
    fn_flush_arena();                       /* nothing in it is in use any more */
    fn_read((int)(LIST_FILE - FILE_TABLE) / 8, LIST_AT);
    fn_flush_cache();
    ((void (*)(u8 *))LIST_AT)(st);
}

void pause_menu(u8 *st) {
    u32 pad = st[0x6E];
    if (fn_pressed(pad, 0x1000)) {
        CURSOR = (CURSOR - 1u) % ROWS;
        fn_sfx(0x84);
    } else if (fn_pressed(pad, 0x4000)) {
        CURSOR = (CURSOR + 1u) % ROWS;
        fn_sfx(0x85);
    } else if (PAD_NOW(pad) & ~PAD_LAST(pad) & PAD_OK) {
        fn_confirm(0);
        if (CURSOR == COMMANDS) {
            list_open(st);
            return;
        }
        if (CURSOR == KEYS) {
            st[0xB3] = st[0xB2] = 0;
            STATE = 3;
        } else if (CURSOR == QUIT) {
            ANSWER = 2;                     /* NO */
            STATE = 2;
        } else STATE = 0;
    }
    /* 32 lines a row, the four around the middle of the game's three */
    row(NAMES[0], 0x00B00048, CURSOR != CONTINUE);
    row((const char *)LIST_NAME, 0x00A00068, CURSOR != COMMANDS);
    row(NAMES[1], 0x00B00088, CURSOR != KEYS);
    row(NAMES[2], 0x00B000A8, CURSOR != QUIT);
}

void pause_question(u8 *st) {
    for (u32 i = 0; i < 3u; i++) row(NAMES[3 + i], 0x00B00058 + 0x20 * i, i && ANSWER != i);
}
