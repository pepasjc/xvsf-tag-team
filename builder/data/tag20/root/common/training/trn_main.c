/* trn_main.c: dummy, START menu, recordings and displays of the training mode, shared by the
 * games. A game's training file includes trn.h, its port functions and this file:
 *
 *   #include "trn.h"
 *   #include "trn_moves.h"     (tools/training_moves.py of the game)
 *   #include "trn_main.c"
 *   ... port functions declared below, the rows trn_items[] and the entry of the hooks
 *
 * trn_begin() replaces the words of port_patches[] in the game's code, trn_fini() puts them back. */

extern void psx_flush_cache(void);

/* ------------------------------------------------------------ what a port defines */

static int  port_live(void);            /* the round is running */
static int  port_paused(void);
static int  port_flash(void);           /* super flash: the fighters stand still */
static void port_logic(void);           /* the game's logic of a frame */
static void port_dead_round(void);      /* once a frame outside a live round */
static void port_round_start(void);     /* first live frame */
static int  port_in_guard(int s);       /* in block stun */
static int  port_in_hit(int s);         /* in hit stun or thrown */
static int  port_is_thrown(int s);
static int  port_is_down(int s, int was_stunned);
static int  port_falls(int s);          /* hit in the air, it can attack before it lands */
static int  port_touches_floor(int s);
static int  port_lies(int s);
static int  port_neutral(int s);        /* free to act on the ground */
static int  port_attacking(int s);
static int  port_in_air(int s);
static int  port_hot(void);             /* 1P has an attack or throw box out, projectiles included */
static int  port_threat(void);          /* 1P has an attack out that the dummy could guard */
static u32  port_combo(int s);          /* hits of the combo the side is doing */
static void port_command(int s, u32 slot, u8 step);  /* the command counts as entered */
static void port_quick_rise(void);
static void port_vitals(int s, int busy, int quiet);  /* health and gauge are done; the game's other rows */
static void port_set_hp(int s, u32 pct);
static void port_set_power(int s, u32 mode);          /* 1 full, 2 empty, 3.. level 1.. */
static void port_timer_hold(void);
static void port_dummy_control(int cpu);              /* 1: the game's CPU plays the dummy */
static u16  port_pad_filter(int s, u16 p);
#ifdef PORT_SUPER_JUMP
static u16  port_super_jump(void);      /* the dummy's pad for one super jump after the other */
#endif
static int  port_generic_move(u32 i, u8 when, u16 *p);  /* row i behind the dummy's own moves */
static u32  port_generics(void);
static const char *port_generic_name(u32 i);
static int  port_shortcut(u16 nw);      /* SELECT and a button the shared code does not use */
static void port_draw_boxes(void);
static void port_draw_stats(int y);     /* gauges below the frame data */
static void port_draw_extra(void);
static const char *port_row_help(u32 cfg);
static void port_menu_opened(void);
static int  port_menu_action(u32 action);             /* 1 = done; actions of the game's own rows */
static u32  port_dyn_count(u32 cfg);
static const char *port_dyn_value(u32 cfg);
static void port_resume(s16 *st);
static void port_quit(s16 *st);
static void port_init(void);
static void port_fini(void);
static u8  *port_saved(int write);      /* bytes on the card for the settings, or 0; write 1: mark as changed */
extern const item_t trn_items[];
extern const u32 trn_n_items;

/* ------------------------------------------------------------ state */

#define N_SLOTS 5u
#define HIST_N  11u
#ifndef REC_MAX
#define REC_MAX 300u
#endif
#define REC(s)  ((u16 *)PORT_REC_AT + (s) * REC_MAX)

typedef struct { u16 pad, n; } ent_t;

/* Fixed layout: the tests' driver reads it */
typedef struct {
    s16 adv;                    /* +0  frame advantage of 1P after the last exchange */
    u8  adv_valid, adv_guard;   /* +2 */
    u8  startup, hits;          /* +4 */
    u8  max_hits, rec;          /* +6  rec: 0 off, 1 armed, 2 recording */
    u16 last_dmg, combo_dmg;    /* +8 */
    u16 max_dmg;                /* +12 */
    u8  play, menu;             /* +14 menu: 1 settings, 2 command list */
    u16 pad[2];                 /* +16 what the fighters got this frame */
    u8  sel, rev;               /* +20 menu row; reversals started */
    u16 frames;                 /* +22 live frames */
    u8  cfg[N_CFG];             /* +24 */
} out_t;
static out_t trn_out;
#define CFG(i) trn_out.cfg[i]

u32 trn_dmg[2];                 /* damage taken since the last frame, by the port's hooks */

