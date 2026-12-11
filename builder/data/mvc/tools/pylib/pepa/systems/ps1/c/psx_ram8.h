/* psx_ram8.h: safe runtime 2 MB vs. 8 MB PlayStation RAM hardware probe.
 *
 * Derived from the xvsf / mshvsf / mvc / kof96 dual-mode single-disc builds.
 * Call once at boot (before crt0 or before touching addresses >= 0x80200000):
 *
 *   static unsigned int probe_word;
 *   int has_8mb = psx_probe_8mb(&probe_word, 0x80010100u);
 *
 * How it works:
 *   1. Configures RAM_SIZE (0x1F801060) = 0xB88 (BIOS standard 8 MB-capable
 *      decode window; safe on stock 2 MB hardware where upper 6 MB mirrors
 *      the lower 2 MB).
 *   2. Read-only mirror check: compares 32 words at `code_sample_va` (in
 *      lower 2 MB, e.g. 0x80010100 inside the loaded PS-EXE text) against
 *      `code_sample_va + 0x200000`. If all 32 match, RAM is mirrored (2 MB
 *      console) and the probe returns 0 immediately without writing anything
 *      above 2 MB.
 *   3. Write / drain / read-back check at +2 MB, +4 MB, +6 MB relative to
 *      `scratch_lo` (a writable 4-byte address in lower 2 MB RAM). Reads
 *      BIOS ROM (0xBFC00000) between write and read-back to drain the R3000A
 *      4-stage write buffer, verifies `*hi == ~l && *lo == l`, and restores
 *      both `*lo` and `*hi`.
 *
 * Hardware caveat (PS1 / SwanStation / MiSTer FPGA):
 *   PS1 DMA channels (CD-ROM DMA3, GPU DMA2, SPU DMA4) mask physical addresses
 *   to the lower 2 MB (0x001FFFFF). Never pass an address >= 0x80200000 to
 *   CdRead / LoadImage / SsVabTransBody directly; stage through a lower-2 MB
 *   buffer and CPU-memcpy to/from 0x80200000..0x807FFFFF.
 */
#ifndef PEPA_PSX_RAM8_H
#define PEPA_PSX_RAM8_H

#include <stdint.h>

#define PSX_RAM_SIZE_REG       ((volatile uint32_t *)0x1F801060u)
#define PSX_RAM_SIZE_8MB_VAL   0x00000B88u
#define PSX_BIOS_DRAIN_ADDR    ((const volatile uint32_t *)0xBFC00000u)
#define PSX_RAM8_BASE          0x80200000u
#define PSX_RAM8_END           0x80800000u

static inline int psx_probe_8mb(volatile uint32_t *scratch_lo, uint32_t code_sample_va) {
    /* 1. Enable 8 MB decode window. */
    *PSX_RAM_SIZE_REG = PSX_RAM_SIZE_8MB_VAL;

    /* 2. Read-only mirror test against +2 MB (never writes above 2 MB on 2 MB PS1). */
    const volatile uint32_t *c  = (const volatile uint32_t *)code_sample_va;
    const volatile uint32_t *c2 = (const volatile uint32_t *)(code_sample_va + 0x200000u);
    int i;
    for (i = 0; i < 32 && c[i] == c2[i]; i++) {}
    if (i == 32) return 0;

    /* 3. Write / BIOS-ROM-drain / read-back test at +2 MB, +4 MB, +6 MB. */
    uint32_t orig_lo = *scratch_lo;
    int ok = 1;
    for (int k = 1; k < 4 && ok; k++) {
        volatile uint32_t *hi = (volatile uint32_t *)((uint32_t)scratch_lo + (uint32_t)k * 0x200000u);
        uint32_t keep = *hi;
        *hi = ~orig_lo;
        (void)*PSX_BIOS_DRAIN_ADDR; /* drain R3000A write buffer */
        if (*hi != ~orig_lo || *scratch_lo != orig_lo) ok = 0;
        *scratch_lo = orig_lo;
        *hi = keep;
    }
    return ok;
}

static inline int psx_probe_8mb_default(volatile uint32_t *scratch_lo) {
    return psx_probe_8mb(scratch_lo, 0x80010100u);
}

#endif /* PEPA_PSX_RAM8_H */
