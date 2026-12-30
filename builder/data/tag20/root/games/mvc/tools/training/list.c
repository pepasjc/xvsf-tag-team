/* Marvel vs. Capcom: letters, signs and the page of the command list, for the pause (pause.c) and for TRAINING (training.c).
 * The pages look like the game's KEY CONFIG in the pause: the title in the letters of its menus, the rest in the small
 * ones, over the darkened fight. Letters, button signs and the arrows of the list are the game's own. They lie in VRAM
 * during every fight: page 14 has both fonts, page 15 the signs of the displays. */
#define PAGE_SIGNS 0x0Fu
#define CLUT_MENU  0x7901u                      /* gold with a dark edge, as the row under the cursor */
#define CLUT_PALE  0x79C1u                      /* the other rows of the menu */
#define CLUT_TEXT  0x7881u                      /* the small letters in grey: the packet's colour tints them */
#define CLUT_SIGNS 0x7A01u                      /* the button signs in the colours of the pad */
#define TX_PUNCH   0x50D8FFu
#define TX_KICK    0xFFB070u

#define PG_LEFT  16
#define PG_RIGHT 368
#define PG_TITLE 14
#define PG_TOP   35
#define PG_ROW   12
#define PG_ROWS  14u
#define PG_KEYS  207
#define PG_HELP  219
#define PG_ARROW 13

/* The button that leaves the game's own menus. (The training menu has the same buttons on every disc.) */
#ifdef JAPANESE_DISC
#define BACK (core_trn ? P_TRI : P_CROSS)
#define BACK_SIGN (core_trn ? SIGN_TRI : SIGN_X)
#else
#define BACK P_TRI
#define BACK_SIGN SIGN_TRI
#endif

static void sprite(u32 code, int x, int y, u32 uv, u32 clut, u32 col) {
    u32 *p = words(3);
    p[0] = code << 24 | col;
    p[1] = xy(x, y);
    p[2] = clut << 16 | uv;
}
static void page(u32 n) { words(1)[0] = 0xE1000400u | n; }

/* A small letter, a button sign (0x81 to 0x84) or a small arrow (0x91 to 0x99: core_font() draws them, in TRAINING only) */
void core_glyph(int x, int y, char ch, u32 col) {
    static const u8 sign[4][2] = { { 232, 152 }, { 232, 144 }, { 224, 152 }, { 224, 144 } };
    u32 c = (u32)(u8)ch - 32u;
    if (!c) return;
    if (c < 0x60u) { sprite(0x74u, x, y, (64u + (c >> 5) * 8u) << 8 | (c & 31u) * 8u, CLUT_TEXT, col); return; }
    if (c < 0x70u) {
        const u8 *at = sign[c - 0x61u];
        page(PAGE_SIGNS);
        sprite(0x74u, x, y, (u32)at[1] << 8 | at[0], CLUT_SIGNS, 0x808080u);
    } else {
        page(PORT_ARROW_TPAGE);
        sprite(0x74u, x, y, (PORT_ARROW_Y & 255u) << 8 | (c - 0x70u) * 8u, CLUT_TEXT, col);
    }
    page(PORT_FONT_TPAGE);
}

static void title(int x, const char *s) {
    for (; *s; s++, x += 16) {
        u32 c = (u32)(u8)*s - 32u;
        if (c) sprite(0x7Cu, x, PG_TITLE, (c >> 4) << 12 | (c & 15u) << 4, CLUT_MENU, 0x808080u);
    }
}

static int length(const char *s) { int n = 0; while (s[n]) n++; return n; }

/* Title of the training menu */
void port_title(const char *s) {
    core_begin();
    title(192 - length(s) * 8, s);
    core_end();
}

/* A direction as on the numeric keypad, in the arrows of the game's own displays: 12 x 12 for a row of 8 */
static int arrow(int x, int y, u32 key) {
    static const u8 at[9] = { 208, 192, 176, 224, 0, 160, 240, 128, 144 };
    if (y) {
        page(PAGE_SIGNS);
        sprite(0x7Cu, x - 1, y - 4, 176u << 8 | at[key - 1u], CLUT_PALE, 0x808080u);
        page(PORT_FONT_TPAGE);
    }
    return x + PG_ARROW;
}

