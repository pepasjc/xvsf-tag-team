/* XvSF 2 MB load time (--rdz, docs/LOADTIME.md section 12): compressed copies of the files a battle load reads.
 * Included by snddir.c (-DRDZ): the code and its directory live in the sound directory, which the battle loader reads
 * (snd_list, sndres.S) before every file that has a copy.
 *
 * A file has a copy when byte 3 of its file-table entry (game table 0x8003d91c, or a fake entry in the tag loader's
 * directory sector) is k != 0 (stock: 0; the CD position is bytes 0..2).  The game loader LOADFILE 0x8002de3c calls the
 * trampoline (tools/rdzpatch.py, 15 words in a dead range of the tag loader's chunk c) instead of its read 0x8002dd40;
 * the trampoline jumps here when k != 0 and the directory's head and tail words are intact, else it reads the raw file
 * with 0x8002dd40 (the entry's CD position: the stock file or our raw copy).
 *
 * rdz() checks the whole directory again (the word sum sndres.S checked when it was read) and that the read does not
 * land on the directory; else it marks the directory dead (the trampoline then never comes here again until the next
 * battle load reads it) and reads the raw file.  Otherwise it reads copy k so that it ENDS where the stock read of the
 * raw file ends (the raw size rounded up to whole sectors) and decodes it forwards to dst IN PLACE while the sectors
 * arrive - the MSHvSF 1.2 design (games/mshvsf/tools/tagload/rdz.c; lzb.py proves for every copy that the output never
 * passes the input still to be read, and gives the longest sequence, guard: a sequence is decoded only when that many
 * bytes after it are in memory).  The libcd calls are the stock loop's (0x8002dd40): XA stop, Setloc, CdRead mode 0x80;
 * a failed command or read starts over (decoding too: the re-read input is the disc's again), and so does a read that
 * libcd started again by itself (GitHub #24: a sector with another header than the expected one, or a second without a
 * sector; CdReadSync only shows a count that went up): the first sectors come again, over output that is already decoded
 * there, so the rest of that read is no use.  dst then holds exactly
 * the bytes of the stock read; the return value is the stock one (the entry's size). */

struct rzent {
    u32 msf;                /* the copy: BCD MSF (byte 3 = 0, used as the CdlLOC) */
    u32 len;                /* its sectors << 24 | bytes the stream decodes to (the rest of the copy is raw) */
    u16 soff, guard;        /* stream start in the copy; longest sequence of the stream (bytes) */
};
#define RZSIZE(e)   ((e)->len >> 24 << 11)
#define RZDLEN(e)   ((e)->len & 0xffffff)
#ifndef RZN
#define RZN 48
#endif
#define RZ_MAGIC 0x315a5258u                    /* 'XRZ1' */
#ifdef VSPRE
/* --vspre: AKE.PAC / SP_EFF2 / SP_EFF0 / SP_EFF1 (XVM1, stock RLE) have a copy after every stage's VS file (sk[j] =
 * their k, smsf[j][stage] = the copy next to that stage: a short seek after the VS file, and one region with the stage
 * block for the VS-screen reader) */
#define NST 11
#define NSK 5
struct rzdir { u32 magic, n; struct rzent e[RZN]; u8 sk[8]; u32 smsf[NSK][NST]; u32 tail; };
#else
struct rzdir { u32 magic, n; struct rzent e[RZN]; u32 tail; };
#endif
struct rzdir rz_dir __attribute__((section(".data"))) = { RZ_MAGIC, 0 };    /* filled by tools/rdzpatch.py */

#define XASTOP     ((void (*)(void))0x8004f1c8u)
#define RAWREAD    ((int (*)(int, u8 *))0x8002dd40u)
#define CDCONTROL  ((int (*)(int, void *, u8 *))0x800128f0u)
#define CDSYNC     ((int (*)(int, u8 *))0x80012880u)
#define CDREAD     ((int (*)(int, void *, int))0x800156a0u)
#define CDREADSYNC ((int (*)(int, u8 *))0x800157a4u)
#define CDREADYCB  ((void *(*)(void *))0x800128d8u)
#define CDCONTROLF ((int (*)(int, void *))0x80012a28u)

