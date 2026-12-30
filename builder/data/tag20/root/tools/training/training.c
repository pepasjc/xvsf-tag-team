/* X-Men vs. Street Fighter: fighters, hooks and rows of the shared training mode. The image is linked
 * for the address the battle loader reads it to, once for each stage (build.py, load.c). */
#define TRN_MODULE
#include "core.c"
#include "trn_moves.h"
#include "flush.h"
#include "../../common/training/trn_main.c"

u32 trn_flip;

#define fn_scene_tasks ((void (*)(void))0x8002E684u)
#define fn_step_begin  ((void (*)(void))0x8008C670u)
#define fn_join        ((void (*)(void))0x800839D8u)      /* the second player's PRESS START */
#define fn_blocked     ((int (*)(u32, u32))0x80073208u)
#define fn_red_life    ((void (*)(u32, int))0x80075340u)
#define fn_no_attack   ((int (*)(u32))0x8006F6CCu)      /* 0 = the other side has an attack out */
#define fn_drop_tasks  ((void (*)(void))0x8002D2B8u)
#define fn_black       ((void (*)(void))0x8002A908u)

#define IDLE_CALL     0x80028BFCu
#define SCENE         SH(0x80042774u)
#define TIMER         B(0x80042350u)
#define STUN_MAX(f)   B(0x80093AB4u + (f))
#define LIFE_FULL     144

#define HUMAN(o)    B((o) + 0x03u)
#define STATE(o)    H((o) + 0x06u)          /* 0 normal, 4 throwing, 8 thrown, 0xC hit */
#define STOP(o)     B((o) + 0x9Du)          /* frames of hit stop */
#define ACTION(o)   B((o) + 0xADu)
#define POSTURE(o)  B((o) + 0xB1u)          /* 0 stand, 2 crouch, 4 air, 6 down */
#define STUN(o)     B((o) + 0xC9u)          /* 0 = dizzy */
#define PAD(o)      H((o) + 0xCCu)
#define GUARD_T(o)  B((o) + 0xFDu)
#define COMBO(o)    B((o) + 0x115u)
#define ROLL(o)     B((o) + 0x138u)         /* hit: frames left for the command, 0xFF = entered */
#define FLASH(o)    B((o) + 0x141u)
#define HP(o)       SH((o) + 0x224u)
#define POWER(o)    H((o) + 0x226u)
#define LEVEL(o)    B((o) + 0x228u)
#define REST(o)      SH((o) + 0x22Cu)        /* life that comes back while the fighter rests */
#define LEVEL_MAX(o) B(0x80093296u + (B((o) + 0x21Du) != 0))

enum { A_CROUCH_IN = 0x0A, A_DASH = 0x14, A_BACK_DASH = 0x16, A_FALL = 0x1E, A_RISE = 0x22, A_GUARD = 0x24, A_AIR_GUARD = 0x26,
       A_ATTACK = 0x28, A_SPECIAL = 0x2A, A_DOWN = 0x2E, A_THROW = 0x32 };

/* ------------------------------------------------------------ fighters */

static int  port_live(void) { return PHASE == 8u; }
static int  port_paused(void) { return PAUSED; }
static int  port_flash(void) { return FLASH(OBJ(0)) | FLASH(OBJ(1)); }
/* The game's CPU plays an object that no pad has. The step below would offer such a side to a second
 * player (PRESS START, CONTINUE and a count), so the dummy has a pad during it. */
