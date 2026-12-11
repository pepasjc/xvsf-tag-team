/* psx_host.h: tell where a PS1 game is running (real PS1 / emulator, PS2 POPS, PS2 / PS3 PS1-mode ROM).
 *
 *   #include "psx_host.h"
 *   if (psx_on_pops()) { ... take the POPS-safe path ... }
 *   if (psx_on_ps23_rom()) { ... PS2 hardware PS1 mode or PS3 ps1_netemu ... }
 *
 * psx_on_pops(): COP0 PRid ($15) == 0x00000200 under PS2 POPS (POPStarter / OPL, measured 2026-12-01 with the
 *   POPSID probe disc). It is 0x00000002 on a real PS1 (SCPH-5500 + PSIO), MiSTer, Beetle and SwanStation.
 *   One mfc0: no side effects, cannot hang. Emulators never return 0x200, so a scenario test of the POPS path needs a
 *   build-time override (define PSX_HOST_FORCE_POPS).
 *   PSP POPS: not measured yet (its BIOS date is 0x19951204 like a PS1, so the date check below does not see it).
 *
 * psx_on_ps23_rom(): the BCD date word at 0xBFC00100 is 2001 or later. Every PS1 ROM is dated 2000 or earlier
 *   (newest: 4.5 05/25/00); the PS2's PS1-mode ROM (5.0, 2001 / 2002) and the PS3's ps1_rom.bin (5.0 06/23/03) are not.
 *   PS2 POPS reports 0x19951204 here, so this does NOT detect POPS: use psx_on_pops() for that.
 *
 * See docs/systems/ps1.md "Where the game runs" for the other POPS differences and what breaks under POPS.
 */
#ifndef PEPA_PSX_HOST_H
#define PEPA_PSX_HOST_H

#define PSX_PRID_POPS       0x00000200u
#define PSX_PRID_PS1        0x00000002u
#define PSX_BIOS_DATE_ADDR  0xBFC00100u
#define PSX_BIOS_DATE_PS23  0x20010000u

static inline unsigned int psx_prid(void)
{
    unsigned int p;
    __asm__ volatile ("mfc0 %0, $15" : "=r" (p));
    return p;
}

static inline int psx_on_pops(void)
{
#ifdef PSX_HOST_FORCE_POPS
    return 1;
#else
    return psx_prid() == PSX_PRID_POPS;
#endif
}

static inline int psx_on_ps23_rom(void)
{
    return *(volatile unsigned int *)PSX_BIOS_DATE_ADDR >= PSX_BIOS_DATE_PS23;
}

#endif
