/* trn_core.c: command list, font and panel of the training mode, shared by the games.
 * A game's core file includes trn.h, the packed commands and this file. The drawing uses
 * packets the game lends (port_pk_*), so it is double buffered with the rest of the frame. A port
 * without spare packets defines PORT_PIO: the words then go straight to the GPU, and the port calls
 * the drawing when the frame's own lists are done (see trn_draw). */

const trn_iface_t *volatile core_trn;
u8 core_list_on;                        /* 1 = open */
/* One struct: the linker script puts every variable on a word of its own */
static struct { u8 top, view, rep, dirty; u16 prev; } s_v;

/* ------------------------------------------------------------ packets */

#ifdef PORT_LIST_WORDS

/* PORT_PIO with a list of its own: the packets are built while the GPU still draws the frame, and it fetches
 * them itself. A list that is full is sent, and the next part waits for it. */
#define DMA_GPU_AT   W(0x1F8010A0u)
#define DMA_GPU_CTRL W(0x1F8010A8u)
static u32 s_list[PORT_LIST_WORDS];
static struct { u32 *tag, *pk, n, parts; } s_dl;
static u8 s_sign[11];                   /* core_button's answers; no two buttons have the same remainder */
static int port_paused(void);

static void list_open(void) {
    s_dl.tag = s_list;
    s_dl.pk = s_list + 2;
    s_dl.n = 1;
    s_list[1] = 0xE1000400u | PORT_FONT_TPAGE;
}

int core_begin(void) {                  /* the last list can still be on its way */
    while ((DMA_GPU_CTRL & 1u << 24) && (DMA_GPU_AT & 0xFFFFFFu) - ((u32)s_list & 0xFFFFFFu) < sizeof s_list) ;
    list_open();
    s_dl.parts = 0;
    if (port_paused()) for (u32 i = 0; i < sizeof s_sign; i++) s_sign[i] = 0;   /* the keys can change there */
    return 1;
}

void core_end(void) {
    *s_dl.tag = s_dl.n << 24 | 0xFFFFFFu;
    port_drawotag(s_list);
}

/* The next packet: 15 words at most */
static void packet(void) {
    if (s_dl.pk + 16 > s_list + PORT_LIST_WORDS) {
        core_end();
        port_drawsync();
        list_open();
        s_dl.parts = 1;
        return;
    }
    *s_dl.tag = s_dl.n << 24 | ((u32)s_dl.pk & 0xFFFFFFu);
    s_dl.tag = s_dl.pk++;
    s_dl.n = 0;
}

static u32 *words(u32 n) {
    if (s_dl.n + n > 15u) packet();
    s_dl.n += n;
    s_dl.pk += n;
    return s_dl.pk - n;
}

#elif defined PORT_PIO

#define GP0     W(0x1F801810u)
#define GPUSTAT W(0x1F801814u)
static struct { u32 n, page, w[8]; } s_dl;

/* The words of one primitive. The GPU takes 16 in its FIFO once it is ready for a command. */
static void flush(void) {
    if (!s_dl.n) return;
    while (!(GPUSTAT & 1u << 26)) ;
    for (u32 i = 0; i < s_dl.n; i++) GP0 = s_dl.w[i];
    s_dl.n = 0;
}

static u32 *words(u32 n) {
    flush();
    s_dl.n = n;
    return s_dl.w;
}

int core_begin(void) {
    port_drawsync();
    s_dl.page = GPUSTAT & 0x7FFu;       /* the texture page the frame ended with */
    s_dl.n = 0;
    words(1)[0] = 0xE1000400u | PORT_FONT_TPAGE;
    return 1;
}

void core_end(void) {
    words(1)[0] = 0xE1000000u | s_dl.page;
    flush();
    while (!(GPUSTAT & 1u << 26)) ;
}

#else

static struct { u32 *pk, *tag, *end, *first, *ot; } s_dl;

