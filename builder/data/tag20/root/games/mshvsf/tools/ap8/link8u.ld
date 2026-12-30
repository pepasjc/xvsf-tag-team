/* link8.ld for mkap8.py --l2g: no 8 MB loader in the blob, up8.S instead */
SECTIONS {
  .glue 0x80013580 : { glue.o(.glue) }  glue_end = .;
  .heapcap 0x80010df8 : { glue.o(.heapcap) }  heapcap_end = .;
  .rdloop 0x80024444 : { glue.o(.rdloop) }  rdloop_end = .;
  .rdent 0x80024554 : { glue.o(.rdent) }  rdent_end = .;
  .blob 0x80087e10 : { up8.o(.entry8) *(.text) *(.text.*) *(.rodata*) *(.data*) *(.sdata*) *(.sbss*) *(.bss*) *(COMMON) . = ALIGN(4); *(.sdir) . = ALIGN(4); *(.rzdir) . = ALIGN(4); . = . + PAD; *(.dir) . = ALIGN(4); }  blob_end = .;
  tl_strong = blob_end;
  /DISCARD/ : { glue.o(.entry) *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }
}
