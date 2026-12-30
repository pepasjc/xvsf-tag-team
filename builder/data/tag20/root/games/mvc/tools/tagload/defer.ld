/* --defer: the deferred-read image (defer.h); up to dfr_entry it runs at DEFER_AT, the entry runs where it was read */
SECTIONS {
  .defer 0x80097f38 : { *(.darg) *(.first) *(.text*) *(.rodata*) *(.data*) *(.bss*) *(COMMON) . = ALIGN(4); *(.entry) . = ALIGN(4); }
  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }
}