int core_begin(void) {
    s_dl.ot = port_ot();
    s_dl.first = port_pk_first();
    s_dl.end = port_pk_last() - 2;
    u32 base = (u32)s_dl.first & 0xFFFFFFu;
    /* The frame's logic can run twice before the picture: one list is enough */
    u32 a = *s_dl.ot & 0xFFFFFFu;
    for (u32 i = 0; i < 500u && !(a & 0x800000u); i++) {
        if (a == base) return 0;
        a = *(u32 *)(0x80000000u | a) & 0xFFFFFFu;
    }
    s_dl.tag = s_dl.first;
    s_dl.tag[0] = 1;
    s_dl.tag[1] = 0xE1000400u | PORT_FONT_TPAGE;
    s_dl.pk = s_dl.tag + 2;
    s_v.dirty = 3;
    return 1;
}

/* Once a frame without a list: put the packets of this buffer back */
static void clean_packets(void) {
    if (!s_v.dirty || s_v.dirty-- == 3u) return;
    port_pk_restore();
}

/* Room for n words in the open packet, or in a new one: 15 words a packet at most */
static u32 *words(u32 n) {
    u32 c = *s_dl.tag;
    if (c + n > 15u) {
        if (s_dl.pk + n >= s_dl.end) return 0;
        *s_dl.tag = c << 24 | ((u32)s_dl.pk & 0xFFFFFFu);
        s_dl.tag = s_dl.pk++;
        c = 0;
    } else if (s_dl.pk + n >= s_dl.end) return 0;
    *s_dl.tag = c + n;
    u32 *p = s_dl.pk;
    s_dl.pk += n;
    return p;
}

void core_end(void) {
    u32 *p = words(1);
    if (p) p[0] = PORT_TPAGE_AFTER;
    *s_dl.tag = *s_dl.tag << 24 | (*s_dl.ot & 0xFFFFFFu);
    *s_dl.ot = (*s_dl.ot & 0xFF000000u) | ((u32)s_dl.first & 0xFFFFFFu);
}

#endif

#ifndef PORT_DX                         /* the picture's first pixel in the game's drawing offset */
#define PORT_DX 0
#define PORT_DY 0
#endif
static u32 xy(int x, int y) { return (u32)(y + PORT_DY) << 16 | ((u32)(x + PORT_DX) & 0xFFFFu); }

void core_rect(int x, int y, int w, int h, u32 col) {
    u32 *p = words(3);
    if (!p) return;
    p[0] = 0x60000000u | col;
    p[1] = xy(x, y);
    p[2] = (u32)h << 16 | (u32)w;
}

void core_outline(int x, int y, int w, int h, u32 col) {
    core_rect(x, y, w, 1, col);
    core_rect(x, y + h - 1, w, 1, col);
    core_rect(x, y, 1, h, col);
    core_rect(x + w - 1, y, 1, h, col);
}

/* ------------------------------------------------------------ font */

#ifdef PORT_GAME_FONT
/* The game's own small letters: 8x8, 32 of them a row from ASCII 0x20 on at (PORT_FONT_U, PORT_FONT_V) of the page
 * PORT_FONT_TPAGE, the button signs from 0x81 on. It has no arrows: those have a place of their own, PORT_ARROW_X,
 * PORT_ARROW_Y, 20 x 8, and are drawn like its letters: light at the top, dark at the bottom, with their shadow. */
void core_font(void) {
    static const u8 arrow[9][5] = {     /* five columns with bit 0 at the top, by numpad digit */
        {0x3c,0x30,0x28,0x24,0x02}, {0x10,0x20,0x7f,0x20,0x10}, {0x02,0x24,0x28,0x30,0x3c}, {0x08,0x1c,0x2a,0x08,0x08}, {0},
        {0x08,0x08,0x2a,0x1c,0x08}, {0x1e,0x06,0x0a,0x12,0x20}, {0x04,0x02,0x7f,0x02,0x04}, {0x20,0x12,0x0a,0x06,0x1e},
    };
    static const s16 to[4] __attribute__((aligned(4))) = { PORT_ARROW_X, PORT_ARROW_Y, 20, 8 };
    u32 tex[80];
    for (u32 i = 0; i < 80u; i++) {
        u32 digit = i % 10u, y = i / 10u, w = 0;
        for (u32 x = 0; digit && x < 5u; x++) {
            u32 g = arrow[digit - 1u][x], at = x * 4u + 4u;
            if (y && g >> (y - 1u) & 1u) w = (w & ~(15u << (at + 4u))) | (u32)PORT_INK_SHADOW << (at + 4u);
            if (g >> y & 1u) w = (w & ~(15u << at)) | (PORT_INK >> (y * 4u) & 15u) << at;
        }
        for (u32 k = 0; k < 32u; k += 4u) if (!(w >> k & 15u)) w |= PORT_INK_EMPTY << k;
        tex[i] = w;
    }
    port_loadimage(to, tex);
    port_drawsync();
}