static u8 s_cpu;
static void port_logic(void) {
    u32 o = OBJ(1);
    HUMAN(o) = 1;
    fn_join();
    HUMAN(o) = !s_cpu;
    ((void (**)(void))0x8009487Cu)[SCENE / 4]();
}
static void port_dead_round(void) { }
static void port_round_start(void) { core_font(); }
static int port_in_guard(int s) {
    u32 o = OBJ(s);
    u8 a = ACTION(o);
    return STATE(o) == 0 && (a == A_GUARD || a == A_AIR_GUARD) && (GUARD_T(o) || STOP(o));
}
static int port_in_hit(int s) { u16 m = STATE(OBJ(s)); return m == 8u || m == 0xCu; }
static int port_is_thrown(int s) { return STATE(OBJ(s)) == 8u; }
static int port_lies(int s) { u32 o = OBJ(s); return POSTURE(o) == 6u || ACTION(o) == A_DOWN || ACTION(o) == A_RISE; }
static int port_is_down(int s, int was_stunned) {
    /* A_FALL: hit in the air, it lands on its feet */
    return !port_in_hit(s) && (port_lies(s) || (s && ACTION(OBJ(s)) == A_FALL && was_stunned));
}
static int port_falls(int s) { return ACTION(OBJ(s)) == A_FALL; }
static int port_touches_floor(int s) { return POS_Y(s) >= SH(OBJ(s) + 0x25Cu); }
static int port_in_air(int s) { return POSTURE(OBJ(s)) == 4u; }
static int port_neutral(int s) {
    u32 o = OBJ(s);
    return STATE(o) == 0 && POSTURE(o) < 4u && (ACTION(o) < 0x18u || (ACTION(o) == A_GUARD && !GUARD_T(o) && !STOP(o)));
}
static int port_attacking(int s) {
    u32 o = OBJ(s);
    u8 a = ACTION(o);
    return STATE(o) == 4u || (STATE(o) == 0 && (a == A_ATTACK || a == A_SPECIAL || a == A_THROW));
}
/* The attacking objects of a side, fighters and projectiles */
static u32 shots(int s, const u32 **l) {
    u32 n = H(0x80043834u + SEAT(s) * 2u);
    *l = (const u32 *)W(0x8004396Cu + SEAT(s) * 4u);
    return n > 24u ? 0 : n;
}
/* The second attack box is the reach of a throw when it is negative: it is there in most poses. */
static int hot(u32 o) { return H(o + 0x88u) || SH(o + 0x8Au) > 0; }
static int port_hot(void) {
    const u32 *l;
    if (hot(OBJ(0))) return 1;
    for (u32 n = shots(0, &l); n--; l++) if (*l != OBJ(0) && hot(*l)) return 1;
    return 0;
}
static int port_threat(void) { return !fn_no_attack(OBJ(1)); }
static u32 port_combo(int s) { return COMBO(OBJ(s)); }

/* A command counts as entered when its slot holds the last step and a frame count; the game
 * then waits for the buttons */
static void command(int s, u32 slot, u8 step) { H(OBJ(s) + slot) = (u16)(0x0E00u | step); }
static void port_command(int s, u32 slot, u8 step) { command(s, 0x178u + slot * 4u, step); }
static void port_quick_rise(void) { if ((s8)ROLL(OBJ(1)) > 0) ROLL(OBJ(1)) = 0xFF; }
static u16 port_super_jump(void) { return !port_neutral(1) ? 0 : ACTION(OBJ(1)) >= A_CROUCH_IN && ACTION(OBJ(1)) < 0x10u ? G_U : G_D; }

static const u8 s_hp[5] = { LIFE_FULL, 108, 72, 36, 14 };
static void set_life(u32 o, u32 pct) { if (HP(o) > 0) HP(o) = REST(o) = s_hp[pct]; }
static void port_set_hp(int s, u32 pct) { set_life(OBJ(s), pct); }
static void port_set_power(int s, u32 mode) {
    u32 o = OBJ(s), max = LEVEL_MAX(o), lv = mode == 1 ? max : mode == 2 ? 0 : mode - 2u;
    if (lv > max) lv = max;
    LEVEL(o) = LEVEL(MATE(o)) = (u8)lv;
    POWER(o) = POWER(MATE(o)) = 0;
}
/* 1P's resting partner has a row of its own. */
/* The game's clock stands still in its training mode and in SURVIVAL, by the number of the mode. With TIMER ON it
 * runs like in ARCADE; there is no round to end, so at 0 both go back to the start with their life. */
