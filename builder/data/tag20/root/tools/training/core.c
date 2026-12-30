/* X-Men vs. Street Fighter: command list, font and panel of the shared training mode, with this
 * game's fighters and rows. Both programs include it: training.c and pause.c. */
#include "trn.h"
#include "trn_commands_packed.h"

#define port_commands(f) (trn_commands[f])
#define port_common_commands() trn_common

/* The shared rows: first N_PARTNER that need a partner, then those that not everybody has: three for the
 * buttons that throw, three for throws in the air, the jump off the wall. The rest is for every fighter. */
#define N_PARTNER 3u
static const u32 s_who[] = {                 /* bit per fighter */
    0x04869u, 0x00002u, 0x3B694u,           /* THROW: medium and heavy punch; heavy kick too; both kicks too */
    0x17E49u, 0x00002u, 0x20080u,           /* AIR THROW: medium and heavy punch; heavy punch; both kicks too */
    0x00821u,                               /* WALL JUMP */
};
#define N_WHO     (sizeof s_who / sizeof *s_who)
#define APOCALYPSE 8u
static int common_row(int v, const char *p) {
    u32 i = 0, f = port_view_fighter(v);
    for (const char *q = trn_common; q != p; q = core_nth(q, 2)) i++;
    if (f == APOCALYPSE) return 0;
    if (i < N_PARTNER) return !(core_trn && v == 2) && (i || !TAG_OFF);     /* the dummy is alone; TAG OFF: no tag */
    i -= N_PARTNER;
    return i >= N_WHO || (s_who[i] >> f & 1u);
}
#define port_common_row(v, p) common_row(v, p)

static const char *port_view_label(int v) {
    return core_nth("1P\0" "1P PARTNER\0" "2P\0" "2P PARTNER\0" "DUMMY", (u32)(core_trn && v == 2 ? 4 : v));
}

#include "../../common/training/trn_core.c"
