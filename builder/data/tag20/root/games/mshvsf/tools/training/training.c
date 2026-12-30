/* Marvel Super Heroes vs. Street Fighter: fighters, hooks and rows of the shared training mode. The code takes
 * the place of the game's own training menu, recorder and their buffers in TRA.ARC, TRA_APOL.ARC and
 * TRA_APOR.ARC (build.py), so it is in RAM exactly while a training fight is loaded. The calls the EXE makes
 * into that code go to the trn_* functions below. */
#define TRN_MODULE
#include "core.c"
#include "trn_moves.h"
#include "flush.h"
#define PORT_GUARD_TAIL port_guard_tail
#define PORT_GUARD_WAIT 1
static int port_guard_tail(int s);
#include "../../../../common/training/trn_main.c"

u32 trn_flip;

#define fn_logic       ((void (*)(void))0x80028DBCu)
#define fn_blocked     ((int (*)(u32, u32))0x80045DC4u)
#define fn_no_attack   ((int (*)(u32))0x8003EB48u)      /* 0 = the other side has an attack out */
#define fn_drop_tasks  ((void (*)(void))0x80020DACu)
#define fn_select      ((void (*)(u32))0x80028F1Cu)
#define fn_bzero       ((void (*)(u32, u32))0x80014498u)
#define fn_palette     ((void (*)(u32, u32, u32))0x8004C45Cu)
#define fn_timer       ((void (*)(void))0x8005798Cu)
#define fn_leader      ((void (*)(void))0x800576E4u)    /* who has more life */
#define NO_HURRY       B(0x8007FBB8u)
#define fn_clock       ((void (*)(void))0x80052E34u)
#define fn_hud_cell    ((void (*)(u32, u32, u32, u32, u32, u32, u32, u32, u32, u32))0x80051DA8u)

#define PLAYER_SIDE   B(0x800250ADu)
#define NO_COCKPIT    B(0x80025056u)
#define TIMER         B(0x80070782u)
#define SUPER_STOP    B(0x80070783u)
#define CPU_LEVEL     B(0x80070B41u)
#define LIFE_FULL     144

#define HUMAN(o)    B((o) + 0x03u)
#define STATE(o)    H((o) + 0x06u)          /* 0 normal, 4 throwing, 8 thrown, 0xC hit */
#define STOP(o)     B((o) + 0x9Du)          /* frames of hit stop */
#define ACTION(o)   B((o) + 0xACu)
#define POSTURE(o)  B((o) + 0xB0u)          /* 0 stand, 2 crouch, 4 air, 6 down */
#define PAD(o)      H((o) + 0xC8u)
#define GUARD_T(o)  B((o) + 0xF9u)
#define COMBO(o)    H((o) + 0x114u)
#define ROLL(o)     B((o) + 0x13Cu)         /* hit: frames left for the command, 0xFF = entered */
#define LOCK(o)     B((o) + 0x14Du)         /* frames without input */
#define HP(o)       SH((o) + 0x254u)
#define POWER(o)    H((o) + 0x256u)
#define LEVEL(o)    B((o) + 0x258u)
#define REST(o)     SH((o) + 0x25Eu)        /* life that comes back while the fighter rests */
#define LEVEL_MAX   3u

enum { A_CROUCH_IN = 0x0A, A_DASH = 0x14, A_BACK_DASH = 0x16, A_JUMP = 0x1C, A_FALL = 0x1E, A_RISE = 0x22, A_GUARD = 0x24, A_AIR_GUARD = 0x26,
       A_ATTACK = 0x28, A_SPECIAL = 0x2A, A_DOWN = 0x2E, A_THROW = 0x32 };

/* ------------------------------------------------------------ fighters */

