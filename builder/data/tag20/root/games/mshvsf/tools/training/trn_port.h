/* Marvel Super Heroes vs. Street Fighter (US addresses): the port header of the shared training mode
 * (common/training/README.md). Fields are offsets into a fighter's object. */
#ifndef TRN_PORT_H
#define TRN_PORT_H

/* The player is side 0 on either pad: the module sets trn_flip when TRAINING was started from the
 * second one. The list in the pause of the other modes has no such flip. */
#ifdef TRN_MODULE
extern u32 trn_flip;
#else
#define trn_flip 0u
#endif
#define SEAT(s)     ((u32)(s) ^ trn_flip)
#define OBJ(s)      W(0x80070818u + SEAT(s) * 8u)   /* the fighter on point: a tag changes the pointer */
#define MATE(o)     W((o) + 0x268u)             /* the partner's object */
#define CHAR(o)     (B((o) + 0x4Eu) >> 1)
#define FIGHTER(s)  CHAR(OBJ(s))
#define N_FIGHTERS  26u
#define RIGHT(s)    B(OBJ(s) + 0xAFu)
#define POS_X(s)    SH(OBJ(s) + 0x0Cu)
#define POS_Y(s)    SH(OBJ(s) + 0x10u)
#define CAMERA      W(0x80068E18u + (B(OBJ(0) + 0x2Eu) & 0xFCu))
#define CAM_X       SH(CAMERA + 0x0Cu)
#define CAM_Y       SH(CAMERA + 0x10u)
#define CAM_LEFT    SH(CAMERA + 0x68u)
#define CAM_RIGHT   SH(CAMERA + 0x6Au)

#define MODE        B(0x800250ACu)              /* 0 arcade, 1 versus, 2 training, 5 HERO BATTLE */
#define GAME        0x80025040u                 /* state of the mode: +0 run or pause, +2 +3 pause menu */
#define PAUSED      (B(GAME) == 2u)
#define PHASE       B(0x80070778u)              /* of the round: 8 = live */
#define SCENE       H(0x80070A94u)              /* 8 = fight */
#define TAG_OFF     B(0x800243CAu)
#define IS_HEAVY(f) ((f) == 13u || (f) == 20u)      /* Zangief, Mech-Zangief: no back dash, 3 buttons = lariat */

#define MAPPED(s)   H(0x80070770u + SEAT(s) * 2u)           /* pad as the game's buttons */
#define KEYMAP(s)   ((volatile u16 *)(0x80027D10u + SEAT(s) * 0x20u))   /* by bit of the raw pad */
#define PAD_WORD(s) H(0x80027D60u + SEAT(s) * 2u)           /* raw pad, its two bytes the other way round */
#define TAUNT       B(0x80070B09u)              /* SELECT, a bit a side */
#define TAUNT_PREV  B(0x80070B02u)
static inline u16 raw_pad(u32 w) { return (u16)((w & 0xFFu) << 8 | (w & 0xFFFFu) >> 8); }
#define RAW_PAD(s)  raw_pad(PAD_WORD(s))
#define PORT_SEED   H(0x800250B8u)

/* Sounds */
#define SFX_MOVE     0x84
#define SFX_CONFIRM  0
#define SFX_PAUSE    0
static inline void port_sfx(int n) {
    if (n) ((void (*)(int))0x8007B2CCu)(n);
    else ((void (*)(int))0x8007BDCCu)(0);
}

/* Drawing: straight to the GPU, on top of the finished picture */
#define PORT_PIO
#define PORT_DX 0
#define PORT_DY 0
#define port_loadimage(r, p) ((int (*)(const s16 *, const void *))0x80010E90u)(r, p)
#define port_drawsync()      ((int (*)(int))0x80010BE4u)(0)

