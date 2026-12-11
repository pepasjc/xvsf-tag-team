/* mtteam.h: MvC (SLUS-01059) part of common/mtap/mtteam.c (TEAM VERSUS; games/mvc/docs/TEAM_VERSUS.md).
   Draw hook: 0x80022ffc `jal 0x800252a0` (stock 0x0c0094a8), the main frame's first call after the frame begin (0x8002097c
   resets the text sprites / clears the OTs before it): mt_draw runs the stock call, then adds the panel / markers.
   Text: 0x80020f10(text, x << 16 | y, advance << 24 | colour << 16 | layer), screen = (x - 0x40, y - 8), kind 0 = the 8x8
   ASCII font; layer 1 (drawn by 0x80020bac after the sprite layers: on top of the select and the fight).
   Panel: two opaque TILEs added to layer 1 with the game's own addprim 0x80020818(prim, layer) before the text (no E1:
   the text's tpage prims stay valid; no DrawSync, no DrawOTag of ours).  Colours = text CLUT indices (table 0x800264f8). */
#define MT_DRAW_AT      0x80022ffc
#define MT_DRAW_W       0x0c0094a8
#define MT_DRAW_STOCK() ((f_void)0x800252a0u)()
#define MT_ADDPRIM(p)   ((void (*)(void *, int))0x80020818u)((p), 1)
#define MT_TEXT(s, x, y, c) ((void (*)(const char *, uint32_t, uint32_t))0x80020f10u)((s), (uint32_t)((x) + 0x40) << 16 | (uint32_t)((y) + 8), 8u << 24 | (uint32_t)(c) << 16 | 1)
/* battle pause: owner byte 0x8007b742 = the side that paused (0xff none) while the pause state 0x8007b6e8 == 2 (set by
   0x80029d78 when the pause starts).  The owner byte alone is not enough: resuming from a side-2 pause leaves it 0 for one
   frame with the pause already over, and the routing then gave side 2 a 0 word for that frame -> the held START came back
   as a new edge and paused again (side-2 pads could not resume). */
#define MT_PAUSE_OWNER() (U8(0x8007b6e8u) == 2 ? U8(0x8007b742u) : 0xff)
/* select: both picks of side s made (picks byte 0x8007cfae + s * 0x1a = 2): the screens after them follow the 1ST seat */
#define MT_SEL_POST(s)  (S8(0x8007cfaeu + (s) * 0x1a) >= 2)
#define MT_MENU_PAD     0x8007b741u                   /* the main menu's confirming pad (0 / 1) */
/* marker: under the side's HUD block (portrait / names / assist row), left or right edge.  (Not over the character: the
   fight camera zooms, so object x - layer x is not the screen x.) */
#define MT_MARK_X(s)    ((s) ? 344 : 16)
#define MT_MARK_Y       84
#define MT_COL_P1   0x02         /* red */
#define MT_COL_P2   0x14         /* cyan */
#define MT_COL_P3   0x04         /* yellow */
#define MT_COL_P4   0x20         /* green */
#define MT_COL_CPU  0x22         /* grey */
#define MT_COL_HEAD 0x24         /* light cyan */
#define MT_COL_TEXT 0x10         /* white */
#define MT_PX 52
#define MT_PY 60
#define MT_PW 280
#define MT_PH 92
#define MT_RGB_FILL 0x401008     /* (TILE colour word: 0xBBGGRR) dark blue */
#define MT_RGB_EDGE 0xd09050     /* light blue frame */