#ifndef PORT_IS_ARROW                   /* a game with letters or signs behind the arrows' codes has its own */
#define PORT_IS_ARROW(c) ((c) >= 0x70u)
#endif
#ifndef PORT_OWN_GLYPH                  /* the port has core_glyph */
static inline __attribute__((always_inline)) void glyph(u32 *p, u32 at, u32 c, u32 col) {
    p[0] = 0x75000000u;
    p[1] = at;
    p[2] = (c > 0x60u ? PORT_CLUT_SIGN : col) << 16 | (PORT_FONT_V + (c >> 5) * 8u) << 8 | (PORT_FONT_U + (c & 31u) * 8u);
}

void core_glyph(int x, int y, char ch, u32 col) {
    u32 c = (u32)(u8)ch - 32u, *p;
    if (!c) return;
    if (!PORT_IS_ARROW(c)) { glyph(words(3), xy(x, y), c, col); return; }
    p = words(5);                       /* an arrow: from its own page and back */
    p[0] = 0xE1000400u | PORT_ARROW_TPAGE;
    p[1] = 0x75000000u;
    p[2] = xy(x, y);
    p[3] = col << 16 | (PORT_ARROW_Y & 255u) << 8 | ((PORT_ARROW_X & 63u) * 4u + (c - 0x70u) * 8u);
    p[4] = 0xE1000400u | PORT_FONT_TPAGE;
}
#endif

#else

/* 5x7, ASCII 0x20 to 0x5F, five columns a glyph with bit 0 at the top */
static const u8 s_font[64][5] = {
    ['%' - 32] = {0x23,0x13,0x08,0x64,0x62}, ['+' - 32] = {0x08,0x08,0x3e,0x08,0x08},
    ['-' - 32] = {0x08,0x08,0x08,0x08,0x08}, ['/' - 32] = {0x20,0x10,0x08,0x04,0x02},
    [':' - 32] = {0x00,0x36,0x36,0x00,0x00}, ['>' - 32] = {0x7f,0x3e,0x1c,0x08,0x00},
    ['.' - 32] = {0x00,0x60,0x60,0x00,0x00}, ['\'' - 32] = {0x00,0x00,0x07,0x00,0x00},
    ['[' - 32] = {0x00,0x7f,0x41,0x41,0x00}, [']' - 32] = {0x00,0x41,0x41,0x7f,0x00},
    /* Button signs and arrows: core_arrow gives the cell of a numpad digit */
    [',' - 32] = {0x22,0x14,0x08,0x14,0x22}, [';' - 32] = {0x1c,0x22,0x22,0x22,0x1c},
    ['<' - 32] = {0x3e,0x22,0x22,0x22,0x3e}, ['=' - 32] = {0x30,0x2c,0x22,0x2c,0x30},
    ['!' - 32] = {0x3c,0x30,0x28,0x24,0x02}, ['"' - 32] = {0x10,0x20,0x7f,0x20,0x10},
    ['#' - 32] = {0x02,0x24,0x28,0x30,0x3c}, ['$' - 32] = {0x08,0x1c,0x2a,0x08,0x08},
    ['&' - 32] = {0x08,0x08,0x2a,0x1c,0x08}, ['(' - 32] = {0x1e,0x06,0x0a,0x12,0x20},
    [')' - 32] = {0x04,0x02,0x7f,0x02,0x04}, ['*' - 32] = {0x20,0x12,0x0a,0x06,0x1e},
    ['0' - 32] = {0x3e,0x51,0x49,0x45,0x3e}, {0x00,0x42,0x7f,0x40,0x00}, {0x62,0x51,0x49,0x49,0x46},
    {0x22,0x41,0x49,0x49,0x36}, {0x18,0x14,0x12,0x7f,0x10}, {0x27,0x45,0x45,0x45,0x39},
    {0x3e,0x49,0x49,0x49,0x30}, {0x01,0x71,0x09,0x05,0x03}, {0x36,0x49,0x49,0x49,0x36},
    {0x06,0x49,0x49,0x49,0x3e},
    ['A' - 32] = {0x7e,0x09,0x09,0x09,0x7e}, {0x7f,0x49,0x49,0x49,0x36}, {0x3e,0x41,0x41,0x41,0x22},
    {0x7f,0x41,0x41,0x22,0x1c}, {0x7f,0x49,0x49,0x49,0x41}, {0x7f,0x09,0x09,0x09,0x01},
    {0x3e,0x41,0x49,0x49,0x7a}, {0x7f,0x08,0x08,0x08,0x7f}, {0x00,0x41,0x7f,0x41,0x00},
    {0x20,0x40,0x41,0x3f,0x01}, {0x7f,0x08,0x14,0x22,0x41}, {0x7f,0x40,0x40,0x40,0x40},
    {0x7f,0x02,0x0c,0x02,0x7f}, {0x7f,0x04,0x08,0x10,0x7f}, {0x3e,0x41,0x41,0x41,0x3e},
    {0x7f,0x09,0x09,0x09,0x06}, {0x3e,0x41,0x51,0x21,0x5e}, {0x7f,0x09,0x19,0x29,0x46},
    {0x46,0x49,0x49,0x49,0x31}, {0x01,0x01,0x7f,0x01,0x01}, {0x3f,0x40,0x40,0x40,0x3f},
    {0x1f,0x20,0x40,0x20,0x1f}, {0x3f,0x40,0x38,0x40,0x3f}, {0x63,0x14,0x08,0x14,0x63},
    {0x07,0x08,0x70,0x08,0x07}, {0x61,0x51,0x49,0x45,0x43},
};

