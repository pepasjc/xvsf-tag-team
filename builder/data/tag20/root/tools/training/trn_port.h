/* X-Men vs. Street Fighter (US addresses): the port header of the shared training mode
 * (common/training/README.md). Fields are offsets into a fighter's object of 0x348 bytes. */
#ifndef TRN_PORT_H
#define TRN_PORT_H

/* A tag exchanges the characters and keeps the objects, so these two are always the fighters on
 * point. The player is side 0 on either pad: the module sets trn_flip when TRAINING was started
 * from the second one. The list in the pause of the other modes has no such flip. */
#ifdef TRN_MODULE
extern u32 trn_flip;
#else
#define trn_flip 0u
#endif
#define SEAT(s)     ((u32)(s) ^ trn_flip)
#define OBJ(s)      (0x80042A10u + SEAT(s) * 0x348u)
#define MATE(o)     W((o) + 0x234u)             /* the partner's object */
#define CHAR(o)     (B((o) + 0x54u) >> 1)
#define FIGHTER(s)  CHAR(OBJ(s))
#define N_FIGHTERS  18u                         /* 18 is Chun-Li again, for the second one in a fight */
#define RIGHT(s)    B(OBJ(s) + 0xB0u)
#define POS_X(s)    SH(OBJ(s) + 0x0Cu)
#define POS_Y(s)    SH(OBJ(s) + 0x10u)
#define CAMERA      W(0x8003EA4Cu + (B(OBJ(0) + 0x28u) & 0xFCu))
#define CAM_X       SH(CAMERA + 0x0Cu)
#define CAM_Y       SH(CAMERA + 0x10u)
#define CAM_LEFT    SH(CAMERA + 0x68u)
#define CAM_RIGHT   SH(CAMERA + 0x6Au)

#define MODE        B(0x8004218Cu)              /* 1 arcade, 2 versus, 3 training */
#define GAME        0x80042180u                 /* state of the mode: +0 run or pause, +2 +3 pause menu */
#define PAUSED      (B(GAME) == 2u)
#define PHASE       B(0x80042348u)              /* of the round: 8 = live */
#define STAGE       B(0x80042781u)
#define PLAYERS     B(0x80042771u)              /* bit per pad that a person plays */
#define TAG_OFF     B(0x80057FD4u)

#define MAPPED(s)   H(0x8004230Au + SEAT(s) * 2u)           /* pad as the game's buttons */
#define KEYMAP(s)   ((volatile u16 *)(0x80041DF0u + SEAT(s) * 0xA0u))   /* by bit of the raw pad */
#define PAD_WORD(s) H(0x8004C2B0u + SEAT(s) * 2u)
static inline u16 raw_pad(u32 w) { return (u16)((w & 0xFFu) << 8 | (w & 0xFFFFu) >> 8); }
#define RAW_PAD(s)  raw_pad(PAD_WORD(s))
#define PORT_SEED   H(0x80060A98u)

/* Sounds */
#define SFX_MOVE     0x84
#define SFX_CONFIRM  0x82
#define SFX_PAUSE    0x82
#define port_sfx     ((void (*)(int))0x8004D544u)

/* Drawing: on top of the finished picture. The list in the pause sends the words itself, the training mode has a list. */
#define PORT_PIO
#ifdef TRN_MODULE
#define PORT_LIST_WORDS 384u
#endif
#define PORT_DX 8
#define PORT_DY 8
#define port_loadimage(r, p) ((int (*)(const s16 *, const void *))0x80016718u)(r, p)
#define port_drawsync()      ((int (*)(int))0x80016454u)(0)
#define port_lines()         ((u16)(H(0x1F801110u) - H(0x80020FACu)))    /* what the game's VSync counts */
#define PORT_LINES_BUSY 200u
#define PORT_LINES_LATE 256u
#define port_drawotag(p)     ((void (*)(const u32 *))0x80016A54u)(p)

