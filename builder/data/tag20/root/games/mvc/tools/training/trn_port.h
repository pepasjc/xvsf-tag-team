/* Marvel vs. Capcom (US addresses): the port header of the shared training mode
 * (common/training/README.md). Fields are offsets into a fighter's object of 0x408 bytes. */
#ifndef TRN_PORT_H
#define TRN_PORT_H

/* The pointers follow a tag, so OBJ is always the fighter on point. The player is side 0 on either
 * pad: the module sets trn_flip when TRAINING was started from the second one. The list in the
 * pause of the other modes has no such flip. */
#ifdef TRN_MODULE
extern u32 trn_flip;
#else
#define trn_flip 0u
#endif
#define SEAT(s)     ((u32)(s) ^ trn_flip)
#define OBJ(s)      W(0x8007B8C8u + SEAT(s) * 8u)
#define MATE(o)     W((o) + 0x2A8u)             /* the partner's object */
#define CHAR(o)     ((u32)H((o) + 0x4Eu) >> 1)
#define FIGHTER(s)  CHAR(OBJ(s))
#define N_FIGHTERS  23u                         /* 1 to 22; 0 is nobody */
#define RIGHT(s)    B(OBJ(s) + 0xCBu)
#define POS_X(s)    SH(OBJ(s) + 0x0Cu)
#define POS_Y(s)    SH(OBJ(s) + 0x10u)
#define CAM_X       SH(0x8007B664u)
#define CAM_Y       SH(0x8007B668u)
#define CAM_LEFT    SH(0x8007B6C0u)
#define CAM_RIGHT   SH(0x8007B6C2u)

#define GAME        0x8007B6E8u                 /* state of the mode: +0 run or pause, +2 +3 pause menu */
#define MODE        B(0x8007B740u)              /* 0 arcade, 1 versus, 2 team versus, 3 training */
#define PAUSED      (B(GAME) == 2u)
#define PHASE       B(0x8007B828u)              /* of the round: 8 = live */
#define PLAYERS     B(0x8007BDC9u)              /* bit per pad that a person plays */
#define TAG_OFF     B(0x80011768u)

#define KEYMAP(s)   ((volatile u16 *)(0x80028810u + SEAT(s) * 0x20u))   /* by bit of the raw pad */
#define PAD_WORD(s) H(0x800287B0u + SEAT(s) * 2u)
static inline u16 raw_pad(u32 w) { return (u16)((w & 0xFFu) << 8 | (w & 0xFFFFu) >> 8); }
#define RAW_PAD(s)  raw_pad(PAD_WORD(s))
#define PORT_SEED   H(0x80084E46u)

/* Sounds */
#define SFX_MOVE     1
#define SFX_CONFIRM  0
#define SFX_PAUSE    0
static inline void port_sfx(int i) { ((void (*)(int))(i ? 0x80085A7Cu : 0x800863A4u))(0); }

/* Drawing: straight to the GPU, before the main loop shows the finished picture */
#define PORT_PIO
#define port_present()       ((void)0)
#define port_loadimage(r, p) ((int (*)(const s16 *, const void *))0x80011B10u)(r, p)
#define port_drawsync()      ((int (*)(int))0x80011864u)(0)
/* The game's letters and signs (list.c). A colour is a tint, 0xBBGGRR, of the grey palette of the small letters. The arrows
 * lie in the tile cache of ARCADE and VERSUS, which TRAINING does not use. */
#define PORT_GAME_FONT
#define PORT_OWN_GLYPH
#define PORT_FONT_TPAGE  0x0Eu
#define PORT_CLUT_WHITE  0xFFFFFFu
#define PORT_CLUT_GOLD   0x30C8FFu
#define PORT_CLUT_GREEN  0x30F030u
#define PORT_CLUT_RED    0x4848FFu
#define PORT_ARROW_X     128
#define PORT_ARROW_Y     480
#define PORT_ARROW_TPAGE 0x12u
#define PORT_INK         0xCCCCCCCCu
#define PORT_INK_SHADOW  14u
#define PORT_INK_EMPTY   15u
void port_title(const char *s);

/* Layout on the 384 x 224 picture, whose first line is 8 */
#define PANEL_X 8
#define PANEL_W 368
#define PANEL_Y 0
#define PANEL_H 231
#define MARGIN  8
#define ROWS_Y  36
#define ROW_H   10
#define VALUE_X 172
#define LIST_ROWS 14u
#define MENU_ROWS 17u
#define INPUTS_X1 10
#define INPUTS_X2 294
#define INPUTS_Y  78
#define STATS_X   136
#define STATS_Y   62
#define SAY_Y     168

/* Views of the list: 1P's two fighters, then the other team's. The dummy of a training fight has no
 * partner; a side with a special partner has the same fighter in both places. */
#define PORT_VIEWS     4
#define PORT_TRN_VIEWS 3
static inline u32 view_obj(int v) { u32 o = OBJ(v >> 1); return v & 1 ? MATE(o) : o; }
#define port_view_empty(v) ((v) & 1 && CHAR(view_obj(v)) == CHAR(view_obj((v) ^ 1)))
static inline u32 port_view_fighter(int v) { return CHAR(view_obj(v)); }
static inline int port_view_side(int v) { return v >> 1; }
/* Three buttons on one key count as none: a sign stands for one button */
static inline u16 port_mapped(int s, u32 raw) {
    volatile u16 *k = KEYMAP(s);
    while (raw >>= 1) k++;
    u16 b = *k;
    return b & (b - 1u) ? 0 : b;
}

/* Menu and pads. The pad word of a side is made here from the raw one: the module writes its own
 * over the game's. */
static inline u16 port_pad(int s) {
    volatile u16 *k = KEYMAP(s);
    u16 p = 0;
    for (u32 w = PAD_WORD(s) & 0xF0FFu; w; w >>= 1, k++) if (w & 1u) p |= *k;
    return p & (G_DIR | G_BTN);
}
static inline u8 port_select_held(void) { return PAD_WORD(0) >> 8 & 1u; }
#define port_select_hide()   (B(0x8007BE49u) &= (u8)~(1u << SEAT(0)))
#define port_select_press()  ((void)0)
#define port_sys_keep()      0u
#define port_sys_back(k)     ((void)(k))
#define port_pause_hold(st)  ((void)0)

#define PORT_SUPER_JUMP                         /* the dummy's stance has it */

/* Settings of this game, behind the shared ones */
enum { C_MATE = N_SHARED_CFG, C_LEVEL, C_COCKPIT, N_CFG };

#ifdef TRN_MODULE
extern u16 trn_rec[];
#endif
#define PORT_REC_AT trn_rec
#define REC_MAX     600u
#define PORT_MAX_PATCHES 24u

/* Resident part (load.c): settings of the session, kept until the console is reset */
#define SAVED 28u
extern u8 trn_saved[SAVED];

#endif