/* The game's small letters and its palettes 0x20 to 0x23 and 0x28 in line 480 to 488 at x 16 */
#define PORT_GAME_FONT
#define PORT_FONT_TPAGE  0x0Fu
#define PORT_FONT_U      0u
#define PORT_FONT_V      0xE0u
#define PORT_CLUT_GOLD   0x7801u
#define PORT_CLUT_RED    0x7841u
#define PORT_CLUT_GREEN  0x7881u                /* it has no green ones: these are blue */
#define PORT_CLUT_WHITE  0x78C1u
#define PORT_CLUT_SIGN   0x7A01u
#define SIGN_SQ          "\x9B"
#define SIGN_TRI         "\x9C"
#define SIGN_X           "\x9D"
#define SIGN_CIR         "\x9E"
#define PORT_IS_ARROW(c) ((c) - 0x70u < 10u)
/* The pages of the sprites are 240 lines high: the arrows are in the lines below one of them */
#define PORT_ARROW_X     448
#define PORT_ARROW_Y     240
#define PORT_ARROW_TPAGE 0x07u
#define PORT_INK         0x65443210u            /* a letter's colours from its first line (the lowest digit) to its last */
#define PORT_INK_SHADOW  6u
#define PORT_INK_EMPTY   15u

/* The large letters of its menus, centred from line 13 on. Its own routines draw at once while this byte is set. */
static inline void port_title(const char *s) {
    char t[24] __attribute__((aligned(4)));
    u32 n = 0;
    for (char c; n < 23u && (c = s[n]); n++) t[n] = c == '-' ? '?' : c == '.' ? '*' : c;    /* where they have these two */
    t[n] = 0;
    B(0x8002474Cu) = 1;
    ((void (*)(const char *, u32, u32))0x80022E20u)(t, (256u - n * 8u) << 16 | 21u, 0x10244001u);
    B(0x8002474Cu) = 0;
}

/* Layout on the 384 x 240 picture */
#define PANEL_X 24
#define PANEL_W 336
#define PANEL_Y 0
#define PANEL_H 229
#define MARGIN  8
#define ROWS_Y  34
#define ROW_H   10
#define VALUE_X 178
#define LIST_ROWS 14u                           /* of the shared page, which is not used: list.c */
#define MENU_ROWS 16u
#define INPUTS_X1 14
#define INPUTS_X2 294
#define INPUTS_Y  72
#define STATS_X   134
#define STATS_Y   60
#define SAY_Y     166

/* Views of the list: 1P's two fighters, then the other team's. The dummy of a training fight has no partner. */
#define PORT_VIEWS     4
#define PORT_TRN_VIEWS 3
static inline u32 view_obj(int v) { u32 o = OBJ(v >> 1); return v & 1 ? MATE(o) : o; }
static inline u32 port_view_fighter(int v) { return CHAR(view_obj(v)); }
static inline int port_view_side(int v) { return v >> 1; }
/* TAG OFF: a partner only assists, nobody plays him. The bosses that fight alone: his slot holds the same fighter again, or nothing */
static inline int view_empty(int v) {
    u32 o = view_obj(v);
    return (v & 1) && (TAG_OFF || !o || CHAR(o) == port_view_fighter(v - 1));
}
#define port_view_empty(v) view_empty(v)
/* A key set to two or three buttons is not a button's sign */
static inline u16 port_mapped(int s, u32 raw) {
    volatile u16 *k = KEYMAP(s);
    while (raw >>= 1) k++;
    return *k & (*k - 1u) ? 0 : *k;
}

/* Menu and pads. SELECT is the taunt: it goes through when it is let go without another key. */
static inline u16 port_pad(int s) { return MAPPED(s) & (G_DIR | G_BTN); }
static inline u8 port_select_held(void) { return PAD_WORD(0) >> 8 & 1u; }
static inline void port_select_hide(void) { TAUNT &= (u8)~(1u << SEAT(0)); }
static inline void port_select_press(void) { TAUNT |= (u8)(1u << SEAT(0)); TAUNT_PREV &= (u8)~(1u << SEAT(0)); }
#define port_sys_keep()      0u
#define port_sys_back(k)     ((void)(k))
#define port_pause_hold(st)  ((void)0)
#define port_present         ((void (*)(void))0x80022D64u)     /* the game's own menus */

#define PORT_SUPER_JUMP                         /* the dummy's stance has it */

/* Settings of this game, behind the shared ones */
enum { C_MATE = N_SHARED_CFG, C_CPU, C_COCKPIT, N_CFG };

/* Recordings: bottom of the interrupt stack, which only TEAM VERSUS uses otherwise */
#define PORT_REC_AT 0x8001D304u
#define REC_MAX     264u
#define PORT_MAX_PATCHES 8u

#endif
