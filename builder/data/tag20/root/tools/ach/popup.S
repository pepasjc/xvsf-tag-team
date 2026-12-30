/* popup.S: the achievement strip of the three games (pepa-tools docs/popup.md): one opaque black row 13 pixels high,
   gold cup, white name, gold points, the shared 5x7 font (popfont.S, made by popfont.py from the toolkit's header).

   void popup_blit(const DISPENV* dst, const DISPENV* src, int row, struct pop* p)
     dst = the display area shown next (the picture is finished: call it after DrawSync(0)), src = the one on screen,
     row = the strip's first row in it.  p: +0 len, +1 characters still to draw (len = a new strip), +2 the characters:
     font index, 0x80 = gold.

   Nothing of the strip is kept in VRAM or drawn through the game's lists.  A new strip is written pixel by pixel, CHUNK
   characters a call from the right end; every later call copies what is there from the picture on screen (one GPU command).
   The right margin carries a mark in black (0x8000 beside 0x0000): when the picture on screen does not have it, something
   else wrote there (or the emulator does not read VRAM back) and the whole strip is written again.
   No draw environment, no texture page, no primitive list is touched. */
	.set noreorder
	.set noat
	.equ CHUNK, 10
	.equ P_GOLD, 31 | 25 << 5 | 12 << 10
	.equ P_WHITE, 31 | 30 << 5 | 30 << 10
	.equ G_ONE, 1                           /* the mark: "1" has column 2 in its first row and not column 3 */
	.equ G_SPACE, 37

	.section .text.popup_blit,"ax"
	.align 2
	.globl popup_blit
popup_blit:
	addiu	$sp, $sp, -8
	lbu	$t0, 0($a3)                     /* len */
	lw	$t2, 0($a0)                     /* y << 16 | x of the two areas */
	lw	$t3, 0($a1)
.ifdef pop_w
	addiu	$t4, $zero, pop_w               /* what the picture shows of the width (XvSF: 366 of 384) */
.else
	lh	$t4, 4($a0)                     /* width */
.endif
	sll	$t1, $t0, 1
	addu	$t1, $t1, $t0
	sll	$t1, $t1, 1
	addiu	$t1, $t1, 8                     /* W = 8 + 6 len */
	subu	$t4, $t4, $t1
	sra	$t4, $t4, 1
	sll	$a2, $a2, 16
	addu	$a2, $a2, $t4
	addu	$a0, $t2, $a2                   /* the strip's corner in dst */
	addu	$a1, $t3, $a2                   /* and in src */
	subu	$a1, $a1, $a0                   /* src - dst */
	lbu	$v0, 1($a3)                     /* left */
	lui	$v1, 0x1f80
	ori	$v1, $v1, 0x1810
	sw	$ra, 4($sp)
0:	lw	$t5, 4($v1)
	nop
	sll	$t5, $t5, 5                     /* bit 26: ready for a command (the game's own clear can still run) */
	bgez	$t5, 0b
	addiu	$a2, $zero, CHUNK
	beq	$v0, $t0, Lnew
	lui	$t6, 0x0400
	/* the mark at (W - 4, 3) of the strip on screen */
	lw	$t5, 4($v1)                     /* the GPU's DMA direction, put back below */
	ori	$t7, $t6, 3
	sw	$t7, 4($v1)
	srl	$t5, $t5, 29
	andi	$t5, $t5, 3
	or	$t5, $t5, $t6
	lui	$t6, 0xc000
	sw	$t6, 0($v1)
	lui	$t6, 3
	addu	$t6, $t6, $a0
	addu	$t6, $t6, $a1
	addu	$t6, $t6, $t1
	addiu	$t6, $t6, -4
	sw	$t6, 0($v1)
	lui	$t6, 1
	ori	$t6, $t6, 2
	sw	$t6, 0($v1)
1:	lw	$t6, 4($v1)
	ori	$t7, $zero, 0x8000
	sll	$t6, $t6, 4                     /* bit 27: ready to send */
	bgez	$t6, 1b
	sll	$t9, $v0, 1
	lw	$t6, 0($v1)
	sw	$t5, 4($v1)
	bne	$t6, $t7, Lall
	/* the part drawn so far: from x0 = left ? 4 + 6 left : 0 to the right end */
	addu	$t9, $t9, $v0
	sll	$t9, $t9, 1
	bnez	$v0, 2f
	addiu	$t9, $t9, 4
	move	$t9, $zero
