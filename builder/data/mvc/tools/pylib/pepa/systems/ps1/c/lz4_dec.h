/* psx_lz4_dec.h: fast real-PS1-safe MIPS R3000A raw LZ4 block decompressor + 8 MB preload archive types. */
#ifndef PEPA_PSX_LZ4_DEC_H
#define PEPA_PSX_LZ4_DEC_H

#include <stdint.h>

/* Implemented in pepa/systems/ps1/c/lz4_dec.S (~240 bytes, 0 stack, 0 scratchpad). */
extern uint32_t psx_lz4_dec(uint8_t *dst, const uint8_t *src, uint32_t src_len);

#define R8_ARC_MAGIC  0x5A4C3852u /* "R8LZ" */

typedef struct {
    uint32_t magic;       /* R8_ARC_MAGIC */
    uint32_t fingerprint; /* unique build fingerprint (CRC32/hash of archive) */
    uint32_t n_entries;   /* number of entries in TOC immediately following header */
    uint32_t total_bytes; /* total archive byte size (2048-byte aligned) */
    uint32_t toc_bytes;   /* sizeof(r8_arc_hdr_t) + n_entries * sizeof(r8_arc_ent_t) */
    uint32_t reserved;
} r8_arc_hdr_t; /* 24 bytes */

typedef struct {
    uint32_t key_a;       /* LBA or file_id or path hash */
    uint32_t key_b;       /* pos_bcd or n_sub or first4 */
    uint32_t raw_size;    /* exact uncompressed byte size */
    uint32_t cmp_size;    /* stored byte size (== raw_size if stored uncompressed) */
    uint32_t data_off;    /* 4-byte aligned byte offset from archive base */
    uint32_t raw_cksum;   /* word checksum of uncompressed bytes */
    char     path[24];    /* NUL-terminated path (optional, for path-keyed games) */
} r8_arc_ent_t; /* 48 bytes */

#endif /* PEPA_PSX_LZ4_DEC_H */
