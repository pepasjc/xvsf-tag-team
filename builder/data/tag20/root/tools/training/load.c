/* X-Men vs. Street Fighter: what stays in RAM of the training mode, where the game had its own training
 * menu (0x80029620). The battle loader puts one file after the other behind the stage's; in a training
 * fight room for the module stays free between them. It is linked for its address, which depends on the stage. */
#include "trn.h"
#include "flush.h"

typedef struct { u32 msf, size; } file_t;
#define FILES       0x8003D91Cu
#define fn_loadfile ((void (*)(u32, u32))0x8002DE3Cu)
#define fn_next     ((u32 (*)(u32, u32))0x80054428u)

/* build.py fills the table: the size of the modules, then where each is on the disc. */
__asm__(".section .table,\"aw\"\n .globl trn_files\ntrn_files: .space 48\n .globl trn_saved\ntrn_saved: .space 24\n .previous\n");
extern u32 trn_files[12];
static u32 s_entry[4], s_to;

/* The game's file number is a distance from its own table. That table and this code are a different way
 * apart in each region, so the entry goes where a whole number reaches it. */
static void read_module(void) {
    u32 table = FILES;
    __asm__("" : "+r"(table));                  /* the address itself in the code: the region tools look for it */
    u32 n = ((u32)s_entry + 7u - table) >> 3;
    file_t *f = (file_t *)(table + n * 8u);
    f->msf = trn_files[1u + STAGE];
    f->size = trn_files[0];
    fn_loadfile(n, s_to);
    psx_flush_cache();
    (*(void (**)(void))s_to)();
}

/* The dummy has no partner. The game never shows the one it picks and gives it no life, but the battle
 * loader reads its files. With the dummy's own number there it finds them loaded, as in a fight of a
 * character against itself, and the module has their room. It is read last: the drive is next to it then. */
void trn_battle(void) {
    s_to = 0;
    if (MODE == 3u) {
        u16 *id = (u16 *)(PLAYERS == 2u ? 0x800423B2u : 0x800423B6u);
        id[1] = id[0];
    }
    ((void (*)(void))0x8002AC38u)();
    if (s_to) read_module();
}

u32 trn_load(u32 id, u32 at) {
    u32 more = 0;
    if (MODE == 3u && B(0x800421ADu) == 1u) {
        s_to = 0x80098000u + at;
        more = trn_files[0];
    }
    return more + fn_next(id, at + more);
}