#ifdef PORT_FONT_DOTS
/* No room for a font in VRAM: the strokes of a letter are small rectangles */
void core_font(void) { }
void core_glyph(int x, int y, char ch, u32 col) {
    const u8 *g = s_font[((u32)(u8)ch - 32u) & 63u];
    u32 full = (col >> 7 & 0x010101u) * 255u;       /* twice as bright, as a texel is, and no brighter than white */
    col = (col & 0x7F7F7Fu) << 1 | full;
    for (int c = 0; c < 5; c++)
        for (int r = 0, n; r < 7; r += n + 1) {
            for (n = 0; g[c] >> (r + n) & 1; n++) ;
            if (n) core_rect(x + c, y + r, 1, n, col);
        }
}

#else

/* Rows of PORT_FONT_COLS cells of 8x8 texels at 4 bits, the palette at (PORT_CLUT_X, PORT_CLUT_Y).
 * One row of cells at a time goes through the buffer. */
#ifndef PORT_FONT_COLS
#define PORT_FONT_COLS 32u
#define PORT_CLUT_X (PORT_FONT_X + 64)
#define PORT_CLUT_Y PORT_FONT_Y
#endif

void core_font(void) {
    static const u16 clut[16] __attribute__((aligned(4))) = { 0, 0x7FFF, 0x8000 };
    static const s16 at[4] __attribute__((aligned(4))) = { PORT_CLUT_X, PORT_CLUT_Y, 16, 1 };
    s16 to[4] __attribute__((aligned(4))) = { PORT_FONT_X, PORT_FONT_Y, PORT_FONT_COLS * 2, 8 };
#ifdef PORT_PIO
    u32 tex[PORT_FONT_COLS * 8u];
#else
    u32 *tex = port_font_buffer();
    s_v.dirty = 3;
#endif
    port_drawsync();
    port_loadimage(at, clut);
    for (u32 c = 0; c < 64u; c += PORT_FONT_COLS) {
        for (u32 i = 0; i < PORT_FONT_COLS * 8u; i++) {
            const u8 *g = s_font[c + i % PORT_FONT_COLS];
            u32 y = i / PORT_FONT_COLS, w = 0;
            for (u32 x = 0; x < 5u; x++) {      /* the letter, and its shadow down and right of it */
                if (y && g[x] >> (y - 1u) & 1u) w = (w & ~(15u << (x * 4u + 4u))) | 2u << (x * 4u + 4u);
                if (g[x] >> y & 1u) w = (w & ~(15u << (x * 4u))) | 1u << (x * 4u);
            }
            tex[i] = w;
        }
        port_loadimage(to, tex);
        port_drawsync();
        to[1] += 8;
    }
}