static struct {
    u32 rng;
    const char *msg;
    s16 start_x[2], start_cam;
    u16 raw_prev, rec_i, rec_left, ex_f;
    u8  msg_t, start_ok, play_slot, rec_slot, corner, corner_n;
    u8  guard_hit, idle_n, rand_guard, atk_prev, su_on, su_f;
    u8  stun_prev, ex_on, ex_guard, ex_p1, ex_p2, ex_free;
    u8  rev_on, rev_flip, rev_n, cpu_on, sel_used, sel_prev, sel_pass, opened;
    ent_t hist[2][HIST_N];
    u8  hist_head[2], rec_right[N_SLOTS];
    u16 rec_len[N_SLOTS];
} t;
static u16 s_pad[2];            /* what the game reads instead of its own two words */

static u32 rnd(void) {
    u32 x = t.rng ? t.rng : PORT_SEED ^ 0x2545F491u;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    return t.rng = x;
}

/* ------------------------------------------------------------ patches */

static void trn_step(void);
static void trn_draw(void);
static void trn_pause(s16 *st, u32 p);

extern const patch_t port_patches[];
extern const u32 port_n_patches;
static u32 s_stock[PORT_MAX_PATCHES];
static u8 s_on;

static void save_settings(void) {
    u8 *to = port_saved(0);
    u32 d = 0;
    if (!to) return;
    for (u32 i = 0; i < N_CFG; i++) { d |= to[i] ^ CFG(i); to[i] = CFG(i); }
    if (d) port_saved(1);
}

static void trn_fini(void) {
    if (!s_on) return;
    s_on = 0;
    save_settings();
    if (t.cpu_on) port_dummy_control(0);
    for (u32 i = 0; i < port_n_patches; i++) W(port_patches[i].va & ~3u) = s_stock[i];
    port_fini();
    core_trn = 0;
    psx_flush_cache();
}

static const trn_iface_t s_iface = { trn_pause, trn_fini, &trn_out };

/* The port's entry calls this with the fight about to start */
static void trn_begin(void) {
    u8 *from = port_saved(0);
    if (from)
        for (u32 i = 0; i < trn_n_items; i++) {
            const item_t *it = &trn_items[i];
            if (it->n && from[it->cfg] < it->n) CFG(it->cfg) = from[it->cfg];
        }
    port_init();
    for (u32 i = 0; i < port_n_patches; i++) {
        u32 va = port_patches[i].va, to = (u32)port_patches[i].to, kind = va & 3u;
        s_stock[i] = W(va & ~3u);
        W(va & ~3u) = kind == 1u ? JAL(to) : kind == 2u ? J(to) : to;
    }
    core_font();
    t.raw_prev = 0xFFFF;
    s_on = 1;
    core_trn = &s_iface;
    psx_flush_cache();
}

/* ------------------------------------------------------------ dummy */

static int in_stun(int s) { return port_in_guard(s) || port_in_hit(s) || port_is_down(s, t.stun_prev); }
static void say(const char *m) { t.msg = m; t.msg_t = 90; }
static int human_dummy(void) { return CFG(C_STANCE) != S_CPU; }

static int want_guard(void) {
    u8 m = CFG(C_GUARD);
    if (!m || (m == 2 && !t.guard_hit) || (m == 3 && !t.rand_guard)) return 0;
    return port_threat() || port_in_guard(1);
}
/* The dummy guards this hit whatever its height: for the port's hook on the game's question */
static int guards_all(void) {
    return human_dummy() && !trn_out.rec && want_guard() && (!trn_out.play || CFG(C_PLAYGUARD));
}

static u16 back(int s) { return RIGHT(s) ? G_L : G_R; }

static u16 guard_pad(u16 p) {
    int air = port_in_air(0);
    p = (u16)((p & ~(G_DIR | G_BTN)) | back(1));
    return !air && (CFG(C_STANCE) == S_CROUCH || (s_pad[0] & G_D)) ? (u16)(p | G_D) : p;
}

/* Reversal moves: the dummy fighter's rows of trn_moves, then the shared rows */
static u32 n_own(void) { u32 f = FIGHTER(1); return trn_first[f + 1u] - trn_first[f]; }
static u32 rev_row(void) { return CFG(C_REVMOVE) % (n_own() + port_generics()); }
static const char *rev_name(void) {
    u32 i = rev_row(), n = n_own();
    return i < n ? core_move((int)FIGHTER(1), trn_moves[trn_first[FIGHTER(1)] + i].row) : port_generic_name(i - n);
}
/* 0 a punch, 1 a kick, 2 all punches, 3 all kicks, 4 punch and kick, 5 to 10 the button itself,
 * 11 two punches, 12 two kicks, 13 medium punch and light kick */
