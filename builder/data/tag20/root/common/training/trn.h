/* trn.h: interface of the shared training mode (common/training/README.md).
 *
 *   trn_core.c   command list, font, panel, text, pause prompt; a game's core file includes it
 *   trn_main.c   dummy, menu, recordings, displays; a game's training file includes it
 *   trn_port.h   the game's addresses, fields and small functions (games/<game>/.../training)
 *
 * "side" is 0 for 1P and 1 for the dummy. In a tag game it means the fighter on point. "view" is
 * a fighter whose list can be shown. PORT_VIEWS is their number in a fight, PORT_TRN_VIEWS in a
 * training fight when that is another one: three in the tag games, whose dummy has no partner.
 * The game's views are 1P's fighters first, then the other side's. */
#ifndef TRN_H
#define TRN_H

typedef unsigned char  u8;
typedef unsigned short u16;
typedef unsigned int   u32;
typedef signed char    s8;
typedef short          s16;

#define W(a)  (*(volatile u32 *)(a))
#define H(a)  (*(volatile u16 *)(a))
#define SH(a) (*(volatile s16 *)(a))
#define B(a)  (*(volatile u8 *)(a))
#define SB(a) (*(volatile s8 *)(a))
#define JAL(t) (0x0C000000u | (((u32)(t) >> 2) & 0x03FFFFFFu))
#define J(t)   (0x08000000u | (((u32)(t) >> 2) & 0x03FFFFFFu))

/* The pad as the PlayStation sends it, pressed = 1 */
#define P_SELECT 0x0001u
#define P_START  0x0008u
#define P_UP     0x0010u
#define P_RIGHT  0x0020u
#define P_DOWN   0x0040u
#define P_LEFT   0x0080u
#define P_DIR    0x00F0u
#define P_TRI    0x1000u
#define P_CIR    0x2000u
#define P_CROSS  0x4000u
#define P_SQ     0x8000u

/* The pad as the game's buttons: the same word in the four Marvel fighters of this engine */
enum { G_R = 1, G_L = 2, G_D = 4, G_U = 8, G_LP = 0x10, G_MP = 0x20, G_HP = 0x40,
       G_LK = 0x100, G_MK = 0x200, G_HK = 0x400 };
#define G_DIR 0x000Fu
#define G_P   0x0070u
#define G_K   0x0700u
#define G_BTN 0x0770u

/* What the training module gives the core while it is in RAM */
typedef struct {
    void (*pause)(s16 *st, u32 p);      /* START menu, instead of the pause screen */
    void (*fini)(void);                 /* take every patch out */
    void *out;                          /* settings and measurements, read by the tests */
} trn_iface_t;

/* trn_core.c */
extern const trn_iface_t *volatile core_trn;
extern u8 core_list_on;
void core_list_open(int view);
int  core_list_step(u16 now, u16 edge); /* 1 = closed */
u16  core_repeat(u16 now, u16 edge);
void core_font(void);
int  core_begin(void);                  /* 0 = this frame's drawing list has it already */
void core_end(void);
void core_rect(int x, int y, int w, int h, u32 col);
void core_outline(int x, int y, int w, int h, u32 col);
void core_panel(const char *title);
void core_glyph(int x, int y, char ch, u32 col);
void core_text(int x, int y, const char *s, u32 col);
const char *core_nth(const char *s, u32 i);
const char *core_move(int fighter, u32 i);  /* name in row i of the fighter's own list */
int  core_button(int x, int y, int side, u32 bit);
extern const char core_arrow[];

/* Rows of the training menu. label, setting, number of values (0 = an action), values. */
enum { A_RESET = 0xF0, A_CLEAR, A_EXIT, A_LIST };
#define N_DYN 0xFE                  /* the row's values depend on the dummy's fighter */
typedef struct { const char *label; u8 cfg, n; const char *vals; } item_t;

/* Settings the shared code knows. A game adds its own behind them (PORT_CFG in trn_port.h) and
 * gives the rows in its own order (trn_items). Zero is the default of every row. */
enum {
    C_HP_MODE, C_HP1, C_HP2, C_POW1, C_POW2, C_TIMER, C_STANCE, C_GUARD, C_ESCAPE, C_RISE, C_STUN,
    C_REV, C_REVMOVE, C_REVSTR, C_SLOT, C_PLAY, C_PLAYGUARD, C_INPUTS, C_DAMAGE, C_FRAMES, C_GAUGES, C_BOXES,
    N_SHARED_CFG
};

#include "trn_port.h"

#ifdef PORT_GAME_FONT                   /* a colour is a palette of the game's letters */
#define WHITE PORT_CLUT_WHITE
#define GOLD  PORT_CLUT_GOLD
#define CYAN  PORT_CLUT_GREEN
#define GREEN PORT_CLUT_GREEN
#define RED   PORT_CLUT_RED
#define GRAY  PORT_CLUT_WHITE
#define FAINT PORT_CLUT_WHITE           /* over the picture of a fight: green is lost in the trees */
#define CH_W  8
#define ARROW_D  "\x92"                 /* 0x90 and the digit of the direction on a numeric keypad */
#define ARROW_L  "\x94"
#define ARROW_R  "\x96"
#define ARROW_U  "\x98"
#ifndef SIGN_SQ                         /* the button signs follow each other in the game's letters */
#define SIGN_SQ  "\x81"
#define SIGN_X   "\x82"
#define SIGN_TRI "\x83"
#define SIGN_CIR "\x84"
#endif
#else                                   /* 0xBBGGRR; 0x80 keeps a texel as it is */
#define WHITE 0x808080u
#define GOLD  0x206880u
#define CYAN  0x807830u
#define GREEN 0x387838u
#define RED   0x303880u
#define GRAY  0x505050u
#define FAINT CYAN
#define CH_W  6
#endif

#ifndef ROW_H                           /* rows of the list and of the training menu */
#define ROW_H   9
#define ROWS_Y  (PANEL_Y + 20)
#define MARGIN  8
#define VALUE_X 154
#endif

/* Values of DUMMY STANCE */
#ifdef PORT_SUPER_JUMP
enum { S_STAND, S_CROUCH, S_JUMP, S_SUPER_JUMP, S_CPU, S_PAD, N_STANCES };
#define STANCES "STAND\0CROUCH\0JUMP\0SUPER JUMP\0CPU\0" "2P PAD"
#else
enum { S_STAND, S_CROUCH, S_JUMP, S_CPU, S_PAD, N_STANCES };
#define STANCES "STAND\0CROUCH\0JUMP\0CPU\0" "2P PAD"
#endif

/* A word of the game's code that the module replaces while it is in RAM. The address of a word is a
 * multiple of 4: its low bits say what to write (a jump is no constant for the compiler). */
typedef struct { u32 va; const void *to; } patch_t;
#define PATCH_WORD(va, v) { (va), (const void *)(v) }
#define PATCH_JAL(va, fn) { (va) | 1u, (const void *)(fn) }
#define PATCH_J(va, fn)   { (va) | 2u, (const void *)(fn) }
#define PATCH_J_NOP(va, fn) PATCH_J(va, fn), PATCH_WORD((va) + 4u, 0)

/* A move the dummy can answer with: row of its own list, slot of the command (port_command),
 * last step of the command, buttons (rev_buttons in trn_main.c) */
typedef struct { u8 row, slot, step, btn; } move_t;

#endif