static inline __attribute__((always_inline)) void glyph(u32 *p, u32 at, u32 c, u32 col) {
    p[0] = 0x74000000u | col;
    p[1] = at;
    p[2] = (PORT_CLUT_Y << 6 | PORT_CLUT_X >> 4) << 16
         | ((PORT_FONT_Y & 255u) + c / PORT_FONT_COLS * 8u) << 8
         | (((PORT_FONT_X & 63u) * 4u + c % PORT_FONT_COLS * 8u) & 255u);
}

void core_glyph(int x, int y, char ch, u32 col) {
    u32 c = (u32)(u8)ch - 32u, *p;
    if (!c || !(p = words(3))) return;
    glyph(p, xy(x, y), c, col);
}

#endif
#endif

void core_text(int x, int y, const char *s, u32 col) {
#ifdef PORT_LIST_WORDS                  /* the same without a call for each letter: this runs in every frame */
    u32 at = xy(x, y), c, n = s_dl.n, *pk = s_dl.pk;
    for (; (c = (u8)*s); s++, at += CH_W) {
        if (!(c -= 32u)) continue;
#ifdef PORT_GAME_FONT
        if (PORT_IS_ARROW(c)) {
            s_dl.n = n;
            s_dl.pk = pk;
            core_glyph((int)(at & 0xFFFFu) - PORT_DX, y, *s, col);
            n = s_dl.n;
            pk = s_dl.pk;
            continue;
        }
#endif
        if (n > 12u) {
            s_dl.n = n;
            s_dl.pk = pk;
            packet();
            n = s_dl.n;
            pk = s_dl.pk;
        }
        glyph(pk, at, c, col);
        pk += 3;
        n += 3;
    }
    s_dl.n = n;
    s_dl.pk = pk;
#else
    for (; *s; s++, x += CH_W) core_glyph(x, y, *s, col);
#endif
}

const char *core_nth(const char *s, u32 i) {
    while (i--) { while (*s) s++; s++; }
    return s;
}

/* Panel of the list and of the training menu */
#ifdef PORT_GAME_FONT                   /* as the game's own pages: the picture, darker. The title comes last, port_title */
void core_panel(const char *title) {
    (void)title;
    core_rect(0, -PORT_DY, PANEL_X * 2 + PANEL_W, 240, 0x02000000u);
}
#else
void core_panel(const char *title) {
    u32 *p = words(8);
    if (!p) return;
    p[0] = 0x38401810u; p[1] = xy(PANEL_X, PANEL_Y);
    p[2] = 0x00401810u; p[3] = xy(PANEL_X + PANEL_W, PANEL_Y);
    p[4] = 0x00180804u; p[5] = xy(PANEL_X, PANEL_Y + PANEL_H);
    p[6] = 0x00180804u; p[7] = xy(PANEL_X + PANEL_W, PANEL_Y + PANEL_H);
    core_outline(PANEL_X, PANEL_Y, PANEL_W, PANEL_H, 0x40A0C0u);
    core_rect(PANEL_X + 8, PANEL_Y + 16, PANEL_W - 16, 1, 0x40A0C0u);
    core_text(PANEL_X + 8, PANEL_Y + 6, title, GOLD);
}
#endif

/* ------------------------------------------------------------ command list */

#ifdef PORT_GAME_FONT
const char core_arrow[] = "\x91\x92\x93\x94\x95\x96\x97\x98\x99";
#else
const char core_arrow[] = "!\"#$ &()*";
#endif

/* The pad button a side has on one of the game's buttons, as a sign. Returns the width.
 * Without x it only measures. A button for just this one goes before one for several (all punches). */
