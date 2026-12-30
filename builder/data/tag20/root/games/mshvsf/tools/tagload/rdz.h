/* compressed stock files (rdz.c; mktag.py fills rz_dir, tools/tagload/lzb.py makes the copies) */
#ifndef RDZ_H
#define RDZ_H
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

struct rzent {
    u32 msf, size;          /* the copy on the disc: BCD MSF, bytes (whole sectors) */
    u32 soff, dlen;         /* stream start in the copy, bytes it decodes to (the rest of the copy is raw) */
    u32 guard;              /* longest sequence of the stream (bytes): decode only that far behind the arrived data */
};
#define RZN 15
#define RZ_MAGIC 0x315a4452u                    /* 'RDZ1' */
struct rzdir { u32 magic, n; struct rzent e[RZN]; };
extern struct rzdir rz_dir;

u8 *rz_where(int idx, u8 *dst, const struct rzent **pe);
u32 rz_rsize(int idx);
void rz_read(const struct rzent *e, u8 *F, u8 *dst, u32 *store);
void rz_from(const struct rzent *e, const u8 *src, u8 *dst, u32 R);
int rdz(int idx, u8 *dst);
#endif