2:	b	Lnext
	sw	$t9, 0($sp)
Lall:	addiu	$a2, $zero, 64
	move	$v0, $t0
Lnew:	addu	$t8, $a0, $t1
	addiu	$t8, $t8, -6                    /* the right margin with the mark; the last character covers its first columns */
	sw	$t1, 0($sp)                     /* x0 = W: nothing to copy */
	addiu	$t6, $zero, G_ONE
	jal	cell
	ori	$t9, $zero, 0x8000

Lnext:	beqz	$v0, Lcopy
	addu	$t7, $a3, $v0
	beqz	$a2, Lcopy
	addiu	$a2, $a2, -1
	addiu	$v0, $v0, -1
	bnez	$v0, 3f
	move	$t8, $a0
	jal	cell                            /* the left margin, before the cup */
	addiu	$t6, $zero, G_SPACE
	move	$t8, $a0
	addiu	$t7, $a3, 1
3:	sll	$t9, $v0, 1
	addu	$t9, $t9, $v0
	sll	$t9, $t9, 1
	addu	$t8, $t8, $t9
	lb	$t6, 1($t7)
	addiu	$t8, $t8, 4
	bgez	$t6, 4f
	ori	$t9, $zero, P_WHITE
	ori	$t9, $zero, P_GOLD
4:	jal	cell
	andi	$t6, $t6, 0x7f
	b	Lnext
	nop

Lcopy:	sb	$v0, 1($a3)
	lbu	$t0, 0($a3)
	lw	$ra, 4($sp)
	lw	$t9, 0($sp)
	sll	$t1, $t0, 1
	addu	$t1, $t1, $t0
	sll	$t1, $t1, 1
	addiu	$t1, $t1, 8
	subu	$t1, $t1, $t9                   /* width of the copy */
	blez	$t1, 5f
	lui	$t6, 0x8000
	sw	$t6, 0($v1)
	addu	$t9, $t9, $a0
	addu	$t6, $t9, $a1
	sw	$t6, 0($v1)
	sw	$t9, 0($v1)
	lui	$t6, 13
	or	$t6, $t6, $t1
	sw	$t6, 0($v1)
5:	jr	$ra
	addiu	$sp, $sp, 8

	.section .text.popup_cell,"ax"
	.align 2
/* one character, 6 x 13 pixels: t8 = y << 16 | x, t6 = font index, t9 = colour; t0-t7, at */
cell:	lui	$t7, 0xa000
	sw	$t7, 0($v1)
	sw	$t8, 0($v1)
	lui	$t7, 13
	ori	$t7, $t7, 6
	sw	$t7, 0($v1)
	sll	$t7, $t6, 2
	addu	$t6, $t6, $t7
	lui	$t7, %hi(popup_font)
	addiu	$t7, $t7, %lo(popup_font)
	addu	$t7, $t7, $t6
	lbu	$t0, 0($t7)
	lbu	$t1, 1($t7)
	lbu	$t2, 2($t7)
	lbu	$t3, 3($t7)
	lbu	$t4, 4($t7)
	sll	$t0, $t0, 21                    /* a column's first row (bit 7) under three black ones */
	sll	$t1, $t1, 21
	sll	$t2, $t2, 21
	sll	$t3, $t3, 21
	sll	$t4, $t4, 21
	sll	$at, $t9, 16
	addiu	$t5, $zero, 13
6:	sra	$t6, $t0, 31
	and	$t6, $t6, $t9
	sra	$t7, $t1, 31
	and	$t7, $t7, $at
	or	$t6, $t6, $t7
	sw	$t6, 0($v1)
	sra	$t6, $t2, 31
	and	$t6, $t6, $t9
	sra	$t7, $t3, 31
	and	$t7, $t7, $at
	or	$t6, $t6, $t7
	sw	$t6, 0($v1)
	sra	$t6, $t4, 31
	and	$t6, $t6, $t9
	sw	$t6, 0($v1)
	sll	$t0, $t0, 1
	sll	$t1, $t1, 1
	sll	$t2, $t2, 1
	sll	$t3, $t3, 1
	addiu	$t5, $t5, -1
	bnez	$t5, 6b
	sll	$t4, $t4, 1
	jr	$ra
	nop