int core_button(int x, int y, int side, u32 bit) {
#ifndef PORT_GAME_FONT
    static const u32 colour[4] = { 0x60A040u, 0x4040B8u, 0xB06040u, 0xA058B0u };
#endif
    u32 i = 0;
#ifdef PORT_LIST_WORDS
    u8 *sign = &s_sign[bit % 11u];      /* a training fight asks for one side only */
    if (*sign) i = *sign - 1u;
    else
#endif
    {
        while (i < 8u && (port_mapped(side, 1u << i) & G_BTN) != bit) i++;
        if (i > 7u) for (i = 0; i < 8u && !(port_mapped(side, 1u << i) & bit); i++) ;
    }
#ifdef PORT_LIST_WORDS
    *sign = (u8)(i + 1u);
#endif
    if (i >= 4u && i < 8u) {            /* triangle, circle, cross, square */
#ifdef PORT_GAME_FONT
        if (x) core_glyph(x, y, (SIGN_TRI SIGN_CIR SIGN_X SIGN_SQ)[i - 4u], WHITE);
#else
        if (x) core_glyph(x, y, "=;,<"[i - 4u], colour[i - 4u]);
#endif
        return CH_W;
    }
    if (x) {                            /* L2, R2, L1, R1; a button nobody has: its own name */
        char a = i & 1u ? 'R' : 'L', b = i & 2u ? '1' : '2';
        if (i > 7u) { a = bit & (G_LP | G_LK) ? 'L' : bit & (G_MP | G_MK) ? 'M' : 'H'; b = bit & G_P ? 'P' : 'K'; }
        core_glyph(x, y, a, WHITE);
        core_glyph(x + CH_W - 1, y, b, WHITE);
    }
    return 2 * CH_W;
}

#ifdef PORT_GAME_FONT
#define PUNCH GOLD
#define KICK  GOLD
#else
#define PUNCH 0x3090D0u
#define KICK  0xC07850u
#endif
/* The game's command file: digits are directions, p and k any punch or kick, a to f the buttons */
static int command_text(int x, int y, const char *s) {
    int from = x;
    char c, last = 0;
    for (; (c = *s); last = c, s++) {
        if (c >= 'a' && last && last < 'a' && last != '+' && last != '/' && last != ' ') x += 3;
        if (c >= 'a' && c <= 'f') {
            x += core_button(y ? x : 0, y, core_trn ? 0 : port_view_side(s_v.view), (c < 'd' ? 0x10u : 0x100u) << ((c - 'a') % 3));
            continue;
        }
        if (y) {
            if (c >= '1' && c <= '9') core_glyph(x, y, core_arrow[c - '1'], WHITE);
            else if (c >= 'a') core_glyph(x, y, c == 'p' ? 'P' : 'K', c == 'p' ? PUNCH : KICK);
            else core_glyph(x, y, c, CYAN);
        }
        x += CH_W;
    }
    return x - from;
}

/* A string of the packed list in plain text: codes from 0x80 on stand for two others.
 * There is one buffer: draw the text before unpacking the next. */
static char s_text[52];
static char *expand(char *to, u32 c) {
    if (c < 0x80u) { *to = (char)c; return to + 1; }
    const u8 *pair = trn_pairs[c - 0x80u];
    return expand(expand(to, pair[0]), pair[1]);
}
static const char *plain(const char *s) {
    char *to = s_text;
    while (*s) to = expand(to, (u8)*s++);
    *to = 0;
    return s_text;
}

/* The next fighter of the fight. A training fight can have fewer than the game's other modes. */
#ifndef PORT_TRN_VIEWS
#define PORT_TRN_VIEWS PORT_VIEWS
#endif
#ifndef port_view_empty
#define port_view_empty(v) 0
#endif
static int view_next(int v, int way) {
    int n = core_trn ? PORT_TRN_VIEWS : PORT_VIEWS;
    do v = (v + way + n) % n; while (port_view_empty(v));
    return v;
}

static const char *fighter_list(void) {
    u32 id = port_view_fighter(s_v.view);
    return port_commands(id < N_FIGHTERS ? id : 0);
}

const char *core_move(int fighter, u32 i) { return plain(core_nth(port_commands(fighter), 1u + 2u * i)); }

/* Row i, or an empty string: the fighter's own rows, then the shared ones */
static const char *row(u32 i) {
    const char *p = core_nth(fighter_list(), 1);
    for (; i && *p; i--) p = core_nth(p, 2);
    if (*p) return p;
    for (p = port_common_commands(); *p; p = core_nth(p, 2)) {
        if (!port_common_row(s_v.view, p)) continue;
        if (!i--) break;
    }
    return p;
}