static u16 rev_buttons(u32 btn) {
    u32 k = CFG(C_REVSTR);
    switch (btn) {
    case 0: return (u16)(G_LP << k);
    case 1: return (u16)(G_LK << k);
    case 2: return G_P;
    case 3: return G_K;
    case 4: return (u16)((G_LP | G_LK) << k);
    case 11: return G_LP | G_MP;
    case 12: return G_LK | G_MK;
    case 13: return G_MP | G_LK;
    }
    return (u16)(btn < 8u ? G_LP << (btn - 5u) : G_LK << (btn - 8u));
}

static const u8 s_rev_want[5] = { 0, 1, 2, 4, 7 };

static int reversal(u16 *p) {
    u8 mode = CFG(C_REV), k = port_is_down(1, t.stun_prev) ? 4 : port_in_guard(1) ? 1 : port_in_hit(1) ? 2 : 0;
    if (!mode) { t.rev_on = 0; return 0; }
#ifdef PORT_GUARD_TAIL
    if (!k && t.rev_on == 1 && PORT_GUARD_TAIL(1)) k = 1;
#endif
    if (k) { t.rev_on = k; t.rev_n = 0; }
    if (!t.rev_on) return 0;
    if (!(s_rev_want[mode] & t.rev_on)) { if (!k) t.rev_on = 0; return 0; }
    if (!k && !port_neutral(1)) { t.rev_on = 0; trn_out.rev++; return 0; }
    /* The move did not come out: a throw out of range, for one */
    if (!k && ++t.rev_n > 12) { t.rev_on = 0; return 0; }
    u32 i = rev_row(), n = n_own();
    /* After a hit or a fall the game takes a normal attack a frame before a command: do not
     * press for one */
    int wait = i < n && (k & 6);
#ifdef PORT_GUARD_WAIT
    /* After a guard too for moves with all three buttons. The others are pressed from the last frame of the guard on:
     * more presses would add up to a move for a button hit rapidly */
    if (i < n && k == 1) {
        const move_t *m = &trn_moves[trn_first[FIGHTER(1)] + i];
        wait = !m->slot || m->btn == 2u || m->btn == 3u || port_in_guard(1);
    }
#endif
    t.rev_flip = wait ? 0 : t.rev_flip ^ 1u;
    *p = 0;
    if (i < n) {
        const move_t *m = &trn_moves[trn_first[FIGHTER(1)] + i];
        if (m->slot) port_command(1, m->slot, m->step);
        if (t.rev_flip) *p = rev_buttons(m->btn);
    } else return port_generic_move(i - n, k, p);
    return 1;
}

static void play_start(u8 s) {
    trn_out.play = 1;
    t.play_slot = s;
    t.rec_i = 0;
    t.rec_left = (REC(s)[0] >> 10) + 1u;
}

static u8 random_slot(void) {
    u8 k = (u8)(rnd() % N_SLOTS);
    for (u32 i = 0; i < N_SLOTS && !t.rec_len[k]; i++) k = (u8)((k + 1u) % N_SLOTS);
    return k;
}

/* Recordings keep the ten buttons side by side: directions, punches, kicks */
static u16 pack(u16 p) { return (u16)((p & 0x7Fu) | (p & G_K) >> 1); }
static u16 unpack(u16 r) { return (u16)((r & 0x7Fu) | (r & 0x380u) << 1); }

static u16 playback(void) {
    u8 s = t.play_slot;
    u16 p = 0;
    if (t.rec_i < t.rec_len[s]) {
        p = unpack(REC(s)[t.rec_i]);
        if (RIGHT(1) != t.rec_right[s] && (p & 3u) && (p & 3u) != 3u) p ^= 3u;
        if (!--t.rec_left && ++t.rec_i < t.rec_len[s]) t.rec_left = (REC(s)[t.rec_i] >> 10) + 1u;
    }
    if (t.rec_i >= t.rec_len[s]) {
        if (!CFG(C_PLAY)) trn_out.play = 0;
        else play_start(CFG(C_PLAY) == 2 ? random_slot() : s);
    }
    if (CFG(C_PLAYGUARD) && want_guard()) p = guard_pad(p);
    return p;
}

static u16 dummy_pad(void) {
    u16 p = 0;
    if (port_is_thrown(1) && CFG(C_ESCAPE)) {       /* a direction and a press */
        p = back(1);
        return trn_out.frames & 1u ? p | G_HP : p;
    }
    if (CFG(C_RISE)) port_quick_rise();
    if (reversal(&p)) return p;
    if (CFG(C_STANCE) == S_CROUCH) p = G_D;
    if (CFG(C_STANCE) == S_JUMP) p = G_U;
#ifdef PORT_SUPER_JUMP
    if (CFG(C_STANCE) == S_SUPER_JUMP) p = port_super_jump();
#endif
    if (want_guard()) p = guard_pad(p);
    return p;
}

