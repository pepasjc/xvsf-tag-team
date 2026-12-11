/* inflate_cfg.h: where inflate keeps its small state (InflateSm, 0x1C0 bytes).
 * Shared by inflate.c and inflate_asm.S (so no C here). Override with
 * -DINFLATE_SM_ADDR=0x8xxxxxxx; the default is Chrono Trigger's free RAM. */
#ifndef INFLATE_CFG_H
#define INFLATE_CFG_H
#ifndef INFLATE_SM_ADDR
#define INFLATE_SM_ADDR 0x80033200
#endif
#endif