#include "lz4dec.h"
#ifndef VHPACK
static u32 wsum(const u32 *p, u32 n)
{
    u32 s = 0;
    while (n--) s += *p++;
    return s;
}
#endif

static void rz_read(const struct rzent *e, const u32 *msf, u8 *F, u8 *dst)
{
    u32 n = e->len >> 24;
    u8 res[8];
    u8 *oe = dst + RZDLEN(e), *end = F + (n << 11);
    for (;;) {
        const u8 *ip;
        u8 *op;
        int r, was = n;
        XASTOP();
        if (!CDCONTROL(2, (void *)msf, res)) continue;
        CDSYNC(0, res);
        if (!CDREAD(n, F, 0x80)) continue;
        ip = F + e->soff; op = dst;
        do {
            const u8 *av;
            r = CDREADSYNC(1, res);
            if (r < 0 || r > was) break;
            was = r;
            av = r ? F + ((n - r - (r < (int)n)) << 11) : end;     /* sectors surely in memory (one held back) */
            rz_decode(&ip, &op, r ? av - e->guard : end, oe);
        } while (r > 0);
        if (r == 0) return;
        CDREADYCB(0); CDCONTROLF(9, 0);         /* libcd's CdReadBreak (the tag loader is in its place): else the next CdRead
                                                   would take this one's callback for the game's and leave it installed */
    }
}

/* the whole directory as sndres.S checked it at the read: word 1 = sum of nwords words from word 2 on */
static int dir_ok(void)
{
    const u32 *p = (const u32 *)DIRBUF;
    return p[0] == MAGIC && p[2] < DIRSIZE / 4 - 1 && wsum(p + 2, p[2]) == p[1] && rz_dir.magic == RZ_MAGIC;
}

#ifdef VSPRE
/* --vspre (tools/jingle/xvjg.c JG_PRE, docs/LOADTIME.md 12): the VS screen's reader (tools/ap8/vsbg.h) fetched the sound
 * directory to DIRBUF and copies of this battle's first files to the free top of RAM; vsp.p[0 .. cur-1] are complete,
 * msf byte 3 = the file's k, sum = the reader's word sum.  Such a copy is decoded from RAM (after its sum is checked). */
#define VSP         ((struct vsp *)VSPADDR)
#define CDREADYCB   ((void *(*)(void *))0x800128d8u)
#define CDCONTROLB  ((int (*)(int, u8 *, u8 *))0x80012b54u)
#define VSYNC       ((int (*)(int))0x80011960u)
#define NPF         20
#define VS_PRE2MB                                   /* (the reader's table as tools/jingle/xvjg.c JG_PRE has it) */
#include "vsbg.h"

/* k: the copy to decode, or >= 0xfd: a raw file (0xfe the tag loader's directory sector, 0xfd SP_SOxx) whose table
 * entry has the CD position fmsf, copied */
