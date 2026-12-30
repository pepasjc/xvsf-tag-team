/* Shared header of pepa's C kernels (pepa/ck/<lib>.c).  Each library is one C file, no libc, built twice by
 * pepa.core.ckernels: gcc -> a shared library for CPython (ctypes), clang --target=wasm32 -> <lib>.wasm for pages
 * (Pyodide).  Scratch memory always comes from the caller, so the WebAssembly module needs no allocator. */
#ifndef PEPA_CK_H
#define PEPA_CK_H
#include <stdint.h>
typedef int32_t i32; typedef uint32_t u32; typedef uint8_t u8; typedef int64_t i64; typedef uint64_t u64;

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#elif defined(__wasm__)
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT __attribute__((visibility("default")))
#endif

/* scratch carved out of a caller-supplied byte buffer, 8-byte aligned */
static inline void *ck_carve(u8 **w, i64 bytes) { void *p = *w; *w += (bytes + 7) & ~(i64)7; return p; }

#endif