/* The game's letters, its palettes 0x30 to 0x34 in line 496 to 500 at x 320, and the place of the arrows */
#define PORT_GAME_FONT
#define PORT_FONT_TPAGE  0x1Fu
#define PORT_FONT_U      0u
#define PORT_FONT_V      0xE0u
#define PORT_CLUT_GOLD   0x7C14u
#define PORT_CLUT_GREEN  0x7C54u
#define PORT_CLUT_RED    0x7C94u
#define PORT_CLUT_WHITE  0x7CD4u
#define PORT_CLUT_SIGN   0x7D14u
#define PORT_ARROW_X     660
#define PORT_ARROW_Y     472
#define PORT_ARROW_TPAGE 0x1Au
#define PORT_INK         0x55443211u        /* a letter's colours from its first line (the lowest digit) to its last */
#define PORT_INK_SHADOW  6u
#define PORT_INK_EMPTY   15u
/* The large letters of its menus, centred. Its own routines draw at once while this byte is set. */
static inline void port_title(const char *s) {
    int n = 0;
    while (s[n]) n++;
    B(0x8003D918u) = 1;
    ((void (*)(const char *, int, int, int, int, int))0x8002D850u)(s, 0xFF - n * 8, 0x16, 0x10, 0x30, 1);
    B(0x8003D918u) = 0;
}

/* Layout on the 366 x 224 picture */
#define PANEL_X 8
#define PANEL_W 350
#define PANEL_Y 0
#define PANEL_H 216
#define MARGIN  8
#define ROWS_Y  28
#define ROW_H   10
#define VALUE_X 164
#define LIST_ROWS 16u
#define MENU_ROWS 16u
#define INPUTS_X1 14
#define INPUTS_X2 276
#define INPUTS_Y  72
#define STATS_X   126
#define STATS_Y   60
#define SAY_Y     166

#define PORT_NEUTRAL_LATE 0u                /* a press counts on the first neutral frame (measured, tests/training_scen.py) */

/* Views of the list: 1P's two fighters, then the other team's. The dummy of a training fight has
 * no partner, Apocalypse has neither a partner nor a list, and with TAG OFF nobody plays a partner. */
#define PORT_VIEWS     4
#define PORT_TRN_VIEWS 3
static inline u32 view_obj(int v) { u32 o = OBJ(v >> 1); return v & 1 ? MATE(o) : o; }
#define port_view_empty(v) (CHAR(view_obj(v)) == 8u || (TAG_OFF && ((v) & 1)))
static inline u32 port_view_fighter(int v) { u32 c = CHAR(view_obj(v)); return c == 18u ? 11u : c; }
static inline int port_view_side(int v) { return v >> 1; }
static inline u16 port_mapped(int s, u32 raw) {
    volatile u16 *k = KEYMAP(s);
    while (raw >>= 1) k++;
    return *k;
}

/* Menu and pads. A tap of SELECT is the game's taunt: it compares the pad with the one of the frame before. */
#define PAD_LAST(s) H(0x800420D0u + SEAT(s) * 2u)
static inline u16 port_pad(int s) { return MAPPED(s) & (G_DIR | G_BTN); }
static inline u8 port_select_held(void) { return PAD_WORD(0) >> 8 & 1u; }
#define port_select_hide()   (PAD_WORD(0) &= (u16)~0x100u)
#define port_select_press()  (PAD_WORD(0) |= 0x100u, PAD_LAST(0) &= (u16)~0x100u)
#define port_sys_keep()      ((u32)PAD_LAST(0) << 16 | PAD_WORD(0))
#define port_sys_back(k)     (PAD_LAST(0) = (u16)((k) >> 16), PAD_WORD(0) = (u16)(k))
#define port_pause_hold(st)  ((void)0)
#define port_present         ((void (*)(void))0x800289C4u)     /* the game's own menus */

#define PORT_SUPER_JUMP                         /* the dummy's stance has it */

/* Settings of this game, behind the shared ones */
enum { C_MATE = N_SHARED_CFG, N_CFG };

/* Recordings: bottom of the interrupt stack of libetc, which only TEAM VERSUS uses otherwise */
#define PORT_REC_AT 0x80021080u
#define REC_MAX     294u
#define PORT_MAX_PATCHES 16u

#endif
