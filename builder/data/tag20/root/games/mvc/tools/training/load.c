/* Marvel vs. Capcom: what stays in RAM of the command list, in unused code of the EXE (docs/CODESPACE.md).
 * The list is read from the disc when it is needed. stage.c brings in the training mode. */
#include "trn.h"

/* The game's functions, by address in build.py */
void game_loadfile(int file, u32 at);
void game_flush(void);
int game_cd(int cmd, const void *arg, u8 *answer);
void game_text(const char *s, u32 xy, u32 look);
void game_confirm(int);
#define FILES         0x800255E4u
#define LIST_AT       0x80092C40u
#define HOOK          0x800230ACu
#define MAGIC         0x314E5254u

/* build.py fills the table and checks its place. The game's file number is a distance from its own table, so
 * this one has to lie like it, 4 behind a multiple of 8. */
#define OWN_FILE      ((int)(0x8002FAF4u - FILES) >> 3)
typedef struct { u32 msf, size; } file_t;
#define PART(n) __attribute__((section(".part" #n), noinline, used))
#define DATA(n) __attribute__((section(".data" #n), used))
static u32 s_room DATA(1);                              /* puts the table there */
file_t trn_files[1] DATA(1);
u8 trn_saved[SAVED] DATA(2);
static char s_menu[] DATA(2) = "SELECT:MENU";

/* The sound of the menu; then ask the drive where the music stopped, before a read moves it.  (The music driver does not ask in the pause: its buffer
 * has the answer to the pause command, and the read changes it again.)  The answer goes in the last bytes of the arena. */
static PART(2) void first(void) {
    game_confirm(0);                                    /* the game's sound for a row */
    game_cd(0x11, 0, (u8 *)0x80095C38u);
}

/* The row COMMAND LIST. side: the pad that has the menu. pause.c starts with a mark and the address of its entry. */
PART(1) void trn_list(u32 side) {
    first();
    game_loadfile(OWN_FILE, LIST_AT);
    if (W(LIST_AT) != MAGIC) return;
    game_flush();
    ((void (*)(u32))W(LIST_AT + 4u))(side);
}

/* Every frame of the pause. The answer is 1 while the list is open: the game's pause screen waits. */
PART(0) int trn_paused(u8 *st) {
    if (st[0x58] == 3u) return 0;                       /* TRAINING has its own menu */
    if (W(HOOK) != JAL(0x80022A0Cu)) return 1;          /* pause.c is at work */
    if (!st[3]) game_text(s_menu, 0x00D40094u, 0x08240001u);
    return 0;
}

/* In place of the game's own function (0x80029F44): the pause menu with one row more, around the middle of the picture.
 * The other rows' texts are the game's. */
static char s_command[] DATA(0) = "COMMAND LIST";
static struct { const char *text; u32 xy; } s_rows[4] DATA(0) = {
    { (const char *)0x80028900u, 0x00B00048u }, { s_command, 0x00A00068u },
    { (const char *)0x800288F4u, 0x00B00088u }, { (const char *)0x800288ECu, 0x00B000A8u } };
PART(3) void trn_menu(const s8 *st) {
    for (int i = 0; i < 4; i++) game_text(s_rows[i].text, s_rows[i].xy, st[0x21] == i ? 0x10242001u : 0x10272001u);
}

/* In place of the game's own (0x8002A134): CROSS in the menu, by the row of its cursor; s1 is the pause state. The
 * branches out of it go to the game's code for CONTINUE, KEY CONFIG and QUIT (s0: the cursor of its question),
 * and after the list to the end of the function, for a frame without the menu. */
__asm__(
"   .section .part4,\"ax\"\n   .set push\n   .set noreorder\n   .globl trn_row\n"
"trn_row:\n"
"   lb    $s0, 0x21($s1)\n"
"   nop\n"
"   beqz  $s0, trn_row + 0x38\n"
"   addiu $s0, $s0, -1\n"
"   bnez  $s0, 1f\n"
"   addiu $s0, $s0, -1\n"
"   jal   trn_list\n"
"   lb    $a0, 0x5A($s1)\n"
"   b     trn_row + 0xA8\n"
"   nop\n"
"1: beqz  $s0, trn_row + 0x48\n"
"   nop\n"
"   b     trn_row + 0x60\n"
"   li    $s0, 2\n"
"   .set pop\n   .previous\n"
);

/* In place of the game's call that keeps the music paused; s0 is its pause state */
__asm__(
"   .section .part2,\"ax\"\n   .set push\n   .set noreorder\n   .globl trn_pause_hook\n"
"trn_pause_hook:\n"
"   addiu $sp, $sp, -24\n"
"   sw    $ra, 16($sp)\n"
"   jal   game_xa\n"
"   nop\n"
"   jal   trn_paused\n"
"   move  $a0, $s0\n"
"   lw    $ra, 16($sp)\n"
"   beqz  $v0, 1f\n"
"   addiu $sp, $sp, 24\n"
"   li    $ra, 0x8002A5F4\n"                            /* the end of the pause frame */
"1: jr    $ra\n"
"   nop\n"
"   .set pop\n   .previous\n"
);