#define fn_clock      ((void (*)(void))0x80083728u)
#define fn_hud_clock  ((void (*)(void))0x8007F498u)
#define fn_hud_quad   ((void (*)(int, int, int, int, int, int, int, int, int, int))0x8007EEE8u)
#define HUD_CLOCK     SH(0x80097D56u)       /* the number on the screen */
static void as_arcade(void (*f)(void)) {
    u8 m = MODE;
    MODE = 1;
    f();
    MODE = m;
}
static void clock_step(void) {
    if (!CFG(C_TIMER) || port_flash()) return;
    as_arcade(fn_clock);
    if (H(0x80042350u)) return;
    TIMER = 99;
    for (int s = 0; s < 2; s++) port_set_hp(s, CFG(C_HP1 + s));
    set_life(MATE(OBJ(0)), CFG(C_MATE));
    reset_pos(G_D);
}
static void trn_hud_clock(void) {
    static u8 s_digits;
    if (CFG(C_TIMER) != s_digits) {
        s_digits = CFG(C_TIMER);
        HUD_CLOCK = -1;
        fn_hud_quad(0x14, 0, -200, 0x10, 0x10, 0, 3, 0, 0, 0);      /* the second digit is not part of the sign */
    }
    if (s_digits) as_arcade(fn_hud_clock);
    else fn_hud_clock();
}

static void port_vitals(int s, int busy, int quiet) {
    (void)quiet;
    if (s) clock_step();
    if (!s && (CFG(C_HP_MODE) == 1 || (!CFG(C_HP_MODE) && !busy))) set_life(MATE(OBJ(0)), CFG(C_MATE));
    if (CFG(C_STUN)) STUN(OBJ(s)) = STUN_MAX(FIGHTER(s));
}
static void port_timer_hold(void) { TIMER = 99; }
static void port_dummy_control(int cpu) {
    s_cpu = (u8)cpu;
    PAD(OBJ(1)) = 0;
}

/* No counter, team hyper or tag: the dummy is alone */
enum { G_THROW, G_BACKDASH, G_JUMPS, N_GENERIC };
static u32 port_generics(void) { return N_GENERIC; }
static const char *port_generic_name(u32 i) {
    return core_nth("THROW\0BACK DASH\0JUMP", i);
}
static int port_generic_move(u32 i, u8 when, u16 *p) {
    (void)when;
    u16 on = t.rev_flip ? 0xFFFFu : 0;
    switch (i) {
    case G_THROW: *p = (u16)((back(1) ^ (G_L | G_R)) | (G_HP & on)); break;
    case G_BACKDASH: *p = back(1) & on; break;
    default: *p = G_U;
    }
    return 1;
}

/* ------------------------------------------------------------ hooks */

static u8 s_act;                        /* action for the next logic frame */

static u16 port_pad_filter(int s, u16 p) { (void)s; return p; }
static int port_shortcut(u16 nw) { (void)nw; return 0; }

/* The two places that take life call this first. It keeps one point, so nobody is knocked out,
 * and counts the damage. */
static void trn_damage(u32 o, int d) {
    fn_red_life(o, d);
    trn_dmg[o == OBJ(1)] += (u32)d;
    if (HP(o) <= d) HP(o) = (s16)(d + 1);
}

/* The game compares the pad with the height of the hit. While the dummy guards it blocks high
 * and low alike: change the pad for that one question. */
static int trn_blocked(u32 def, u32 att) {
    if (def != OBJ(1) || !guards_all()) return fn_blocked(def, att);
    u16 pad = PAD(def);
    u8 height = B(W(def + 0xA4u) + 4u) & 15u;
    if (height == 2u) PAD(def) = pad & (u16)~G_D;       /* overhead */
    if (height == 4u) PAD(def) = pad | G_D;             /* low */
    int r = fn_blocked(def, att);
    PAD(def) = pad;
    return r;
}

/* The game's step of a fight (0x80075A48), with trn_step around the fighters' logic. A partner without
 * life cannot come in, help or join a team hyper: the dummy's never has any. */