static int  port_live(void) { return PHASE == 8u && SCENE == 8u; }
static int  port_paused(void) { return PAUSED; }
static int  port_flash(void) { return SUPER_STOP; }
static void port_logic(void) {
    if (!PAUSED) { MAPPED(0) = s_pad[0]; MAPPED(1) = s_pad[1]; }
    fn_logic();
}
static void port_dead_round(void) { HP(MATE(OBJ(1))) = REST(MATE(OBJ(1))) = 0; }
static void port_round_start(void) { core_font(); }
static int port_in_guard(int s) {
    u32 o = OBJ(s);
    u8 a = ACTION(o);
    return STATE(o) == 0 && (a == A_GUARD || a == A_AIR_GUARD) && (GUARD_T(o) || STOP(o));
}
/* The guard is shown a frame longer than it holds: no move of its own yet */
static int port_guard_tail(int s) { u8 a = ACTION(OBJ(s)); return STATE(OBJ(s)) == 0 && (a == A_GUARD || a == A_AIR_GUARD); }
static int port_in_hit(int s) { u16 m = STATE(OBJ(s)); return m == 8u || m == 0xCu; }
static int port_is_thrown(int s) { return STATE(OBJ(s)) == 8u; }
static int port_lies(int s) { u32 o = OBJ(s); return POSTURE(o) == 6u || ACTION(o) == A_DOWN || ACTION(o) == A_RISE; }
static int port_is_down(int s, int was_stunned) {
    /* A_FALL: hit in the air, it lands on its feet; A_JUMP: the same behind some throws (Ken's) */
    return !port_in_hit(s) && (port_lies(s) || (s && was_stunned && (ACTION(OBJ(s)) == A_FALL ||
                                                                    (ACTION(OBJ(s)) == A_JUMP && POSTURE(OBJ(s)) == 4u))));
}
static int port_falls(int s) { return ACTION(OBJ(s)) == A_FALL; }
static int port_touches_floor(int s) { return POS_Y(s) >= SH(OBJ(s) + 0x2A4u); }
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
/* The attacking objects of a side, fighters and projectiles */
static u32 shots(int s, const u32 **l) {
    u32 n = H(0x80071A8Cu + SEAT(s) * 2u);
    *l = (const u32 *)W(0x80071B4Cu + SEAT(s) * 4u);
    return n > 24u ? 0 : n;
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
static void port_command(int s, u32 slot, u8 step) { H(OBJ(s) + 0x178u + slot * 4u) = (u16)(0x0E00u | step); }
static void port_quick_rise(void) { if ((s8)ROLL(OBJ(1)) > 0) ROLL(OBJ(1)) = 0xFF; }
static u16 port_super_jump(void) { return !port_neutral(1) ? 0 : ACTION(OBJ(1)) >= A_CROUCH_IN && ACTION(OBJ(1)) < 0x10u ? G_U : G_D; }

static const u8 s_hp[5] = { LIFE_FULL, 108, 72, 36, 14 };
static void set_life(u32 o, u32 pct) { if (HP(o) > 0) HP(o) = REST(o) = s_hp[pct]; }
static void port_set_hp(int s, u32 pct) { set_life(OBJ(s), pct); }
static void port_set_power(int s, u32 mode) {
    u32 o = OBJ(s), lv = mode == 1 ? LEVEL_MAX : mode == 2 ? 0 : mode - 2u;
    LEVEL(o) = LEVEL(MATE(o)) = (u8)lv;
    POWER(o) = POWER(MATE(o)) = 0;
}
/* 1P's resting partner has a row of its own. The dummy's slot for one stays without life. */
static void port_vitals(int s, int busy, int quiet) {
    (void)quiet;
    if (!s) { if (CFG(C_HP_MODE) == 1 || (!CFG(C_HP_MODE) && !busy)) set_life(MATE(OBJ(0)), CFG(C_MATE)); }
    else { HP(MATE(OBJ(1))) = REST(MATE(OBJ(1))) = 0; NO_COCKPIT = CFG(C_COCKPIT); }
}
static void port_timer_hold(void) { TIMER = 99; }
static void port_dummy_control(int cpu) { (void)cpu; PAD(OBJ(1)) = 0; }     /* trn_dummy does the rest */

/* No counter, team hyper or tag: the dummy is alone */
enum { G_THROW, G_BACKDASH, G_JUMPS, N_GENERIC };
static u32 port_generics(void) { return N_GENERIC - IS_HEAVY(FIGHTER(1)); }
static u32 generic(u32 i) { return i + (i >= G_BACKDASH && IS_HEAVY(FIGHTER(1))); }
static const char *port_generic_name(u32 i) { return core_nth("THROW\0BACK DASH\0JUMP", generic(i)); }
static int port_generic_move(u32 i, u8 when, u16 *p) {
    (void)when;
    u16 on = t.rev_flip ? 0xFFFFu : 0;
    switch (generic(i)) {
    case G_THROW: *p = (u16)((back(1) ^ (G_L | G_R)) | (G_HP & on)); break;
    case G_BACKDASH: *p = back(1) & on; break;
    default: *p = G_U;
    }
    return 1;
}

static u16 port_pad_filter(int s, u16 p) { (void)s; return p; }
static int port_shortcut(u16 nw) { (void)nw; return 0; }

/* ------------------------------------------------------------ calls of the EXE into this code */

static u8 s_act;                        /* action for the next logic frame */

int trn_none(void) { return 1; }

/* The two places that take life call this behind it. The game keeps one point in training. */
void trn_damage(u32 att, int d) { trn_dmg[B(att + 2u) == SEAT(0)] += (u32)d; }

/* Once a frame for the side nobody plays: the dummy reads a pad, or the CPU has it */
void trn_dummy(u32 o) {
    int cpu = CFG(C_STANCE) == S_CPU && !trn_out.rec && !trn_out.play;
    static const u8 level[8] = { 15, 0, 5, 10, 19, 23, 27, 31 };
    HUMAN(o) = !cpu;
    if (cpu) CPU_LEVEL = level[CFG(C_CPU)];
    W(o + 0x210u) = 0xFFFF0000u;        /* the game's own training guard: off */
}

/* In the logic, where the pause runs the game's own choices: what the menu asked for */
enum { ACT_CHANGE = 1, ACT_RESUME };
/* The end of the game's pause (0x80029A44) without its sound: that takes a register only the PAUSE screen sets */
static void resume(u8 *st) {
    ((void (*)(u32, u32))0x8007C380u)(6, 0);    /* the music goes on */
    ((void (*)(void))0x80021FACu)();
    ((void (*)(void))0x80022940u)();
    st[0] = st[1] = 1;
    st[2] = st[3] = st[0x6E] = 0;
    H(0x80078A78u) = 0;
    ((void (*)(void))0x80049014u)();
    ((void (*)(void))0x800514E8u)();
}
void trn_menu(u8 *st) {
    u8 act = s_act;
    s_act = 0;
    if (act == ACT_RESUME) resume(st);
    if (act != ACT_CHANGE) return;
    trn_fini();
    fn_drop_tasks();
    st[0] = st[1] = st[2] = st[3] = 0;
    fn_select((u32)st);
    fn_bzero(0x80071AC8u, 0x84);
    SCENE = 4;
    B(0x80070AB3u) = 0xC0;
}

/* ------------------------------------------------------------ hooks while the fight runs */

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

/* The game has no timer in training: its clock and the clock's picture look at the mode. With TIMER ON both run as in
 * VERSUS, whatever the time limit in OPTION. */
static void as_versus(void (*fn)(void)) {
    u8 mode = MODE, limit = B(0x8002506Du);
    MODE = 1;
    B(0x8002506Du) = 0;
    fn();
    MODE = mode;
    B(0x8002506Du) = limit;
}
/* Once a frame. A training fight has no end of a round: at 0 the clock starts again and the fighters go back. */
static void trn_timer(void) {
    fn_leader();
    if (!CFG(C_TIMER)) return;
    u8 music = NO_HURRY;
    NO_HURRY = 0xFF;                        /* the last ten seconds do not change the music */
    as_versus(fn_timer);
    NO_HURRY = music;
    if (!TIMER) {
        TIMER = 99;
        reset_pos(0);
        say("TIME OVER");
    }
}
static void trn_clock(void) {
    static u8 shown;
    u8 on = CFG(C_TIMER);
    if (on != shown) {
        shown = on;
        if (on && SH(0x80070780u) <= 0) H(0x80070780u) = 1;         /* frames to the next second: nobody set it here */
        if (on) B(0x8007A677u) = 0xFF;                              /* the number on the screen: draw it again */
        else fn_hud_cell(6, 0x10, 0x100, 0x20, 0, 0, 3, 0, 9, 0);   /* the second digit; the first is the sign's place */
    }
    if (on) as_versus(fn_clock); else fn_clock();
}

/* After the game's own menus were drawn on the finished picture */
static void trn_present(void) {
    u8 *st = (u8 *)GAME;
    trn_draw();
    if (SCENE == 8u && PAUSED && st[2] == 1 && st[3] == 1 && !s_act) trn_pause((s16 *)st, 0);
}

/* Every way out but PLAYER CHANGE: QUIT, SELECT + START held */
static void trn_leave(void) {
    trn_fini();
    fn_drop_tasks();
}

const patch_t port_patches[] = {
    PATCH_JAL(0x80020B78u, trn_step),
    PATCH_JAL(0x80020BE8u, trn_present),
    PATCH_JAL(0x80029A00u, trn_menu),
    PATCH_JAL(0x8002B194u, trn_leave),
    PATCH_JAL(0x80044190u, trn_blocked),
    PATCH_JAL(0x80056050u, trn_timer),
    PATCH_JAL(0x80054228u, trn_clock),
};
const u32 port_n_patches = sizeof port_patches / sizeof *port_patches;

#define SAVED 28u                           /* bytes that stay until the console is reset (docs/CODESPACE.md) */
#define SAVED_AT 0x800105D8u
_Static_assert(N_CFG <= SAVED, "no room for the settings");
static u8 *port_saved(int write) { (void)write; return (u8 *)SAVED_AT; }
static void port_init(void) { trn_flip = PLAYER_SIDE != 0; }
static void port_fini(void) {
    NO_COCKPIT = 0;
    for (u32 i = 0; i < REC_MAX * N_SLOTS; i++) H(PORT_REC_AT + i * 2u) = 0;
}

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
    if (w > 0 && h > 0 && w < 512 && h < 512) core_outline(x, y, w, h, col);
}
static void port_draw_boxes(void) {
    for (int s = 0; s < 2; s++) {
        const u32 *l;
        u32 o = OBJ(s), n = shots(s, &l);
        for (u32 f = 0x8Cu; f < 0x92u; f += 2u) draw_box(o, f, 0x40E040u);
        draw_box(o, 0x92u, 0xC0C040u);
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
    ROW_HP2, ROW_POW1, ROW_POW2, ROW_TIMER, ROW_STANCE,
    { "CPU DIFFICULTY",    C_CPU,    8, "4\0" "1\0" "2\0" "3\0" "5\0" "6\0" "7\0" "8" },
    ROW_GUARD, ROW_ESCAPE,
    { "RECOVERY ROLL",     C_RISE,   2, "OFF\0ON" },
    ROW_REV, ROW_REVMOVE, ROW_REVSTR,
    ROW_SLOT, ROW_PLAY, ROW_PLAYGUARD, ROW_INPUTS, ROW_DAMAGE, ROW_FRAMES, ROW_BOXES,
    { "GAUGES AND LIFE",   C_COCKPIT, 2, "ON\0OFF" },
    ROW_RESET, ROW_CLEAR,
    { "PLAYER CHANGE",     A_CHANGE, 0, 0 },
    { "KEY CONFIG",        A_KEYS,   0, 0 },
    { "QUIT",              A_QUIT,   0, 0 },
};
const u32 trn_n_items = sizeof trn_items / sizeof *trn_items;

static const char *port_row_help(u32 cfg) { return cfg == C_MATE && TAG_OFF ? "TAG OFF: THE PARTNER ONLY ASSISTS" : 0; }
static void port_menu_opened(void) { }
static void port_resume(s16 *g) {
    u8 *st = (u8 *)g;
    LOCK(OBJ(0)) = LOCK(OBJ(1)) = 4;        /* the key that closed the menu is no attack */
    st[3] = 1;
    s_act = ACT_RESUME;
}
static int  port_menu_action(u32 action) {
    u8 *st = (u8 *)GAME;
    s_act = 0;                              /* the pause goes on */
    if (action == A_CHANGE) { st[3] = 1; s_act = ACT_CHANGE; }
    else if (action == A_KEYS) { st[0xB2] = st[0xB3] = 0; st[3] = 3; }
    else { st[3] = 2; st[0x10] = 2; }       /* the game's question, with the cursor on NO */
    return 1;
}
static u32  port_dyn_count(u32 cfg) { (void)cfg; return 1; }
static const char *port_dyn_value(u32 cfg) { (void)cfg; return ""; }
static void port_quit(s16 *st) { (void)st; }

/* The backgrounds of some super moves unpack into 0x5800 bytes of the stage's program, by the pointer the stage sets when it is
 * loaded. This module lies there, so they get other room: the first bytes of the fighters' area, which the loader of 2 MB
 * leaves free in training (tagload.c), or the area itself with the fighters above 2 MB. */
#define LOADED_TO W(0x800136D4u)
#define ROOM      W(0x800136D8u)
static void work_area(void) {
    u32 at = ROOM;
    if (LOADED_TO >= 0x80200000u) at = 0x800F0000u;
    else if (at < 0x80094800u || at > 0x800BBFE4u) at = 0x800BBFE4u;
    W(0x80092C18u) = at;
}

/* The battle calls it with everything loaded and the fighters set up */
void trn_init(void) {
    work_area();
    fn_palette(0x8006A96Cu, 0x2B, 3);      /* as the game's own init of a training fight */
    trn_begin();
}
