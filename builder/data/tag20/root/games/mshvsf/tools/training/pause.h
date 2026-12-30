/* Shared by pause.c, pause_menu.c, pause_res.S and build.py: the command list in the pause of the modes without a training
 * module. Its program is read into the arena of the ahead-of-time sprite decoder, 0x8064 bytes at 0x80087E10. */
#define LIST_FILE   0x800105AC      /* place on the disc and size, as in the game's file table */
#define LIST_POS    0x800105B4      /* where the music stood (answer of GetlocP) */
#define LIST_HINT   0x800105BC      /* text on the PAUSE screen */
#define LIST_NAME   0x800105C9      /* row of the pause menu */
#define LIST_AT     0x8008BE10      /* upper half of the arena: ends where the arena ends */
#define LIST_END    0x8008FE70
