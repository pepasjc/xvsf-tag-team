SECTIONS {
  .sel 0x807f0000 : { sel8.o(.text) *(.text) *(.text.*) *(.rodata*) *(.data*) *(.sdata*) . = ALIGN(4); *(.dir) . = ALIGN(4); s8_img_end = .; }
  .bss : { *(.sbss*) *(.bss*) *(COMMON) . = ALIGN(4); s8_bss_end = .; }
  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }
}