static void trn_world(void) {
    HP(MATE(OBJ(1))) = REST(MATE(OBJ(1))) = 0;
    fn_scene_tasks();
    s16 keep = SH(0x8004212Au);
    fn_step_begin();
    int twice = SB(0x80042780u) == -1;
    if (twice) {
        keep = SH(0x8004212Au);
        SH(0x8004212Au) = -1;
        B(0x8004316Eu) = 1;
    } else {
        SH(0x8004212Au) = keep;
        B(0x8004316Eu) = 0;
    }
    trn_step();
    if (twice) {
        fn_scene_tasks();
        fn_step_begin();
        SH(0x8004212Au) = keep;
        B(0x8004316Eu) = 0;
        trn_step();
    }
    B(0x8004218Du) = (u8)(PLAYERS - 1u);
}

/* After the game's own menus were drawn on the finished picture */
static void trn_present(void) {
    u8 *st = (u8 *)GAME;
    trn_draw();
    if (PAUSED && st[2] == 1 && st[3] == 1 && !s_act) trn_pause((s16 *)st, 0);
}

/* The achievements look at the fight from here. They count nothing for a side mask above 3. */
static void trn_idle(int a) {
    u32 i = 0;
    while ((port_patches[i].va & ~3u) != IDLE_CALL) i++;
    PLAYERS |= 0x80u;
    ((void (*)(int))(0x80000000u | (s_stock[i] & 0x03FFFFFFu) << 2))(a);
    PLAYERS &= 0x7Fu;
}

/* The three ways out of a training fight clear the task list first */
static void trn_leave(void) {
    trn_fini();
    fn_drop_tasks();
}

/* Where the game had its training menu, in the logic: what the menu asked for */
enum { ACT_CHANGE = 1 };
static void trn_menu(u8 *st) {
    if (s_act != ACT_CHANGE) return;
    s_act = 0;
    trn_leave();
    fn_black();
    st[0] = st[1] = st[2] = st[3] = 0;
}

const patch_t port_patches[] = {
    PATCH_JAL(0x800290E4u, trn_world),
    PATCH_JAL(0x80028BF4u, trn_present),
    PATCH_JAL(IDLE_CALL, trn_idle),
    PATCH_JAL(0x80081BB0u, trn_hud_clock),
    PATCH_JAL(0x80029B4Cu, trn_menu),
    PATCH_JAL(0x8002998Cu, trn_leave),      /* QUIT, confirmed */
    PATCH_JAL(0x800287C0u, trn_leave),      /* SELECT + START held */
    PATCH_JAL(0x8007198Cu, trn_blocked),
    PATCH_JAL(0x80072BC8u, trn_damage), PATCH_JAL(0x80073758u, trn_damage),
    PATCH_WORD(0x80090EB8u, 0), PATCH_WORD(0x80090EBCu, 0),     /* where the fighters read their pads: port_init */
};
const u32 port_n_patches = sizeof port_patches / sizeof *port_patches;

#define SAVED 24u                           /* load.c: it stays in RAM until the console is reset */
extern u8 trn_saved[SAVED];
_Static_assert(N_CFG <= SAVED, "no room for the settings");
static u8 *port_saved(int write) { (void)write; return trn_saved; }
static void port_init(void) { trn_flip = PLAYERS == 2u; }
static void port_fini(void) {
    for (u32 i = 0; i < REC_MAX * N_SLOTS; i++) H(PORT_REC_AT + i * 2u) = 0;
}

/* ------------------------------------------------------------ drawing */

static void port_draw_stats(int y) {
    if (CFG(C_GAUGES)) return;
    int max = STUN_MAX(FIGHTER(1)), v = STUN(OBJ(1));
    int w = v >= max ? 0 : (max - v) * 64 / max;
    core_text(STATS_X, y, "STUN", GOLD);
    core_rect(STATS_X + 4 * CH_W + 4, y + 1, 66, 6, 0x202020u);
    if (w) core_rect(STATS_X + 4 * CH_W + 5, y + 2, w, 4, v ? 0x20C0F0u : 0x2020F8u);
}
static void port_draw_extra(void) { }

