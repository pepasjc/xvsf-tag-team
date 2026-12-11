typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
#include "s8.h"
#define O(f) __builtin_offsetof(struct s8st, f)
char o_magic[O(magic) + 1], o_vspu[O(vspu) + 1], o_commsf[O(commsf) + 1], o_comn[O(comn) + 1], o_comsum[O(comsum) + 1], o_size[sizeof(struct s8st)];
