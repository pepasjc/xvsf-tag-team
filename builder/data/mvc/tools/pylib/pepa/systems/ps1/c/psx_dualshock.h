/* psx_dualshock.h: Memory-Card-safe and POPS-safe PlayStation DualShock driver.
 *
 * Uses BIOS InitPAD / StartPAD / ChangeClearPAD (34-byte poll buffers) so Memory Card
 * I/O (InitCARD / StartCARD) stays intact, plus an optional one-shot SIO0 analog-mode
 * unlock (0x43 enter config -> 0x44 set analog 0x73 -> 0x43 exit config).
 *
 * Hardware caveats learned on real PS1 / MiSTer FPGA:
 *   - NEVER call StopPAD / StartPAD inside the analog unlock once StartCARD() is active:
 *     BIOS StartPAD resets the SIO0 VBlank chain and detaches StartCARD(), causing
 *     _card_info / WaitEvent to hang. Wrap the short SIO0 command sequence in
 *     EnterCriticalSection / ExitCriticalSection only.
 *   - If a game calls PadInit() inside its own InitCARD/StartCARD setup routine, guard
 *     that call (or replace it with ChangeClearPAD(0)) so InitPAD does not clobber StartCARD.
 *   - Skip direct SIO0 analog unlock on PS2 POPS (COP0 PRID & 0xFFFF == 0x0200).
 */
#ifndef PEPA_PSX_DUALSHOCK_H
#define PEPA_PSX_DUALSHOCK_H

#include <stdint.h>

#define PSX_JOY_DATA (*(volatile uint8_t  *)0x1F801040u)
#define PSX_JOY_STAT (*(volatile uint16_t *)0x1F801044u)
#define PSX_JOY_MODE (*(volatile uint16_t *)0x1F801048u)
#define PSX_JOY_CTRL (*(volatile uint16_t *)0x1F80104Au)
#define PSX_JOY_BAUD (*(volatile uint16_t *)0x1F80104Eu)

typedef struct {
    uint32_t btns;    /* Active-high PsyQ PadRead bitmask */
    uint8_t  active;  /* 1 when DualShock / DualAnalog (0x73 or 0x53) is active */
    uint8_t  dev_id;  /* Raw controller device ID byte (0x41=digital, 0x73=DualShock) */
    int16_t  lx, ly;  /* Left stick -128..127 after deadzone */
    int16_t  rx, ry;  /* Right stick -128..127 after deadzone */
} PsxDualShockState;

static inline int psx_ds_on_pops(void) {
    uint32_t prid;
    __asm__ volatile("mfc0 %0, $15" : "=r"(prid));
    return (prid & 0xFFFFu) == 0x0200u;
}

static inline void psx_ds_delay(int n) {
    for (volatile int i = 0; i < n; i++) { }
}

static inline int psx_ds_sio_xfer(uint8_t out, uint8_t *in_byte) {
    int t = 4000;
    while (!(PSX_JOY_STAT & 0x0001u)) {
        if (--t <= 0) return 0;
    }
    PSX_JOY_DATA = out;
    t = 4000;
    while (!(PSX_JOY_STAT & 0x0002u)) {
        if (--t <= 0) return 0;
    }
    *in_byte = PSX_JOY_DATA;
    t = 600;
    while (!(PSX_JOY_STAT & 0x0080u) && --t > 0) { }
    PSX_JOY_CTRL |= 0x0010u; /* ACK reset */
    psx_ds_delay(60);
    return 1;
}

static inline void psx_ds_sio_cmd(const uint8_t *cmd, int len) {
    uint8_t dummy;
    PSX_JOY_CTRL = 0x0040u; /* reset */
    psx_ds_delay(40);
    PSX_JOY_MODE = 0x000Du; /* 8N1, baud/1 */
    PSX_JOY_BAUD = 0x0088u; /* ~250 kHz */
    PSX_JOY_CTRL = 0x1003u; /* TXEN | JOYn | select port 1 */
    psx_ds_delay(120);
    while (PSX_JOY_STAT & 0x0002u) (void)PSX_JOY_DATA;
    for (int i = 0; i < len; i++) {
        if (!psx_ds_sio_xfer(cmd[i], &dummy)) break;
    }
    PSX_JOY_CTRL = 0x0000u;
    psx_ds_delay(300);
}

static inline int psx_ds_enter_critical(void) {
    register int a0 __asm__("$a0") = 1;
    register int v0 __asm__("$v0");
    __asm__ volatile("syscall 0" : "=r"(v0) : "r"(a0) : "memory");
    return v0;
}

static inline void psx_ds_exit_critical(void) {
    register int a0 __asm__("$a0") = 2;
    __asm__ volatile("syscall 0" : : "r"(a0) : "memory");
}

/* One-shot DualShock analog mode unlock (0x43 -> 0x44 -> 0x43).
 * Safe with StartCARD() because it never calls StopPAD/StartPAD. */
static inline void psx_ds_try_unlock(void) {
    static const uint8_t cmd_enter[] = { 0x01, 0x43, 0x00, 0x01, 0x00 };
    static const uint8_t cmd_mode[]  = { 0x01, 0x44, 0x00, 0x01, 0x03, 0x00, 0x00, 0x00, 0x00 };
    static const uint8_t cmd_exit[]  = { 0x01, 0x43, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 };
    if (psx_ds_on_pops()) return;
    int crit = psx_ds_enter_critical();
    psx_ds_sio_cmd(cmd_enter, (int)sizeof(cmd_enter));
    psx_ds_sio_cmd(cmd_mode,  (int)sizeof(cmd_mode));
    psx_ds_sio_cmd(cmd_exit,  (int)sizeof(cmd_exit));
    if (crit) psx_ds_exit_critical();
}

static inline int16_t psx_ds_deadzone(int raw_u8, int dz) {
    int v = raw_u8 - 128;
    if (v > -dz && v < dz) return 0;
    if (v > 0) {
        int s = ((v - dz) * 127) / (127 - dz);
        return (int16_t)(s > 127 ? 127 : s);
    }
    int s = ((v + dz) * 128) / (128 - dz);
    return (int16_t)(s < -128 ? -128 : s);
}

/* Decode a 34-byte BIOS InitPAD buffer into PsxDualShockState. */
static inline void psx_ds_decode(const uint8_t *buf, int deadzone, PsxDualShockState *out) {
    if (buf[0] != 0x00u) {
        out->btns = 0;
        out->active = 0;
        out->dev_id = 0;
        out->lx = out->ly = out->rx = out->ry = 0;
        return;
    }
    uint32_t hi = (uint32_t)((uint8_t)(~buf[2]));
    uint32_t lo = (uint32_t)((uint8_t)(~buf[3]));
    out->btns = (hi << 8) | lo;
    out->dev_id = buf[1];
    if (buf[1] == 0x73u || buf[1] == 0x53u) {
        out->active = 1;
        out->rx = psx_ds_deadzone(buf[4], deadzone);
        out->ry = psx_ds_deadzone(buf[5], deadzone);
        out->lx = psx_ds_deadzone(buf[6], deadzone);
        out->ly = psx_ds_deadzone(buf[7], deadzone);
    } else {
        out->active = 0;
        out->lx = out->ly = out->rx = out->ry = 0;
    }
}

#endif /* PEPA_PSX_DUALSHOCK_H */
