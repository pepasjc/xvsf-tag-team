SECTIONS {
  .calla 0x80007600 : { *(.atab) *(.alast) *(.text) *(.text.*) *(.rodata*) . = ALIGN(4); }
  .callb 0x801ff300 : { *(.bfirst) *(.bdata) *(.bro) *(.b) . = ALIGN(4); }
  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }
}
