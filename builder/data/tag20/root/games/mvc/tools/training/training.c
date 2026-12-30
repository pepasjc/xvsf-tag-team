/* Marvel vs. Capcom: fighters, hooks and rows of the shared training mode. pause.c reads the module to
 * memory that a training fight has free, as the dummy has no second fighter. build.py links it once
 * for each place and says where the recordings go (trn_rec). */
#define TRN_MODULE
#include "core.c"
#include "trn_moves.h"
#include "flush.h"
static int port_guard_tail(int s);
#define PORT_GUARD_TAIL port_guard_tail
#include "../../../../common/training/trn_main.c"

u32 trn_flip;

#define fn_blocked     ((int (*)(u32, u32))0x80038874u)
#define fn_no_attack   ((int (*)(u32))0x800340D4u)      /* 0 = the other side has an attack out */
#define fn_flip        ((void (*)(void))0x80022A0Cu)    /* wait for the GPU, show the picture */
#define fn_quit        ((void (*)(void))0x8005B884u)
#define LIFE_FULL      144

#define HUMAN(o)    B((o) + 0x03u)
#define STATE(o)    H((o) + 0x06u)          /* 0 normal, 4 throwing, 8 thrown, 0xC hit */
#define STOP(o)     B((o) + 0x9Du)          /* frames of hit stop */
#define ACTION(o)   B((o) + 0xC8u)
#define POSTURE(o)  B((o) + 0xCCu)          /* 0 stand, 2 crouch, 4 air, 6 down */
#define PAD(o)      H((o) + 0xE6u)
#define GUARD_T(o)  B((o) + 0x119u)
#define COMBO(o)    H((o) + 0x138u)
#define ROLL(o)     B((o) + 0x160u)         /* hit: frames left for the command, 0xFF = entered */
#define HP(o)       SH((o) + 0x294u)
#define POWER(o)    H((o) + 0x296u)
#define LEVEL(o)    B((o) + 0x298u)
#define REST(o)     SH((o) + 0x29Eu)        /* life that comes back while the fighter rests */
#define LEVEL_MAX(o) (B((o) + 0x2DDu) == 2u ? 2u : 3u)
#define FLASH       B(0x8007B834u)

enum { A_CROUCH_IN = 0x0A, A_DASH = 0x14, A_BACK_DASH = 0x16, A_FALL = 0x1E, A_RISE = 0x22, A_GUARD = 0x24, A_AIR_GUARD = 0x26,
       A_ATTACK = 0x28, A_SPECIAL = 0x2A, A_DOWN = 0x2E, A_THROW = 0x32 };

/* ------------------------------------------------------------ fighters */

static int  port_live(void) { return PHASE == 8u; }
static int  port_paused(void) { return PAUSED; }
static int  port_flash(void) { return FLASH; }
#define PAD_IN(s) H(0x80085040u + SEAT(s) * 2u)         /* what the fighters read */
static void port_logic(void) {
    if (port_live()) for (int s = 0; s < 2; s++) PAD_IN(s) = s_pad[s];
    ((void (*)(void))0x8004E868u)();
    ((void (*)(void))0x80048754u)();
    ((void (*)(void))0x8004AED8u)();
}
static void lone_dummy(void);
static void port_dead_round(void) { lone_dummy(); }
static void port_round_start(void) { core_font(); }
static int port_in_guard(int s) {
    u32 o = OBJ(s);
    u8 a = ACTION(o);
    return STATE(o) == 0 && (a == A_GUARD || a == A_AIR_GUARD) && (GUARD_T(o) || STOP(o));
}
/* A few more frames after a strong attack, in which he cannot act yet */
static int port_guard_tail(int s) { u32 o = OBJ(s); return STATE(o) == 0 && (ACTION(o) == A_GUARD || ACTION(o) == A_AIR_GUARD); }
static int port_in_hit(int s) { u16 m = STATE(OBJ(s)); return m == 8u || m == 0xCu; }
static int port_is_thrown(int s) { return STATE(OBJ(s)) == 8u; }
static int port_lies(int s) { u32 o = OBJ(s); return POSTURE(o) == 6u || ACTION(o) == A_DOWN || ACTION(o) == A_RISE; }
static int port_is_down(int s, int was_stunned) {
    /* A_FALL: hit in the air, it lands on its feet */
    return !port_in_hit(s) && (port_lies(s) || (s && ACTION(OBJ(s)) == A_FALL && was_stunned));
}
static int port_falls(int s) { return ACTION(OBJ(s)) == A_FALL; }
static int port_touches_floor(int s) { return POS_Y(s) >= SH(OBJ(s) + 0x2E8u); }
static int port_in_air(int s) { return POSTURE(OBJ(s)) == 4u; }
static int port_neutral(int s) {
    u32 o = OBJ(s);
    return STATE(o) == 0 && POSTURE(o) < 4u && ACTION(o) < 0x18u;
}
static int port_attacking(int s) {
    u32 o = OBJ(s);
    u8 a = ACTION(o);
    return STATE(o) == 4u || (STATE(o) == 0 && (a == A_ATTACK || a == A_SPECIAL || a == A_THROW));
}
/* The attacking objects of a side: fighters, assists and projectiles */
static u32 shots(int s, const u32 **l) {
    u32 n = H(0x8007CF0Cu + SEAT(s) * 2u);
    *l = (const u32 *)W(0x8007CFE4u + SEAT(s) * 4u);
    return n > 32u ? 0 : n;
}
static int port_hot(void) {
    const u32 *l;
    if (W(OBJ(0) + 0x88u)) return 1;
    for (u32 n = shots(0, &l); n--; l++) if (*l != OBJ(0) && W(*l + 0x88u)) return 1;
    return 0;
}
static int port_threat(void) { return !fn_no_attack(OBJ(1)); }
static u32 port_combo(int s) { return COMBO(OBJ(s)); }

