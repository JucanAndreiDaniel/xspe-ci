// SPDX-License-Identifier: GPL-3.0-or-later
// a freestanding program with many blocks of many kinds: hashes, sorts, a small interpreter, floats, 64-bit sums, calls through pointers.
// Its results lie at `out`, and it ends in a loop on itself.
typedef unsigned int u32; typedef unsigned char u8; typedef unsigned short u16; typedef unsigned long long u64;
volatile u32 out[32]; static u32 a[2048]; static u8 b[4096]; static float f[256];
void *memset(void *d, int c, unsigned long n) { u8 *p = d; while (n--) *p++ = c; return d; }
void *memcpy(void *d, const void *s, unsigned long n) { u8 *p = d; const u8 *q = s; while (n--) *p++ = *q++; return d; }
#define NI __attribute__((noinline))
static u32 seed = 12345;
NI u32 rnd(void) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed; }
NI u32 crc(const u8 *p, u32 n) { u32 c = ~0u; while (n--) { c ^= *p++; for (int k = 0; k < 8; k++) c = c >> 1 ^ (0xEDB88320u & -(c & 1)); } return ~c; }
NI void quick(u32 *v, int l, int r) { int i = l, j = r; u32 m = v[(l + r) / 2]; while (i <= j) { while (v[i] < m) i++; while (v[j] > m) j--; if (i <= j) { u32 t = v[i]; v[i++] = v[j]; v[j--] = t; } } if (l < j) quick(v, l, j); if (i < r) quick(v, i, r); }
#define R(x, n) ((x) << (n) | (x) >> (32 - (n)))
NI void chacha(u32 *o, u32 k) { u32 x[16]; int i; for (i = 0; i < 16; i++) x[i] = k * (i + 1) ^ 0x61707865u; for (i = 0; i < 16; i++) o[i] = x[i];
#define Q(a, b, c, d) x[a] += x[b]; x[d] = R(x[d] ^ x[a], 16); x[c] += x[d]; x[b] = R(x[b] ^ x[c], 12); x[a] += x[b]; x[d] = R(x[d] ^ x[a], 8); x[c] += x[d]; x[b] = R(x[b] ^ x[c], 7);
 for (i = 0; i < 10; i++) { Q(0, 4, 8, 12) Q(1, 5, 9, 13) Q(2, 6, 10, 14) Q(3, 7, 11, 15) Q(0, 5, 10, 15) Q(1, 6, 11, 12) Q(2, 7, 8, 13) Q(3, 4, 9, 14) } for (i = 0; i < 16; i++) o[i] += x[i]; }
NI u32 machine(const u8 *p, u32 n) { u32 r[8] = { 1, 2, 3, 4, 5, 6, 7, 8 }, pc = 0, k; for (k = 0; k < n; k++) { u8 o = p[pc++ & 4095]; u32 d = o >> 3 & 7, s = p[pc & 4095] & 7;
 switch (o & 15) { case 0: r[d] += r[s]; break; case 1: r[d] -= r[s]; break; case 2: r[d] ^= r[s]; break; case 3: r[d] = r[d] * 33 + r[s]; break; case 4: r[d] <<= s; break; case 5: r[d] >>= s; break; case 6: r[d] = (int)r[d] >> s; break;
 case 7: if (r[d] & 1) pc += s; break; case 8: r[d] = r[s] < r[d]; break; case 9: r[d] = (int)r[s] < (int)r[d]; break; case 10: r[d] /= r[s] | 1; break; case 11: r[d] %= r[s] | 1; break; case 12: a[r[s] & 2047] = r[d]; break; case 13: r[d] = a[r[s] & 2047]; break;
 case 14: b[r[s] & 4095] = (u8)r[d]; break; default: r[d] = ((u16 *)b)[r[s] & 2047]; } } return r[0] ^ r[3] ^ r[7]; }
NI u32 floats(void) { float s = 0; int i, j; for (i = 0; i < 256; i++) f[i] = (float)(int)(rnd() >> 12) * 0.001f; for (j = 0; j < 20; j++) for (i = 1; i < 255; i++) f[i] = (f[i - 1] + f[i] * 2.0f + f[i + 1]) * 0.25f; for (i = 0; i < 256; i++) if (f[i] > 10.0f) s += f[i] / (1.0f + f[i]); else s -= f[i]; return (u32)(int)(s * 100.0f); }
NI u64 wide(u64 x) { u64 s = 1; for (int i = 0; i < 64; i++) { s += x * (u64)(i + 1); s ^= s >> 23; s = s << 7 | s >> 57; if ((long long)s < 0) s += x; } return s; }
NI u32 op0(u32 x) { return x + 7; } NI u32 op1(u32 x) { return x ^ x >> 3; } NI u32 op2(u32 x) { return x * 9; } NI u32 op3(u32 x) { return -x; }
static u32 (*const ops[4])(u32) = { op0, op1, op2, op3 };
NI u32 calls(u32 n) { u32 x = 1; while (n--) x = ops[rnd() & 3](x); return x; }
NI u32 primes(u32 n) { u32 i, j, c = 0; memset(b, 1, n); for (i = 2; i < n; i++) if (b[i]) { c++; for (j = i * i; j < n; j += i) b[j] = 0; } return c; }
void work(void) { u32 i, round; for (round = 0; round < 40; round++) { for (i = 0; i < 2048; i++) a[i] = rnd(); for (i = 0; i < 4096; i++) b[i] = (u8)rnd();
 out[0] += crc(b, 4096); out[1] += machine(b, 20000); quick(a, 0, 2047); out[2] += crc((u8 *)a, 8192); for (i = 0; i < 64; i++) chacha(a + 16 * i, round + i); out[3] += crc((u8 *)a, 4096); out[4] += floats();
 { u64 w = wide(round * 0x123456789ull + 1); out[5] += (u32)w; out[6] += (u32)(w >> 32); } out[7] += calls(500); out[8] += primes(4000); } out[9] = 0x600D600D; for (;;) ; }