/* Box numbers index the object's table of centre and half size. A throw's reach shows during attacks only. */
#define SCREEN_X 64
#define SCREEN_Y 8
static void draw_box(u32 o, u32 field, u32 col) {
    u16 id = H(o + field) & 0x1FFFu;
    if (!id) return;
    const s16 *b = (const s16 *)(W(o + 0x84u) + id * 8u);
    int w = b[1] * 2, h = b[3] * 2;
    int x = SH(o + 0x0Cu) + (B(o + 0x51u) & 1u ? -b[0] : b[0]) - b[1] - CAM_X - SCREEN_X;
    int y = SH(o + 0x10u) + (B(o + 0x51u) & 2u ? -b[2] : b[2]) - b[3] - CAM_Y - SCREEN_Y;
    if (w > 0 && h > 0 && w < 512 && h < 512) core_outline(x, y, w, h, col);
}
static void port_draw_boxes(void) {
    for (int s = 0; s < 2; s++) {
        const u32 *l;
        u32 o = OBJ(s), n = shots(s, &l);
        for (u32 f = 0x8Cu; f < 0x94u; f += 2u) draw_box(o, f, 0x40E040u);
        draw_box(o, 0x94u, 0xC0C040u);
        if (port_attacking(s)) {
            draw_box(o, 0x88u, 0x2020F8u);
            draw_box(o, 0x8Au, SH(o + 0x8Au) < 0 ? 0xF020F0u : 0x2020F8u);
        }
        for (; n--; l++) if (*l != o) { draw_box(*l, 0x88u, 0x2020F8u); draw_box(*l, 0x8Au, 0x2020F8u); }
    }
}

/* ------------------------------------------------------------ rows */

enum { A_CHANGE = 0xE0, A_KEYS, A_QUIT };
const item_t trn_items[] = {
    ROW_LIST, ROW_HP_MODE, ROW_HP1,
    { "1P PARTNER HEALTH", C_MATE,   5, HPV },
    ROW_HP2, ROW_POW1, ROW_POW2, ROW_TIMER, ROW_STANCE, ROW_GUARD, ROW_ESCAPE,
    { "RECOVERY ROLL",     C_RISE,   2, "OFF\0ON" },
    ROW_STUN, ROW_REV, ROW_REVMOVE, ROW_REVSTR,
    ROW_SLOT, ROW_PLAY, ROW_PLAYGUARD, ROW_INPUTS, ROW_DAMAGE, ROW_FRAMES, ROW_GAUGES, ROW_BOXES,
    ROW_RESET, ROW_CLEAR,
    { "PLAYER CHANGE",     A_CHANGE, 0, 0 },
    { "KEY CONFIG",        A_KEYS,   0, 0 },
    { "QUIT",              A_QUIT,   0, 0 },
};
const u32 trn_n_items = sizeof trn_items / sizeof *trn_items;

static const char *port_row_help(u32 cfg) { return cfg == C_MATE && TAG_OFF ? "TAG IS OFF: ASSIST ONLY" : 0; }
static void port_menu_opened(void) { }
static void port_resume(s16 *g) { u8 *st = (u8 *)g; st[2] = 2; st[3] = 0; }
static int  port_menu_action(u32 action) {
    u8 *st = (u8 *)GAME;
    st[2] = 1;                              /* the pause goes on */
    PAD_LAST(0) = PAD_WORD(0);              /* and does not see this press as a new one */
    if (action == A_CHANGE) { st[3] = 1; s_act = ACT_CHANGE; }
    else if (action == A_KEYS) st[3] = 3;
    else { st[3] = 2; st[0x16] = 2; }       /* the game's question, with the cursor on NO */
    return 1;
}
static u32  port_dyn_count(u32 cfg) { (void)cfg; return 1; }
static const char *port_dyn_value(u32 cfg) { (void)cfg; return ""; }
static void port_quit(s16 *st) { (void)st; }

/* First word of the image; load.c calls it at the end of the battle's load */
void trn_init(void) {
    trn_begin();
    W(0x80090EB8u) = (u32)&s_pad[SEAT(0)];
    W(0x80090EBCu) = (u32)&s_pad[SEAT(1)];
}