/* A command counts as entered when its slot holds the last step and a frame count; the game
 * then waits for the buttons */
static void command(int s, u32 slot, u8 step) { H(OBJ(s) + slot) = (u16)(0x0E00u | step); }
static void port_command(int s, u32 slot, u8 step) { command(s, 0x1A8u + slot * 4u, step); }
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
/* 1P's resting partner has a row of its own */
static void port_vitals(int s, int busy, int quiet) {
    (void)quiet;
    if (!s && (CFG(C_HP_MODE) == 1 || (!CFG(C_HP_MODE) && !busy))) set_life(MATE(OBJ(0)), CFG(C_MATE));
}
static void port_timer_hold(void) { }                   /* trn_timer */
/* The game asks for the dummy's player once a frame (trn_control) */
static void port_dummy_control(int cpu) { (void)cpu; }

/* The dummy's slot for a second fighter stays without life: he cannot be called, tagged or used in a
 * team attack. The counter tag does not ask for life, so its command never completes. */
static void lone_dummy(void) {
    u32 o = OBJ(1), m = MATE(o);
    HP(m) = REST(m) = 0;
    H(o + 0x208u) = H(o + 0x210u) = H(o + 0x228u) = H(o + 0x238u) = 0;
}

enum { G_THROW, G_ASSIST, G_BACKDASH, G_JUMPS, N_GENERIC };
static u32 port_generics(void) { return N_GENERIC; }
static const char *port_generic_name(u32 i) { return core_nth("THROW\0SPECIAL PARTNER\0BACK DASH\0JUMP", i); }
static int port_generic_move(u32 i, u8 when, u16 *p) {
    (void)when;
    u16 on = t.rev_flip ? 0xFFFFu : 0;
    switch (i) {
    case G_THROW: *p = (u16)((back(1) ^ (G_L | G_R)) | (G_HP & on)); break;
    case G_ASSIST: *p = (G_MP | G_MK) & on; break;
    case G_BACKDASH: *p = back(1) & on; break;
    default: *p = G_U;
    }
    return 1;
}

/* ------------------------------------------------------------ hooks */

static u8 s_act;                        /* what the menu asked for, for the next logic frame */

static u16 port_pad_filter(int s, u16 p) { (void)s; return p; }
static int port_shortcut(u16 nw) { (void)nw; return 0; }

/* In place of the game's training counters, where a hit or a guarded hit takes life. The game keeps one
 * point, so nobody is knocked out. */
static void trn_damage(u32 att, int d) { trn_dmg[B(att + 2u) ^ 1u ^ trn_flip] += (u32)d; }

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

