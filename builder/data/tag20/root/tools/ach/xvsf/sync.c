/* sync.c: XvSF, the sync code of the ACHIEVEMENTS page (tools/ach/ach_sync.h).  The runtime's kernel RAM is full, so this is a
   module of its own behind the menu overlay: OPDEMO.BIN is SYNC_LEN bytes longer on the disc and brings it to SYNC_AT with
   the menu (tools/ach/xvach.py sync_module).  port.c calls +8 instead of ach_page, with the text routine in its direct mode;
   it does not test for the module (every image with the page must have it: xvach.sync_module).
     +0 SYNC_MAGIC, +4 0, +8 j mod_sync, +0x10 j create (ach_create.h, called by the runtime at the main menu), end - 4 SYNC_MAGIC */
#include "meta.h"
/* the runtime's own (ach.c) */
extern uint8_t ach_bits[], sec[];
extern const uint16_t ra_nach;
extern struct ach_dbg ach_dbg;
extern int rt_sector, rt_wait;
extern uint16_t recheck;
void* memcpy(void*, const void*, unsigned);
int bios_open(const char* name, int mode);
int bios_lseek(int fd, int off, int whence);
int bios_read(int fd, void* buf, int n);
int bios_close(int fd);
int bios_card_write(int port, int sector, const void* buf);
static const char* const path[2] = { "bu00:" PORT_FILE, "bu10:" PORT_FILE };
#include "ach_sync.h"
extern const uint8_t ach_icon[], ach_file_title[];
int bios_write(int fd, const void* buf, int n);
void* memset(void*, int, unsigned);
void make_block(void* buf);
#define BLK_OFF 0x200
#define CREATE
#include "ach_create.h"
int ach_page(void);

__asm__(".set push\n.set noreorder\n.section .text.entry,\"ax\"\n.globl _mstart\n_mstart:\n"
        ".word 0x434e5953\n.word 0\nj mod_sync\nnop\nj create\nnop\n.set pop\n");

/* one call of the page -> 1: open, 0: closed.  The code closes when the button is let go, not when it is pressed: the
   page does not see the pad while the code is up, and would take a button that is still down for a new press */
int mod_sync(void) {
	static uint16_t held, seen;                 /* seen: pressed since the code came up */
	const uint16_t h = PORT_PAD_HELD(), pad = (uint16_t)(h & ~held);
	uint16_t up = (uint16_t)(held & ~h);
	held = h;
	if (sync_on.on || (pad & PORT_B_SYNC)) {
		if (sync_on.on) { up &= seen; seen |= pad; } else seen = 0;
		if (sync_view(up, ach_bits, ra_nach)) return 1;
	}
	if (!ach_page()) return 0;
	PORT_TEXT("SQUARE: SYNC", SYNC_HINT_X, PAGE_Y + PAGE_LINE, SYNC_COL);
	return 1;
}
