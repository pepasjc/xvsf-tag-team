/* the 8 MB loader in upper RAM (mkap8.py --l2g): entry8.S, ap8.o; the blob's symbols come with -R ap8.elf */
SECTIONS {
  .up8 CODE8 : { entry8.o(.entry8) ap8.o(.text .text.* .rodata* .data* .sdata* .sbss* .bss* COMMON) . = ALIGN(4); ap8.o(.dir8) . = ALIGN(4); }
  /DISCARD/ : { entry8.o(*) ap8.o(*) }
}