/* In place of the game's CPU ACTION and GUARD, for the side without a player */
static const u8 s_level[8] = { 0, 5, 10, 15, 19, 23, 27, 31 };          /* its own table */
static void trn_control(u32 o) {
    u8 cpu = !human_dummy();
    HUMAN(o) = !cpu;
    if (cpu) B(0x8007BE81u) = s_level[(CFG(C_LEVEL) + 3u) & 7u];
}

/* The game's clock and its picture look at the mode: they stand still in TRAINING. With TIMER ON both run
 * as in VERSUS, whatever the time limit in the options. */
#define TIME      B(0x8007B832u)
#define TIME_SEEN B(0x8007B437u)            /* the number on the screen */
#define HURRY     B(0x800887C4u)            /* set: the last ten seconds do not change the music */
#define NO_LIMIT  B(0x8007B71Du)
static void as_versus(void (*fn)(void)) {
    u8 mode = B(0x8007B740u), limit = NO_LIMIT;
    B(0x8007B740u) = 1;
    NO_LIMIT = 0;
    fn();
    B(0x8007B740u) = mode;
    NO_LIMIT = limit;
}
/* A training fight has no end of a round: at 0 the clock starts again and the fighters go back */
static void trn_timer(void) {
    if (!CFG(C_TIMER)) return;
    HURRY = 0xFF;
    as_versus((void (*)(void))0x8004D058u);
    if (TIME) return;
    TIME = B(0x8007B833u) = 99;
    reset_pos(0);
    say("TIME OVER");
}
static void trn_clock(void) {
    static u8 shown;
    if (CFG(C_TIMER) != shown) {
        shown = CFG(C_TIMER);
        TIME_SEEN = 0xFF;
        TIME = 99;
        H(0x8007B830u) = 1;
        ((void (*)(int, int))0x800423A4u)(2, 0);        /* the endless sign has one part, the number two */
    }
    if (shown) as_versus((void (*)(void))0x80043BACu); else ((void (*)(void))0x80043BACu)();
}

static void trn_world(void) {
    B(0x8007B6FCu) = CFG(C_COCKPIT);
    if (port_live()) lone_dummy();
    trn_step();
}

/* Before the main loop shows the picture */
static void trn_present(void) {
    u8 *st = (u8 *)GAME;
    if (port_live() || PAUSED) port_drawsync();
    trn_draw();
    if (PAUSED && st[2] == 1 && st[3] == 1 && !s_act) trn_pause((s16 *)st, 0);
    fn_flip();
}

static void trn_leave(void) {
    trn_fini();
    fn_quit();
}

/* Where the game had its training menu, in the logic: what the menu asked for */
static void trn_menu(u8 *st) {
    if (!s_act) return;
    s_act = 0;
    trn_fini();
    ((void (*)(void))0x800231D0u)();
    st[0] = st[1] = st[2] = st[3] = 0;
    ((void (*)(u8 *))0x80029A64u)(st);
    B(0x8007B744u) = 0;
    ((void (*)(u32, u32))0x800170C8u)(0x8007CF68u, 0x78u);
    H(0x8007BDCCu) = 4;
    B(0x8007BDEBu) = 0xC0;
}

const patch_t port_patches[] = {
    PATCH_JAL(0x80046214u, trn_world), PATCH_WORD(0x80046204u, 0), PATCH_WORD(0x8004620Cu, 0),
    PATCH_WORD(0x8004614Cu, 0), PATCH_WORD(0x80046158u, 0),     /* its refill */
    PATCH_WORD(0x8004B514u, 0x10000004u),                       /* it opened its menu when the fight began */
    PATCH_JAL(0x800230ACu, trn_present),
    PATCH_JAL(0x8002A54Cu, trn_menu),
    PATCH_JAL(0x8002A2D0u, trn_leave),                          /* QUIT, confirmed */
    PATCH_JAL(0x80029970u, trn_leave),                          /* SELECT + START held */
    PATCH_JAL(0x8004B63Cu, trn_timer), PATCH_JAL(0x80044878u, trn_clock),
    PATCH_JAL(0x8004FA70u, trn_control),
    PATCH_JAL(0x80036950u, trn_blocked),
    PATCH_JAL(0x80038168u, trn_damage), PATCH_JAL(0x80038E54u, trn_damage),
    PATCH_WORD(0x80050474u, 0), PATCH_WORD(0x8005047Cu, 0),     /* its displays */
};
const u32 port_n_patches = sizeof port_patches / sizeof *port_patches;

