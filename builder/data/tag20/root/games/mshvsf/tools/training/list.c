/* Marvel Super Heroes vs. Street Fighter: the page of the command list, for the pause (pause.c) and the training menu
 * (training.c). It is made like the game's KEY CONFIG screen in the pause: the fighter's name in the menu's letters and
 * the side below it, both in the middle, and the rest in the small letters over the darkened fight. */
#define SIDE_Y     31
#define PAGE_Y     45
#define PAGE_ROW   11
#define PAGE_ROWS  14u
#define PAGE_X     (PANEL_X + MARGIN)
#define PAGE_X2    (PANEL_X + PANEL_W - MARGIN)
#define HELP_Y     (PANEL_H - 12)

/* The button that leaves the game's own menus. (The training menu has the same buttons on every disc.) */
#ifndef PAD_BACK
#define PAD_BACK   0x10u
#endif
#define BACK       (core_trn ? P_TRI : PAD_BACK << 8)

static void draw_page(void) {
    const char *s = port_view_label(s_v.view);
    int x = 192 + 8, y = PAGE_Y;
    core_begin();
    core_panel("");
    for (const char *p = s; *p; p++) x -= CH_W / 2;
    core_text(x - 24, SIDE_Y, ARROW_L, WHITE);
    core_text(x - 8, SIDE_Y, s, WHITE);
    core_text(384 - x + 16, SIDE_Y, ARROW_R, WHITE);
    for (u32 r = 0; r < PAGE_ROWS && *(s = row(s_v.top + r)); r++, y += PAGE_ROW) {
        const char *cmd = core_nth(s, 1);
        u32 super = *s == '+';                  /* needs a level of the gauge; '>' follows another move */
        core_text(PAGE_X, y, plain(s) + super, super ? GOLD : WHITE);
        cmd = plain(cmd);
        command_text(PAGE_X2 - command_text(0, 0, cmd), y, cmd);
    }
    /* Which buttons P and K are, by the side's key configuration */
    y = HELP_Y - 12;
    x = PAGE_X + command_text(PAGE_X, y, "p abc") + 16;
    command_text(x, y, "k def");
    core_text(PAGE_X + 140, y, "[ ] HOLD", WHITE);
    core_text(PAGE_X2 - 12 * CH_W, y, "GOLD 1 LEVEL", GOLD);
    core_text(PAGE_X, HELP_Y, ARROW_L ARROW_R " FIGHTER", WHITE);
    if (*row(PAGE_ROWS)) core_text(PAGE_X + 92, HELP_Y, ARROW_U ARROW_D " SCROLL", WHITE);
    core_text(PAGE_X + 176, HELP_Y, BACK == P_TRI ? SIGN_TRI : SIGN_X, WHITE);
    core_text(PAGE_X + 192, HELP_Y, "BACK", WHITE);
    if (!core_trn) core_text(PAGE_X2 - 10 * CH_W, HELP_Y, "START PLAY", WHITE);
    core_end();
    port_title(plain(fighter_list()));
}

void core_list_open(int view) {
    core_list_on = 1;
    s_v.top = 0;
    s_v.view = (u8)view;
    core_font();
    if (core_trn) port_sfx(SFX_CONFIRM);        /* the pause menu had it before the disc was read */
}

/* Every frame of the open list. 1 = closed. */
int core_list_step(u16 now, u16 edge) {
    u16 act = core_repeat(now, edge);
    u8 top = s_v.top, view = s_v.view;
    if (act & P_UP) { if (top) top--; }
    else if ((act & P_DOWN) && *row(top + PAGE_ROWS)) top++;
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