static void hist_push(int s, u16 p) {
    ent_t *h = &t.hist[s][t.hist_head[s]];
    if (h->n && h->pad == p) { if (h->n < 999) h->n++; return; }
    u8 k = (u8)((t.hist_head[s] + 1u) % HIST_N);
    t.hist_head[s] = k;
    t.hist[s][k].pad = p;
    t.hist[s][k].n = 1;
}

static void rec_push(u16 pad) {
    u16 p = pack(pad);
    if (trn_out.rec == 1) {
        if (!p) return;
        t.rec_slot = CFG(C_SLOT);
        t.rec_len[t.rec_slot] = 0;
        t.rec_right[t.rec_slot] = RIGHT(1);
        trn_out.rec = 2;
    }
    u16 *r = REC(t.rec_slot), n = t.rec_len[t.rec_slot];
    if (n && (r[n - 1u] & 0x3FFu) == p && r[n - 1u] < 0xFC00u) { r[n - 1u] += 0x400u; return; }
    if (n >= REC_MAX) { trn_out.rec = 0; say("RECORDING FULL"); return; }
    r[n] = p;
    t.rec_len[t.rec_slot] = (u16)(n + 1u);
}

/* ------------------------------------------------------------ positions */

#define CORNER_GAP 64

static void reset_pos(u16 dir) {
    s16 a = POS_X(0), b = POS_X(1);
    if (dir & G_U) { POS_X(0) = b; POS_X(1) = a; say("SIDES SWAPPED"); return; }
    t.corner = dir & G_L ? 2 : dir & G_R ? 3 : 1;
    t.corner_n = 6;
    say(dir & G_L ? "LEFT CORNER" : dir & G_R ? "RIGHT CORNER" : "CENTER");
}

/* t.corner: 1 centre, 2 left, 3 right; t.corner_n: frames left. The stage's camera goes
 * straight to the place. In a corner the game's own limit puts the dummy at the wall. */
static void corner_step(void) {
    if (!t.corner_n) return;
    t.corner_n--;
    s16 at = t.corner == 1 ? t.start_cam : t.corner == 2 ? CAM_LEFT : CAM_RIGHT;
    CAM_X = at;
    if (t.corner == 1) {
        for (int s = 0; s < 2; s++) POS_X(s) = t.start_x[s];
        return;
    }
    s16 wall = POS_X(1);
    if (t.corner_n >= 3) {              /* 1P in the middle, out of the dummy's way */
        POS_X(1) = (s16)(t.corner == 2 ? at + 32 : at + 480);
        POS_X(0) = (s16)(at + 256);
    } else POS_X(0) = (s16)(t.corner == 2 ? wall + CORNER_GAP : wall - CORNER_GAP);
}

/* ------------------------------------------------------------ per frame */

static void vitals(void) {
    for (int s = 0; s < 2; s++) {
        int busy = in_stun(s) || port_combo(!s) > 0;
        int quiet = !busy && !port_attacking(s) && !port_flash();
        u8 m = CFG(C_HP_MODE), pw = CFG(C_POW1 + s);
        if (m == 1 || (m == 0 && !busy)) port_set_hp(s, CFG(C_HP1 + s));
        if (s && CFG(C_REV) && *rev_name() == '+') pw = 1;   /* the reversal needs a level */
        if (pw && (quiet || pw == 1)) port_set_power(s, pw);
        port_vitals(s, busy, quiet);
    }
    if (!CFG(C_TIMER)) port_timer_hold();
}

static void cpu_switch(void) {
    u8 on = !human_dummy();
    if (on != t.cpu_on) port_dummy_control(on);
    t.cpu_on = on;
}

static void stats(void) {
    u32 d = trn_dmg[1];
    u8 hits = (u8)port_combo(0);
    trn_dmg[0] = trn_dmg[1] = 0;
    if (d) {
        if (hits <= 1) trn_out.combo_dmg = 0;
        trn_out.last_dmg = (u16)d;
        trn_out.combo_dmg += (u16)d;
        if (trn_out.combo_dmg > trn_out.max_dmg) trn_out.max_dmg = trn_out.combo_dmg;
    }
    if (hits) trn_out.hits = hits;
    if (hits > trn_out.max_hits) trn_out.max_hits = hits;
}

