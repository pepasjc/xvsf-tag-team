/* Marvel Super Heroes vs. Street Fighter: command list, font and panel of the shared training mode, with this
 * game's fighters and rows. Both programs include it: training.c and pause.c. */
#include "trn.h"
#include "trn_commands_packed.h"

#define port_commands(f) (trn_commands[f])
#define port_common_commands() trn_common

/* The shared rows: those for TAG ON, those for TAG OFF, partner, two for everybody, then dashes and jumps */
#define N_TAG_ON  3u
#define N_TAG_OFF 2u
#define N_PARTNER 1u
#define AT_ROLL   6u
#define AT_LIGHT  8u
#define N_LIGHT   3u
static int common_row(int v, const char *p) {
    u32 i = 0, f = port_view_fighter(v);
    for (const char *q = trn_common; q != p; q = core_nth(q, 2)) i++;
    if (i >= AT_LIGHT && (i < AT_LIGHT + N_LIGHT) == IS_HEAVY(f)) return 0;
    if (f == 20u && (i == 1u || i == 3u || i == AT_ROLL)) return 0;     /* Mech-Zangief has no guard, no hit stuns him */
    if (f == 19u && TAG_OFF && i < AT_ROLL) return 0;                   /* Cyber-Akuma fights alone with TAG OFF */
    if (core_trn && v == 2) return i >= N_TAG_ON + N_TAG_OFF + N_PARTNER;    /* the dummy is alone */
    return i >= N_TAG_ON + N_TAG_OFF || (i < N_TAG_ON) == !TAG_OFF;
}
#define port_common_row(v, p) common_row(v, p)

static const char *port_view_label(int v) {
    return core_nth("1P\0" "1P PARTNER\0" "2P\0" "2P PARTNER\0" "DUMMY", (u32)(core_trn && v == 2 ? 4 : v));
}

/* The page of the list is this game's own (list.c); the shared one is not linked */
#define core_list_open shared_list_open
#define core_list_step shared_list_step
#define core_panel shared_panel
#include "../../../../common/training/trn_core.c"
#undef core_list_open
#undef core_list_step
#undef core_panel

/* The page behind the list and the training menu: the fight at a quarter of its light, for the bars and names at the top */
void core_panel(const char *title) {
    shared_panel(title);
    shared_panel(title);
}
#include "list.c"
