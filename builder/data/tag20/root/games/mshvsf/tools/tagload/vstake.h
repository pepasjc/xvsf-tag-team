/* 2 MB --vspre (tools/jingle/mshjg.c JG_PRE, docs/LOADTIME.md 12): the VS screen's reader (tools/ap8/vsbg.h) fetched files
 * to free RAM; vsp.p[0 .. cur-1] are complete (msf = the file's own position, sum = the reader's word sum).  -> where the
 * file at msf is, 0: not there, or its RAM has been used since.  Once per file.  (An older VS screen's file that is still
 * there is as good.) */
#define VSP         ((struct vsp *)VSPADDR)
#define VSYNC(x)    (*(volatile int *)0x8001e364u)
#define CDREADYCB   ((void *(*)(void *))0x80014b20u)
#define CDCONTROLB  ((int (*)(int, u8 *, u8 *))0x80014da4u)
#define CDCONTROLF  ((int (*)(int, u8 *, u8 *))0x80014c70u)
#define NPF         16
#define VS_PRE2MB
#include "vsbg.h"
u8 *vs_take(u32 msf)
{
    struct vsp *v = VSP;
    struct pf *q;
    int i = 1 << 22;                            /* (over a second) */
    __asm__ ("" : "+r" (v));                    /* (one base register) */
    if (v->magic != VS_MAGIC) return 0;
    while (v->st != VS_END)                     /* the last file comes in the fade: the reader's callback ends it */
        if (!--i) { v->st = VS_END; CDREADYCB(v->cbold); }
    for (q = v->p, i = v->cur; --i >= 0; q++)
        if (q->msf == msf && q->size) {
            const u32 *w = (const u32 *)q->addr;
            u32 s = q->sum, n = R(q->size);     /* (whole sectors) */
            q->size = 0;
            do s -= *w++; while (n -= 4);
            return s ? 0 : (u8 *)q->addr;
        }
    return 0;
}