static void frame_data(void) {
    int atk = port_attacking(0);
    if (atk && !t.atk_prev) { t.su_on = 1; t.su_f = 0; t.rand_guard = (u8)(rnd() >> 7 & 1u); }
    t.atk_prev = (u8)atk;
    if (t.su_on) {
        t.su_f++;
        if (port_hot()) { trn_out.startup = t.su_f; t.su_on = 0; }
        else if (!atk || t.su_f > 200) t.su_on = 0;
    }

    /* Advantage: the first frame a press gives the dummy a move, less 1P's. A game can show 1P neutral one
     * frame before a press counts. */
#ifndef PORT_NEUTRAL_LATE
#define PORT_NEUTRAL_LATE 1u
#endif
    int stun = in_stun(1);
    if (stun && !t.stun_prev && !t.ex_on) {
        t.ex_on = 1;
        t.ex_f = 0;
        t.ex_p1 = t.ex_p2 = t.ex_guard = t.ex_free = 0;
    }
    t.stun_prev = (u8)stun;
    if (t.ex_on) {
        u8 f = (u8)(++t.ex_f > 254 ? 254 : t.ex_f);
        if (port_in_guard(1)) t.ex_guard = 1;
        else if (port_in_hit(1)) t.ex_guard = 0;
        /* A press counts on the frame hit stun ends, and one frame later after a guard. A fighter
         * hit into the air can attack as it falls, but not on a frame that touches the floor. */
        int fall = port_falls(1);
        u8 free = port_in_hit(1) || port_in_guard(1) || port_lies(1) ? 0 : fall ? 2 : 1;
        if (free == 2) t.ex_guard |= 2u;
        if (!free) t.ex_p2 = 0;
        else if (!t.ex_p2 && (!t.ex_guard || (fall ? t.ex_free && !port_touches_floor(1) : t.ex_free == 1)))
            t.ex_p2 = f;
        t.ex_free = free;
        /* a normal attack that can be chained does not count as busy for the game */
        if (port_attacking(0) || !port_neutral(0)) t.ex_p1 = 0;
        else if (!t.ex_p1) t.ex_p1 = (u8)(f + PORT_NEUTRAL_LATE);
        if (t.ex_p1 && t.ex_p2) {
            trn_out.adv = (s16)(t.ex_p2 - t.ex_p1);
            trn_out.adv_valid = 1;
            trn_out.adv_guard = t.ex_guard & 1u;
            t.ex_on = 0;
        } else if (t.ex_f >= 600) t.ex_on = 0;
    }
    /* AFTER FIRST HIT: guard until the dummy has been free for 30 frames */
    if (stun) { t.guard_hit = 1; t.idle_n = 0; }
    else if (t.guard_hit && ++t.idle_n >= 30) t.guard_hit = 0;
}

static void shortcuts(u16 nw) {
    u16 dir = (u16)((nw & P_UP ? G_U : 0) | (nw & P_DOWN ? G_D : 0) | (nw & P_LEFT ? G_L : 0) | (nw & P_RIGHT ? G_R : 0));
    if (nw & (P_DIR | P_SQ | P_CROSS)) t.sel_used = 1;
    if (port_shortcut(nw)) { t.sel_used = 1; return; }
    if (dir) reset_pos(dir);
    if (nw & P_SQ) {
        trn_out.play = 0;
        if (trn_out.rec) { trn_out.rec = 0; say("RECORDING STOPPED"); }
        else trn_out.rec = 1;
    }
    if (nw & P_CROSS) {
        trn_out.rec = 0;
        if (trn_out.play) { trn_out.play = 0; say("PLAYBACK STOPPED"); return; }
        u8 s = CFG(C_PLAY) == 2 ? random_slot() : CFG(C_SLOT);
        if (!t.rec_len[s]) say("SLOT IS EMPTY");
        else play_start(s);
    }
}

static void pads(void) {
    u16 raw = RAW_PAD(0), nw = (u16)(raw & ~t.raw_prev), p1 = port_pad(0), d;
    t.raw_prev = raw;
    /* SELECT is the training key while it is held. Let go without another button it does what
     * the game does with it. Pressed with a direction held it is the game's at once. */
    u8 sel = port_select_held();
    if (sel && !t.sel_prev) { t.sel_used = 0; t.sel_pass = (raw & P_DIR) != 0; }
    if (sel && t.sel_pass) t.sel_used = 1;
    else if (sel) {
        shortcuts(nw);
        p1 = 0;
        port_select_hide();
    } else if (t.sel_prev && !t.sel_used) port_select_press();
    t.sel_prev = sel;
    if (trn_out.rec) {
        d = p1;
        rec_push(d);
        p1 = 0;
    } else if (trn_out.play) d = playback();
    else if (CFG(C_STANCE) == S_PAD) d = port_pad(1);
    else if (!human_dummy()) d = 0;
    else d = port_pad_filter(1, dummy_pad());
    p1 = port_pad_filter(0, p1);
    s_pad[0] = trn_out.pad[0] = p1;
    s_pad[1] = trn_out.pad[1] = d;
    hist_push(0, p1);
    hist_push(1, d);
}

