/* Shared by pause.c and pause_res.c, read by build.py: the room of the command list in a pause */
#define LIST_AT     0x800D1000u             /* start of the code of 1P's first fighter */
#define LIST_ROOM   0x2000u
/* Unused video memory, LIST_ROOM bytes together: x, y, width, height */
#define LIST_SAVE   { 680, 324, 22, 128 }, { 658, 452, 44, 20 }, { 692, 472, 10, 40 }
#define LIST_STATE  W(LIST_AT + 4u)         /* 0 = closed */
#define LIST_START  W(LIST_AT + 8u)         /* 1 = START closed it: the fight goes on */
void pl_open(u8 *st);                   /* pause_res.c: reads the list and starts it */
_Static_assert((22 * 128 + 44 * 20 + 10 * 40) * 2 == LIST_ROOM, "the borrowed RAM has to fit");
