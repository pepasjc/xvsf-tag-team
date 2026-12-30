# --l2g on 8 MB discs (mkap8.py): the gate of tools/l2/l2.py GATE_SRC in three pieces, because its own span is the menu
# probe's here (ap8menu.S).  Same rules: only $at (and v0 / v1 as there) changes, no stack.  After an 8 MB load the first
# word of the image is 0 (heapcap), so every call returns the stock pointer.  To make room, ap8menu.S's ap8wr0 is
# replaced by the four small pieces below (same instructions, two more jumps).

# ---------------------------------------------------------------- group pointer: is the image in?
g2gate: lui     $at, %hi(G2AT)
        lw      $at, %lo(G2AT)($at)             # first word of the image
        nop
        srl     $at, $at, 16
        xori    $at, $at, MAGIC_HI
        bnez    $at, 1f
        lui     $at, %hi(G2END)
        j       g2gateb
        lw      $at, %lo(G2END)($at)            # last code word of the image
1:      jr      $ra
        nop

# ---------------------------------------------------------------- the image's end is there too: run it
g2gateb:
        nop
        srl     $at, $at, 16
        xori    $at, $at, MAGIC_HI
        bnez    $at, 1f
        nop
        j       G2ENT
        nop
1:      jr      $ra
        nop

# ---------------------------------------------------------------- pointer to the first part header (+ 6)
g2gate6:
        lui     $at, 0x8000
        or      $v1, $v1, $at
        j       g2gate
        addiu   $v0, $v0, 6

# ---------------------------------------------------------------- write / read-back at +2, +4, +6 MB: setup (ap8wr0)
ap8wr0: lui     $t0, %hi(TLDBG + 12)
        addiu   $t0, $t0, %lo(TLDBG + 12)
        j       ap8wr1
        lw      $t1, 0($t0)                     # low word (restored after every test)

# ---------------------------------------------------------------- setup, continued
ap8wr1: ori     $v1, $zero, 2
        lui     $t8, 0x0020                     # step 2 MB
        j       ap8wr2
        lui     $a3, 0xbfc0                     # BIOS ROM

# ---------------------------------------------------------------- setup, continued
ap8wr2: lui     $a2, 0x0060                     # last offset
        j       ap8wr3
        nor     $t9, $t1, $zero                 # pattern

# ---------------------------------------------------------------- setup, continued
ap8wr3: j       ap8wr
        lui     $t2, 0x0020