/* In place of the game's logic of a frame */
static void trn_step(void) {
    if (!port_live()) {
        port_dead_round();
        trn_out.rec = trn_out.play = 0;
        t.start_ok = t.rev_on = t.corner_n = t.ex_on = 0;
        s_pad[0] = s_pad[1] = 0;
        port_logic();
        return;
    }
    if (!t.start_ok) {
        t.start_ok = 1;
        t.raw_prev = 0xFFFF;
        t.start_cam = CAM_X;
        for (int s = 0; s < 2; s++) t.start_x[s] = POS_X(s);
        port_round_start();
    }
    u32 keep = port_sys_keep();
    if (!port_paused()) { cpu_switch(); pads(); }
    port_logic();
    port_sys_back(keep);
    if (!s_on || port_paused()) return;
    if (!port_flash()) { trn_out.frames++; frame_data(); }
    stats();
    vitals();
    corner_step();
}

/* ------------------------------------------------------------ drawing */

static char *cat(char *d, const char *s) { while (*s) *d++ = *s++; *d = 0; return d; }
static char *num(char *d, int v) {
    char b[6];
    int n = 0;
    if (v < 0) { *d++ = '-'; v = -v; }
    do { b[n++] = (char)('0' + v % 10); v /= 10; } while (v && n < 6);
    while (n) *d++ = b[--n];
    *d = 0;
    return d;
}

/* Digit of the numeric keypad; index = right | left<<1 | down<<2 | up<<3 */
static char dir_digit(u32 p) { return "5645236589658525"[p & 15u]; }

static void draw_inputs(void) {
    static const u16 bit[6] = { G_LP, G_MP, G_HP, G_LK, G_MK, G_HK };
    char b[8];
    for (int s = 0; s < 2; s++) {
        u8 k = t.hist_head[s];
        for (u32 r = 0; r < HIST_N; r++) {
            const ent_t *h = &t.hist[s][k];
            if (!h->n) break;
            int x = s ? INPUTS_X2 : INPUTS_X1, y = INPUTS_Y + (int)r * 9;
            core_text(x, y, (num(b, h->n), b), r ? FAINT : WHITE);
            x += 3 * CH_W + 3;
            char c = dir_digit(h->pad);
            if (c != '5') core_glyph(x, y, core_arrow[c - '1'], WHITE);
            x += CH_W + 1;
            for (u32 i = 0; i < 6u; i++) if (h->pad & bit[i]) x += core_button(x, y, 0, bit[i]);
            k = (u8)(k ? k - 1u : HIST_N - 1u);
        }
    }
}

static void draw_stats(void) {
    char b[32], *p;
    if (!CFG(C_DAMAGE)) {
        num(cat(b, "DAMAGE "), trn_out.last_dmg);
        core_text(STATS_X, STATS_Y, b, WHITE);
        p = num(cat(b, "COMBO "), trn_out.hits);
        num(cat(p, " HIT "), trn_out.combo_dmg);
        core_text(STATS_X, STATS_Y + 9, b, WHITE);
        p = num(cat(b, "MAX "), trn_out.max_hits);
        num(cat(p, " HIT "), trn_out.max_dmg);
        core_text(STATS_X, STATS_Y + 18, b, GRAY);
    }
    if (!CFG(C_FRAMES)) {
        num(cat(b, "STARTUP "), trn_out.startup);
        core_text(STATS_X, STATS_Y + 27, b, FAINT);
        if (trn_out.adv_valid) {
            p = cat(b, trn_out.adv_guard ? "ON GUARD " : "ON HIT ");
            if (trn_out.adv > 0) *p++ = '+';
            num(p, trn_out.adv);
            core_text(STATS_X, STATS_Y + 36, b, trn_out.adv < 0 ? RED : GREEN);
        }
    }
    port_draw_stats(STATS_Y + 45);
}

/* A frame that is nearly late sends the packets of the one before again, four times in a row at most */
#ifdef port_lines
static u8 s_again = 0xFF;
static int again(void) {
    u32 n = port_lines();               /* since the last vertical blank */
    if (n <= PORT_LINES_BUSY || n >= PORT_LINES_LATE || s_again >= 4u || CFG(C_BOXES) || s_dl.parts) return 0;
    s_again++;
    return 1;
}
#endif

