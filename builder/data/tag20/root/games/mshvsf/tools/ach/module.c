/* module.c: MSHvSF achievements menu module (1.2 --achsplit; docs/ACHIEVEMENTS.md "1.2: core + menu module").

   tools/ach/ach.c compiled with ACH_SPLIT=2: the ACHIEVEMENTS page, the memory card's directory / read / create (only
   ever run at the main menu) and the descriptions (gen/set_desc.c).  Linked at MOD_AT (mshach.py: the RAM right after
   OPE.ARC, which the game loads with the module now) against the resident core's symbols (the unlock bits, the card
   block and its queued write, the popup, the text helpers stay in the core).  The core calls +0x10 / +0x18 only while
   +8 is the sum of the +4 words from +0x10 (mshach.py seals it): a fight overwrites this RAM, the menu loads it again.
     +0x00 'ACHM', +0x04 words summed, +0x08 their sum, +0x0c 0, +0x10 j mod_page (the page), +0x18 j mod_idle (card) */
#include "ach.c"

/* memory card file: title (Shift-JIS "MSHvSF ACHIEVEMENTS"; port.c has it without ACH_SPLIT) */
const uint8_t ach_file_title[64] = {
	0x82,0x6c, 0x82,0x72, 0x82,0x67, 0x82,0x96, 0x82,0x72, 0x82,0x65, 0x81,0x40,
	0x82,0x60, 0x82,0x62, 0x82,0x67, 0x82,0x68, 0x82,0x64, 0x82,0x75, 0x82,0x64, 0x82,0x6c, 0x82,0x64, 0x82,0x6d,
	0x82,0x73, 0x82,0x72, 0 };

__asm__(".set push\n.set noreorder\n.section .text.entry,\"ax\"\n.globl _mstart\n_mstart:\n"
        ".word 0x4d484341\n.word 0\n.word 0\n.word 0\nj mod_page\nnop\nj mod_idle\nnop\n.set pop\n");
