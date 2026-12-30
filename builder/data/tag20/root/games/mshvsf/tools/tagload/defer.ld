/* defer.c: around the speed meter's RAM part (0x801fe640-0x801fe900, tools/speed/meter.py) */
SECTIONS {
  .defer 0x801fe200 : { *(.first) *(.text) *(.rodata*) . = ALIGN(4); }
  .stock 0x801fe8d8 : { *(.stock) }                             /* (--calls) */
  .behind 0x801fe900 : { *(.behind) . = ALIGN(4); }
  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }
}