static void trn_draw(void) {
#if defined PORT_PIO && !defined PORT_LIST_WORDS
    port_present();                     /* the picture has to be there first */
#endif
    int on = port_live() && !port_paused();
#ifdef port_lines
    if (!on) s_again = 0xFF;
    else if (again()) {
        port_present();
        port_drawotag(s_list);
        return;
    } else s_again = 0;
#endif
    if (on && (on = core_begin())) {
        if (CFG(C_BOXES)) port_draw_boxes();
        if (!CFG(C_INPUTS)) draw_inputs();
        draw_stats();
        port_draw_extra();
        if (trn_out.rec || trn_out.play)
            core_text(STATS_X, SAY_Y + 10, trn_out.rec == 1 ? "MOVE TO RECORD" : trn_out.rec ? "RECORDING" : "PLAYBACK", trn_out.rec ? RED : GREEN);
        if (t.msg_t) { t.msg_t--; core_text(STATS_X, SAY_Y, t.msg, GOLD); }
#ifndef PORT_LIST_WORDS
        core_end();
#endif
    }
#ifdef PORT_LIST_WORDS
    port_present();                     /* it waits for the picture: the packets were built in that time */
    if (on) core_end();
#elif !defined PORT_PIO
    port_present();
#endif
}

/* ------------------------------------------------------------ menu */

static u32 row_count(const item_t *it) {
    return it->n != N_DYN ? it->n : it->cfg == C_REVMOVE ? n_own() + port_generics() : port_dyn_count(it->cfg);
}

static void draw_menu(void) {
    if (!core_begin()) return;
    core_panel("TRAINING");
    u32 sel = trn_out.sel, top = sel >= MENU_ROWS ? sel - MENU_ROWS + 1u : 0;
    for (u32 r = 0; r < MENU_ROWS && top + r < trn_n_items; r++) {
        const item_t *it = &trn_items[top + r];
        int y = ROWS_Y + (int)r * ROW_H, on = top + r == sel;
        if (on) core_text(PANEL_X + 6, y, ">", GOLD);
        core_text(PANEL_X + 8 + MARGIN, y, it->label, on ? GOLD : it->n ? WHITE : CYAN);
        const char *v = !it->n ? "" : it->n != N_DYN ? core_nth(it->vals, CFG(it->cfg))
                      : it->cfg == C_REVMOVE ? rev_name() : port_dyn_value(it->cfg);
        core_text(PANEL_X + VALUE_X, y, v + (*v == '+'), on ? WHITE : GREEN);
    }
    const char *help = port_row_help(trn_items[sel].cfg);
    if (help) core_text(PANEL_X + MARGIN, PANEL_Y + PANEL_H - 24, help, CYAN);
#ifdef PORT_GAME_FONT
    core_text(PANEL_X + MARGIN, PANEL_Y + PANEL_H - 12,
              "SELECT + " ARROW_L ARROW_D ARROW_R " RESET " ARROW_U " SWAP " SIGN_SQ " RECORD " SIGN_X " PLAY", WHITE);
    core_end();
    port_title("TRAINING");
#else
    int x = PANEL_X + 8 + 25 * CH_W, y = PANEL_Y + PANEL_H - 13;
    core_text(PANEL_X + 8, y, "HOLD SELECT  $\"&:RESET )", GRAY);
    core_text(x - CH_W, y, ":SWAP", GRAY);
    core_text(x + 6 * CH_W, y, "<:RECORD  ,:PLAY", GRAY);
    core_end();
#endif
}

static void menu_close(s16 *st) {
    trn_out.menu = 0;
    t.opened = 0;
    port_resume(st);
}

