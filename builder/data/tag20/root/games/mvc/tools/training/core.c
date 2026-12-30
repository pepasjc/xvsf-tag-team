/* Marvel vs. Capcom: command list, font and panel of the shared training mode, with this game's
 * fighters and rows. Both programs include it: training.c and pause.c. */
#include "trn.h"
#include "trn_commands_packed.h"

#define port_commands(f) (trn_commands[f])
#define port_common_commands() trn_common

/* The shared rows: for TAG ON, for TAG OFF with a second fighter or with a special partner, for all */
enum { N_TAG = 5, N_SECOND = 3, N_SPECIAL = 2 };
static int common_row(int v, const char *p) {
    u32 i = 0;
    if (CHAR(view_obj(v)) == 17u) return 0;                 /* Onslaught has his own moves only */
    for (const char *q = trn_common; q != p; q = core_nth(q, 2)) i++;
    if (i >= N_TAG + N_SECOND + N_SPECIAL) return 1;
    if (core_trn && v >= 2) return i == N_TAG + N_SECOND || (TAG_OFF && i == N_TAG + N_SECOND + 1u);    /* a dummy alone */
    if (i < N_TAG) return !TAG_OFF;
    return TAG_OFF && (i >= N_TAG + N_SECOND) == (CHAR(view_obj(v)) == CHAR(view_obj(v ^ 1)));
}
#define port_common_row(v, p) common_row(v, p)

static const char *port_view_label(int v) {
    return core_nth("1P\0" "1P PARTNER\0" "2P\0" "2P PARTNER\0" "DUMMY", (u32)(core_trn && v == 2 ? 4 : v));
}

/* The page of the list is this game's own (list.c); the shared one is not linked */
#define core_list_step shared_list_step
#include "../../../../common/training/trn_core.c"
#undef core_list_step
#include "list.c"
