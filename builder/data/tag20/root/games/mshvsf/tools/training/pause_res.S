/* The game's PAUSE screen (state 3 = 0 of the pause at 0x80029854), rewritten in place: "1P PAUSE", START goes on,
 * SELECT opens the menu, and a line says so. s1 = state of the mode.
 * 0x800299E0 to 0x80029A00 was the branch to the training menu: the menu's table entry points behind it now and
 * tools/training/training.c takes the call at 0x80029A00 while a training fight runs. */
#include "pause.h"
#define TEXT        0x80022E20
#define NUMBER      0x800230C8
#define PRESSED     0x8002370C          /* (pad, button): newly pressed, and nothing else held */
#define FIGHTERS    0x80070818          /* the objects of the two on point, 8 bytes apart */
#define COLOUR      0x10244001
#define SMALL       0x08230001          /* the small letters, as below KEY CONFIG */
        .set noreorder
        .set noat
        .text
        .globl pause_screen
#define HERE(at)    pause_screen + (at - 0x80029900)
pause_screen:
        lb      $s0, 0x6E($s1)
        li      $a1, 0x00C00078
        li      $a2, COLOUR
        jal     NUMBER
        addiu   $a0, $s0, 1
        li      $a0, 0x80027E70         /* "P PAUSE" */
        li      $a1, 0x00D00078
        lui     $a2, COLOUR >> 16
        jal     TEXT
        ori     $a2, $a2, COLOUR & 0xFFFF
        li      $a0, LIST_HINT
        li      $a1, 0x00D00090
        lui     $a2, SMALL >> 16
        jal     TEXT
        ori     $a2, $a2, SMALL & 0xFFFF
        move    $a0, $s0
        jal     PRESSED
        li      $a1, 0x800
        beqz    $v0, 1f
        lui     $v0, %hi(FIGHTERS)
        lw      $v1, %lo(FIGHTERS)($v0)
        lw      $v0, %lo(FIGHTERS + 8)($v0)
        li      $a0, 4                  /* the button is no attack: 4 frames without input */
        sb      $a0, 0x14D($v1)
        j       0x80029A44
        sb      $a0, 0x14D($v0)
1:      move    $a0, $s0
        jal     PRESSED
        li      $a1, 0x100
        bnez    $v0, HERE(0x80029A30)
        nop
        b       HERE(0x80029A94)
        nop