/* A command of trn_commands.h. Without y it only measures. */
static int row_command(int x, int y, const char *s) {
    char c, last = 0;
    for (; (c = *s); last = c, s++) {
        if (c >= 'a' && last >= '1' && last <= '9') x += 2;
        if (c >= 'a' && c <= 'f') x += core_button(y ? x : 0, y, core_trn ? 0 : port_view_side(s_v.view), (c < 'd' ? 0x10u : 0x100u) << ((c - 'a') % 3));
        else if (c >= '1' && c <= '9') x = arrow(x, y, (u32)c - '0');
        else {
            if (y) core_glyph(x, y, c == 'p' || c == 'k' ? (char)(c - 32) : c, c == 'p' ? TX_PUNCH : c == 'k' ? TX_KICK : GREEN);
            x += CH_W;
        }
    }
    return x;
}

static void draw_page(void) {
    const char *s, *label = port_view_label(s_v.view);
    core_begin();
    core_panel(0);
    /* The name in the middle, or left of the label if there is no room for both */
    int x = PG_RIGHT - length(label) * CH_W, y = PG_TOP;
    core_text(x, PG_TITLE + 5, label, GREEN);
    s = plain(fighter_list());
    int n = length(s) * 8;
    x -= 8 + n * 2;
    title(x < 192 - n ? x : 192 - n, s);
    for (u32 r = 0; r < PG_ROWS && *(s = row(s_v.top + r)); r++, y += PG_ROW) {
        const char *cmd = core_nth(s, 1);
        u32 super = *s == '+';                  /* needs a level of the gauge; '>' follows another move */
        core_text(PG_LEFT, y, plain(s) + super, super ? GOLD : WHITE);
        cmd = plain(cmd);
        row_command(PG_RIGHT - row_command(0, 0, cmd), y, cmd);
    }
    /* Which buttons P and K are, by the side's key configuration */
    x = row_command(PG_LEFT, PG_KEYS, "p abc") + 12;
    x = row_command(x, PG_KEYS, "k def") + 12;
    core_text(x, PG_KEYS, "[ ] HOLD", WHITE);
    core_text(PG_RIGHT - 12 * CH_W, PG_KEYS, "GOLD 1 LEVEL", GOLD);
    arrow(arrow(PG_LEFT, PG_HELP, 4), PG_HELP, 6);
    core_text(PG_LEFT + 30, PG_HELP, "FIGHTER", WHITE);
    if (*row(PG_ROWS)) {
        arrow(arrow(PG_LEFT + 104, PG_HELP, 8), PG_HELP, 2);
        core_text(PG_LEFT + 134, PG_HELP, "SCROLL", WHITE);
    }
    core_glyph(216, PG_HELP, *BACK_SIGN, 0);
    core_text(228, PG_HELP, "BACK", WHITE);
    if (!core_trn) core_text(PG_RIGHT - 10 * CH_W, PG_HELP, "START PLAY", WHITE);
    core_end();
}

/* Every frame of the open list, in place of the shared one. 1 = closed. */
int core_list_step(u16 now, u16 edge) {
    u16 act = core_repeat(now, edge);
    u8 top = s_v.top, view = s_v.view;
    if (act & P_UP) { if (top) top--; }
    else if ((act & P_DOWN) && *row(top + PG_ROWS)) top++;
    if (edge & (P_LEFT | P_RIGHT)) { view = (u8)view_next(view, edge & P_LEFT ? -1 : 1); top = 0; }
    int close = (edge & (BACK | P_SELECT)) != 0;
    if (close) { core_list_on = 0; port_sfx(SFX_CONFIRM); }
    else if (top != s_v.top || view != s_v.view) port_sfx(SFX_MOVE);
    s_v.top = top;
    s_v.view = view;
    /* The pause: its menu is in the next picture, this one still has the list */
    if (!close || !core_trn) draw_page();
    return close;
}
