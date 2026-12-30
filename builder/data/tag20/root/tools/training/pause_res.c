/* X-Men vs. Street Fighter: the resident part of the command list in the pause of the other modes, where
 * the game had the meter and life refill of its own training mode (0x8008C760).
 *
 * The row COMMAND LIST of the pause menu (pause_menu.c) opens it. Its program (pause.c) is read over the first LIST_ROOM
 * bytes of a fighter's code, which does not run in a pause; they wait in unused video memory. The music
 * is paused by then: pause.c gives it its place on the disc back. */
#include "trn.h"
extern void psx_flush_cache(void);         /* load.c */
#include "pause.h"

#define FILES        0x8003D91Cu
#define fn_loadfile  ((void (*)(u32, u32))0x8002DE3Cu)
#define fn_pause     ((void (*)(u8 *))0x80029A00u)
#define fn_text      ((void (*)(const char *, int, int, int, int, int))0x8002D79Cu)      /* the small letters */
#define fn_cd        ((int (*)(u32, const void *, void *))0x800128F0u)
#define fn_drawsync  ((int (*)(int))0x80016454u)
typedef int (*image_fn)(const s16 *, u32);
#define fn_load_image  ((image_fn)0x80016718u)      /* RAM to video memory */
#define fn_store_image ((image_fn)0x8001677Cu)      /* and back */

__asm__(".section .table,\"aw\"\n .globl pl_file\npl_file: .space 8\n .previous\n");
extern u32 pl_file[2];
static u8 s_open;

static void swap(image_fn f) {
    static const s16 at[3][4] = { LIST_SAVE };
    u32 a = LIST_AT;
    for (u32 i = 0; i < 3u; i++) { f(at[i], a); a += (u32)(at[i][2] * at[i][3]) * 2u; }
    fn_drawsync(0);
}

void pl_open(u8 *st) {
    u8 pos[8] __attribute__((aligned(4)));
    u32 table = FILES;
    __asm__("" : "+r"(table));              /* the address itself in the code: the region tools look for it */
    s_open = 1;
    fn_cd(0x11, 0, pos);                                    /* where the music stands */
    swap(fn_load_image);
    fn_loadfile(((u32)pl_file - table) >> 3, LIST_AT);
    psx_flush_cache();
    ((void (*)(u32, const u8 *))W(LIST_AT))(st[0xE], pos);
}

void pl_step(u8 *st) {
    u32 side = st[0xE];
    volatile u16 *pad = &H(0x8004C2B0u + side * 2u), *last = &H(0x800420D0u + side * 2u);
    if (s_open) {
        if (LIST_STATE) return;
        s_open = 0;
        if (LIST_START) {                   /* the PAUSE screen gets the press */
            st[3] = 0;
            *pad |= 0x800u;
            *last &= (u16)~0x800u;
        }
        swap(fn_store_image);
        psx_flush_cache();
    } else if (st[2] == 1 && !st[3]) fn_text("SELECT: MENU", 0xD0, 0x90, 8, 0x33, 1);
    fn_pause(st);
}