static int rz_staged(u32 k, u8 *dst, u32 R, u32 fmsf)
{
    struct vsp *v = VSP;
    int i;
    while (!SPUWAIT(0)) ;                           /* the VS screen's last upload: untested, its event would end the wait for */
                                                    /* the next transfer at once, and so on through the whole battle */
    if (v->magic != VS_MAGIC || (u32)(VSYNC(-1) - v->t0) > 900 || v->cur > NPF) return 0;     /* not this VS screen's */
    if (v->st == VS_READ || v->st == VS_QUIET || v->st == VS_DONE) {        /* the last file came in the fade */
        for (i = VSYNC(-1); v->st == VS_READ && VSYNC(-1) - i < 40; ) ;
        i = v->st;
        v->st = VS_END; CDREADYCB(v->cbold); CDCONTROLB(9, 0, 0);
        if (i == VS_DONE && v->cur >= 0 && !v->ring) { v->p[v->cur].sum = v->acc; v->cur++; }
    }
    for (i = 0; i < v->cur; i++) {
        struct pf *q = &v->p[i];
        u32 n;
        if (q->msf >> 24 != k || !q->size || (k >= 0xfd && (q->msf & 0xffffff) != fmsf)) continue;
        if (q->addr < (u32)dst + R && q->addr + q->size > (u32)dst      /* would decode over itself (but not where the */
            && (k >= 0xfd || q->addr != (u32)dst + R - q->size)) return 0;      /* read would put it: lzb.py's proof) */
        n = q->size >> 2;
        q->size = 0;                                /* used (or bad): once */
        if (wsum((const u32 *)q->addr, n) != q->sum) return 0;
        XASTOP();
        if (k >= 0xfd) {
            const u32 *a = (const u32 *)q->addr;
            u8 *d = dst;                            /* (dst: any alignment) */
            for (n = R >> 2; n--; d += 4) ((uw *)d)->v = *a++;
        } else {
            const struct rzent *e = &rz_dir.e[k - 1];
            const u8 *ip = (const u8 *)q->addr + e->soff;
            u8 *op = dst;
            u32 j;
            rz_decode(&ip, &op, (const u8 *)q->addr + RZSIZE(e), dst + RZDLEN(e));
            for (j = RZDLEN(e); j < R; j++) dst[j] = ((const u8 *)q->addr)[RZSIZE(e) - R + j];
        }
        return 1;
    }
    return 0;
}
#endif

#ifdef UNIT
/* a bank's VB file at msf: the bytes of it (from the front, whole sectors) the VS screen's reader put into sound RAM at at */
static u32 rz_vb(u32 msf, u32 at, int use)
{
    struct vsp *v = VSP;
    int i;
    if (v->magic != VS_MAGIC || (u32)(VSYNC(-1) - v->t0) > 900 || v->cur > NPF) return 0;
    for (i = 0; i < v->cur; i++) {
        struct pf *q = &v->p[i];
        u32 n = q->size;
        if (q->msf != ((msf & 0xffffffu) | 0xfb000000u) || q->addr != at) continue;
        if (use) q->size = 0;
        return n;
    }
    return 0;
}
#endif

int rdz(int idx, u8 *dst)
{
    const u8 *fe = (const u8 *)0x8003d91cu + idx * 8;
    u32 k = fe[3], size = *(const u32 *)(fe + 4), R = (size + 2047) & ~2047u;
    const struct rzent *e;
    const u32 *msf;
#ifdef VSPRE
    int j;
    if (k == 0xff)                                  /* the sound directory itself: already here when the VS screen read it */
        return dir_ok() && dst == (u8 *)DIRBUF ? (int)size : RAWREAD(idx, dst);
    if (k >= 0xfd)                                  /* the tag loader's directory sector / SP_SOxx: a raw copy */
        return dir_ok() && rz_staged(k, dst, R, fe[0] | fe[1] << 8 | fe[2] << 16) ? (int)size : RAWREAD(idx, dst);
#endif
    if (!dir_ok() || k > rz_dir.n || ((u32)dst < DIRBUF + DIRMAIN && (u32)dst + R > DIRBUF)) {
        *(volatile u32 *)DIRBUF = 0;                /* dead until the next battle load reads the directory again */
        return RAWREAD(idx, dst);
    }
    e = &rz_dir.e[k - 1];
    msf = &e->msf;
#ifdef VSPRE
    if (rz_staged(k, dst, R, 0)) return size;
    for (j = 0; j < NSK; j++)                       /* effects files: the copy next to this battle's stage */
        if (k == rz_dir.sk[j] && *(volatile u8 *)0x80042781u < NST) msf = &rz_dir.smsf[j][*(volatile u8 *)0x80042781u];
#endif
    rz_read(e, msf, dst + R - RZSIZE(e), dst);
    return size;
}
