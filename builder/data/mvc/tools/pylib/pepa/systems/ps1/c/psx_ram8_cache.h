/* psx_ram8_cache.h: DMA-safe linear file cache in 8 MB PlayStation expansion RAM.
 *
 * Pairs with psx_ram8.h. Stores cached CD files purely in CPU-accessible upper RAM
 * (0x80200000..0x807FFFFF); callers still load misses into lower-2 MB buffers via the
 * game's native CD DMA3 routine, then copy to/from the 8 MB arena with CPU word copies
 * so CD/GPU/SPU DMA2-4 never receive an address above 0x001FFFFF.
 */
#ifndef PEPA_PSX_RAM8_CACHE_H
#define PEPA_PSX_RAM8_CACHE_H

#include <stdint.h>

typedef struct {
    uint32_t hash;
    uint32_t size;     /* 4-byte aligned size */
    uint32_t data_va;  /* address inside arena_start..arena_end */
    char     path[52]; /* NUL-terminated path key */
} PsxRam8CacheEntry;

typedef struct {
    uint32_t arena_start;
    uint32_t arena_end;
    uint32_t cursor;
    PsxRam8CacheEntry *dir;
    uint32_t max_entries;
    uint32_t count;
    uint32_t hits;
    uint32_t misses;
} PsxRam8Cache;

static inline uint32_t psx_ram8_fnv1a(const char *s) {
    uint32_t h = 2166136261u;
    while (*s) {
        h ^= (uint8_t)(*s++);
        h *= 16777619u;
    }
    return h;
}

static inline int psx_ram8_streq(const char *a, const char *b) {
    while (*a && *b) {
        if (*a != *b) return 0;
        a++; b++;
    }
    return *a == *b;
}

static inline void psx_ram8_word_copy(void *dst, const void *src, uint32_t nbytes) {
    uint32_t *d = (uint32_t *)dst;
    const uint32_t *s = (const uint32_t *)src;
    uint32_t n = nbytes >> 2;
    while (n >= 4u) {
        uint32_t a = s[0], b = s[1], c = s[2], e = s[3];
        d[0] = a; d[1] = b; d[2] = c; d[3] = e;
        s += 4; d += 4; n -= 4u;
    }
    while (n--) {
        *d++ = *s++;
    }
}

static inline void psx_ram8_cache_init(PsxRam8Cache *c, uint32_t arena_start, uint32_t arena_end,
                                       uint32_t dir_va, uint32_t max_entries) {
    c->arena_start = arena_start;
    c->arena_end   = arena_end;
    c->cursor      = arena_start;
    c->dir         = (PsxRam8CacheEntry *)dir_va;
    c->max_entries = max_entries;
    c->count       = 0;
    c->hits        = 0;
    c->misses      = 0;
}

/* Lookup path in cache; on hit copies into lower-2MB `dest` and returns aligned byte size (>0). */
static inline uint32_t psx_ram8_cache_get(PsxRam8Cache *c, const char *path, void *dest) {
    uint32_t h = psx_ram8_fnv1a(path);
    for (uint32_t i = 0; i < c->count; i++) {
        if (c->dir[i].hash == h && psx_ram8_streq(c->dir[i].path, path)) {
            psx_ram8_word_copy(dest, (const void *)c->dir[i].data_va, c->dir[i].size);
            c->hits++;
            return c->dir[i].size;
        }
    }
    c->misses++;
    return 0;
}

/* Insert freshly CD-loaded buffer (`src` in lower 2 MB, `nbytes` 4-byte aligned) into 8 MB arena. */
static inline int psx_ram8_cache_put(PsxRam8Cache *c, const char *path, const void *src, uint32_t nbytes) {
    uint32_t sz = (nbytes + 3u) & ~3u;
    if (sz == 0u || c->count >= c->max_entries || (c->cursor + sz) > c->arena_end) {
        return 0;
    }
    uint32_t dst_va = c->cursor;
    psx_ram8_word_copy((void *)dst_va, src, sz);
    PsxRam8CacheEntry *e = &c->dir[c->count++];
    e->hash    = psx_ram8_fnv1a(path);
    e->size    = sz;
    e->data_va = dst_va;
    uint32_t j = 0;
    while (j < 51u && path[j]) {
        e->path[j] = path[j];
        j++;
    }
    e->path[j] = '\0';
    c->cursor = dst_va + sz;
    return 1;
}

#endif /* PEPA_PSX_RAM8_CACHE_H */