static void draw_list(void) {
    const char *s;
    if (!core_begin()) return;
    core_panel(plain(fighter_list()));
    s = port_view_label(s_v.view);
    u32 n = 0;
    while (s[n]) n++;
    core_text(PANEL_X + PANEL_W - MARGIN - (int)n * CH_W, PANEL_Y + 6, s, CYAN);
    for (u32 r = 0; r < LIST_ROWS && *(s = row(s_v.top + r)); r++) {
        int y = ROWS_Y + (int)r * ROW_H;
        const char *cmd = core_nth(s, 1);
        /* '+' needs a level of the gauge, '>' follows another move */
        u32 super = *s == '+';
        core_text(PANEL_X + MARGIN, y, plain(s) + super, super ? GOLD : WHITE);
        cmd = plain(cmd);
        command_text(PANEL_X + PANEL_W - MARGIN - command_text(0, 0, cmd), y, cmd);
    }
    /* Which buttons P and K are, by the side's key configuration */
    int x = PANEL_X + MARGIN, y = PANEL_Y + PANEL_H - 24;
#ifdef PORT_GAME_FONT
    x += command_text(x, y, "p a b c") + 16;
    x += command_text(x, y, "k d e f") + 16;
    core_text(x, y, "[ ] HOLD", WHITE);
    core_text(PANEL_X + PANEL_W - MARGIN - 12 * CH_W, y, "GOLD 1 LEVEL", GOLD);
    y += 12;
    core_text(PANEL_X + MARGIN, y, ARROW_L ARROW_R " FIGHTER", WHITE);
    if (*row(LIST_ROWS)) core_text(PANEL_X + MARGIN + 12 * CH_W, y, ARROW_U ARROW_D " SCROLL", WHITE);
    core_text(PANEL_X + MARGIN + 23 * CH_W, y, SIGN_TRI " BACK", WHITE);
    if (!core_trn) core_text(PANEL_X + PANEL_W - MARGIN - 10 * CH_W, y, "START PLAY", WHITE);
    core_end();
    port_title(plain(fighter_list()));
#else
    x += command_text(x, y, "p:a b c") + 12;
    x += command_text(x, y, "k:d e f") + 12;
    core_text(x, y, "GOLD", GOLD);
    core_text(x + 24, y, ":1 LEVEL  [ ]:HOLD", GRAY);
    y += 10;
    core_text(PANEL_X + 8, y, "$&:FIGHTER", GRAY);
    if (*row(LIST_ROWS)) core_text(PANEL_X + 80, y, ")\":SCROLL", GRAY);
    core_text(PANEL_X + 146, y, "= SELECT:BACK", GRAY);
    core_text(PANEL_X + 236, y, core_trn ? "" : "START:PLAY", GRAY);
    core_end();
#endif
}

void core_list_open(int view) {
    core_list_on = 1;
    s_v.top = 0;
    s_v.view = (u8)view;
    core_font();
    port_sfx(SFX_CONFIRM);
}

/* Held directions repeat after 16 frames, then every 5 */
u16 core_repeat(u16 now, u16 edge) {
    u16 d = now & P_DIR;
    if (!d || (edge & d)) { s_v.rep = 0; return edge; }
    if (++s_v.rep < 16u) return edge;
    s_v.rep = 11;
    return edge | d;
}

int core_list_step(u16 now, u16 edge) {
    u16 act = core_repeat(now, edge);
    u8 top = s_v.top, view = s_v.view;
    if (act & P_UP) { if (top) top--; }
    else if ((act & P_DOWN) && *row(top + LIST_ROWS)) top++;
    if (edge & (P_LEFT | P_RIGHT)) { view = (u8)view_next(view, edge & P_LEFT ? -1 : 1); top = 0; }
    if (edge & (P_TRI | P_SELECT)) { core_list_on = 0; port_sfx(SFX_MOVE); return 1; }
    if (top != s_v.top || view != s_v.view) port_sfx(SFX_MOVE);
    s_v.top = top;
    s_v.view = view;
    draw_list();
    return 0;
}