_Static_assert(N_CFG <= SAVED, "no room for the settings");
static u8 *port_saved(int write) { (void)write; return trn_saved; }
static void port_init(void) {
    trn_flip = PLAYERS == 2u;
    B(0x8007B6FAu) = 0;                 /* the game's GUARD, DAMAGE DISP. and INPUT DISP.: off */
    B(0x8007B6FBu) = B(0x8007B6FDu) = 1;
    B(OBJ(1) + 0x37Eu) = 0;
}
static void port_fini(void) { B(0x8007B6FCu) = 0; }

/* ------------------------------------------------------------ drawing */

static void port_draw_stats(int y) { (void)y; }
static void port_draw_extra(void) { }

/* Box numbers index the object's table of centre and half size. The second attack box is a
 * throw's when it is negative. */
#define SCREEN_X 64
#define SCREEN_Y 8
static void draw_box(u32 o, u32 field, u32 col) {
    u16 id = H(o + field) & 0x1FFFu;
    if (!id) return;
    const s16 *b = (const s16 *)(W(o + 0x84u) + id * 8u);
    int w = b[1] * 2, h = b[3] * 2;
    int x = SH(o + 0x0Cu) + (B(o + 0x47u) & 1u ? -b[0] : b[0]) - b[1] - CAM_X - SCREEN_X;
    int y = SH(o + 0x10u) + (B(o + 0x47u) & 2u ? -b[2] : b[2]) - b[3] - CAM_Y - SCREEN_Y;
    if (B(0x800929CDu) == 1u) {         /* CAMERA ZOOM: scaled as the figures are (0x8008d848) */
        int z = (int)W(0x800929BCu), cx = SH(0x80092AECu), cy = SH(0x80092AEEu);
        x = cx + ((x - cx) * z >> 6); y = cy + ((y - cy) * z >> 6);
        w = w * z >> 6; h = h * z >> 6;
    }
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
    { "1P PARTNER HEALTH", C_MATE,     5, HPV },
    ROW_HP2, ROW_POW1, ROW_POW2, ROW_TIMER, ROW_STANCE,
    { "CPU LEVEL",         C_LEVEL,    8, "4\0" "5\0" "6\0" "7\0" "8\0" "1\0" "2\0" "3" },
    ROW_GUARD, ROW_ESCAPE,
    { "RECOVERY ROLL",     C_RISE,     2, "OFF\0ON" },
    ROW_REV, ROW_REVMOVE, ROW_REVSTR,
    ROW_SLOT, ROW_PLAY, ROW_PLAYGUARD, ROW_INPUTS, ROW_DAMAGE, ROW_FRAMES, ROW_BOXES,
    { "COCKPIT",           C_COCKPIT,  2, "ON\0OFF" },
    ROW_RESET, ROW_CLEAR,
    { "PLAYER CHANGE",     A_CHANGE, 0, 0 },
    { "KEY CONFIG",        A_KEYS,   0, 0 },
    { "QUIT",              A_QUIT,   0, 0 },
};
const u32 trn_n_items = sizeof trn_items / sizeof *trn_items;

static const char *port_row_help(u32 cfg) { (void)cfg; return 0; }
static void port_menu_opened(void) { }
static void port_resume(s16 *g) {
    u8 *st = (u8 *)g;
    for (u32 i = 0; i < 4u; i++) B(W(0x8007B8C8u + i * 4u) + 0x171u) = 4;       /* as the game's CONTINUE */
    st[2] = 2;
    st[3] = 0;
}
static int  port_menu_action(u32 action) {
    u8 *st = (u8 *)GAME;
    st[2] = 1;                              /* the pause goes on */
    if (action == A_CHANGE) { st[3] = 1; s_act = 1; }
    else if (action == A_KEYS) { st[0xA0] = st[0xA1] = 0; st[3] = 3; }
    else { st[3] = 2; st[0x10] = 2; }       /* the game's question, with the cursor on NO */
    return 1;
}
static u32  port_dyn_count(u32 cfg) { (void)cfg; return 1; }
static const char *port_dyn_value(u32 cfg) { (void)cfg; return ""; }
static void port_quit(s16 *st) { (void)st; }

/* load.c calls it when the game has set up its own training mode, before the fight */
void trn_init(void) { trn_begin(); }