/* In place of the pause screen, once a frame. st: the game's pause state. */
static void trn_pause(s16 *st, u32 p) {
    u16 raw = RAW_PAD(0), nw = (u16)(raw & ~t.raw_prev);
    (void)p;
    t.raw_prev = raw;
    port_pause_hold(st);
    if (!t.opened) {
        t.opened = 1;
        trn_out.menu = 1;
        core_font();
        port_menu_opened();
        nw = 0;
    }
    if (trn_out.menu == 2) {
        if (!(nw & P_START)) {
            if (!core_list_step(raw, nw)) return;
            nw = 0;
        }
        core_list_on = 0;
        trn_out.menu = 1;
    }
    u16 act = core_repeat(raw, nw);
    u8 sel = trn_out.sel;
    if (act & P_UP) sel = (u8)(sel ? sel - 1u : trn_n_items - 1u);
    else if (act & P_DOWN) sel = (u8)((sel + 1u) % trn_n_items);
    if (sel != trn_out.sel) { trn_out.sel = sel; port_sfx(SFX_MOVE); }

    const item_t *it = &trn_items[sel];
    int chg = act & P_RIGHT ? 1 : act & P_LEFT ? -1 : 0;
    if (nw & (P_CROSS | P_CIR | P_SQ)) {
        if (it->n) chg = 1;
        else if (it->cfg == A_LIST) {
            trn_out.menu = 2;
            core_list_open(0);
            core_list_step(raw, 0);
            return;
        } else {
            port_sfx(SFX_CONFIRM);
            if (it->cfg == A_EXIT) {
                trn_out.menu = t.opened = 0;
                trn_fini();
                port_quit(st);
                return;
            }
            menu_close(st);
            if (it->cfg == A_CLEAR) {
                for (u32 i = 0; i < N_SLOTS; i++) t.rec_len[i] = 0;
                trn_out.play = trn_out.rec = 0;
                say("RECORDINGS CLEARED");
            } else if (it->cfg == A_RESET) reset_pos(G_D);
            else port_menu_action(it->cfg);
            return;
        }
    }
    if (nw & (P_START | P_TRI)) { port_sfx(SFX_PAUSE); menu_close(st); return; }
    if (chg && it->n) {
        int n = (int)row_count(it), v = CFG(it->cfg) % n + chg;
        CFG(it->cfg) = (u8)(v < 0 ? n - 1 : v >= n ? 0 : v);
        port_sfx(SFX_MOVE);
    }
    draw_menu();
}

/* Rows every game has, for trn_items */
#define ROW_LIST       { "COMMAND LIST",      A_LIST,      0, 0 }
#define ROW_HP_MODE    { "HEALTH",            C_HP_MODE,   3, "REFILL\0INFINITE\0NO REFILL" }
#define HPV            "100%\0" "75%\0" "50%\0" "25%\0" "10%"
#define ROW_HP1        { "1P HEALTH",         C_HP1,       5, HPV }
#define ROW_HP2        { "DUMMY HEALTH",      C_HP2,       5, HPV }
#define POWV           "NORMAL\0MAX\0EMPTY\0LEVEL 1\0LEVEL 2\0LEVEL 3"
#define ROW_POW1       { "1P POWER",          C_POW1,      6, POWV }
#define ROW_POW2       { "DUMMY POWER",       C_POW2,      6, POWV }
#define ROW_TIMER      { "TIMER",             C_TIMER,     2, "OFF\0ON" }
#define ROW_STANCE     { "DUMMY STANCE",      C_STANCE,    N_STANCES, STANCES }
#define ROW_GUARD      { "DUMMY GUARD",       C_GUARD,     4, "NONE\0ALL\0AFTER FIRST HIT\0RANDOM" }
#define ROW_ESCAPE     { "THROW ESCAPE",      C_ESCAPE,    2, "OFF\0ON" }
#define ROW_RISE       { "QUICK RISE",        C_RISE,      2, "OFF\0ON" }
#define ROW_STUN       { "STUN",              C_STUN,      2, "ON\0OFF" }
#define ROW_REV        { "REVERSAL",          C_REV,       5, "OFF\0AFTER GUARD\0AFTER HIT\0WAKE-UP\0ALL" }
#define ROW_REVMOVE    { "REVERSAL MOVE",     C_REVMOVE, N_DYN, 0 }
#define ROW_REVSTR     { "REVERSAL STRENGTH", C_REVSTR,    3, "LIGHT\0MEDIUM\0HEAVY" }
#define ROW_SLOT       { "RECORD SLOT",       C_SLOT,      5, "1\0" "2\0" "3\0" "4\0" "5" }
#define ROW_PLAY       { "PLAYBACK",          C_PLAY,      3, "ONCE\0LOOP\0RANDOM SLOT" }
#define ROW_PLAYGUARD  { "GUARD IN PLAYBACK", C_PLAYGUARD, 2, "OFF\0ON" }
#define ROW_INPUTS     { "INPUT DISPLAY",     C_INPUTS,    2, "ON\0OFF" }
#define ROW_DAMAGE     { "DAMAGE",            C_DAMAGE,    2, "ON\0OFF" }
#define ROW_FRAMES     { "FRAME DATA",        C_FRAMES,    2, "ON\0OFF" }
#define ROW_GAUGES     { "STUN GAUGES",       C_GAUGES,    2, "ON\0OFF" }
#define ROW_BOXES      { "HITBOXES",          C_BOXES,     2, "OFF\0ON" }
#define ROW_RESET      { "RESET POSITION",    A_RESET,     0, 0 }
#define ROW_CLEAR      { "CLEAR RECORDINGS",  A_CLEAR,     0, 0 }
#define ROW_EXIT       { "EXIT TRAINING",     A_EXIT,      0, 0 }
