/**
 * @file runtime_eabi.c
 * @brief Minimal freestanding memory & ARM EABI 64-bit divmod helpers for
 *        -nostdlib Cortex-M4F builds (clang + ld.lld / arm-none-eabi-gcc).
 *
 * ARM EABI RTABI §4.3.1 exact calling convention:
 *   __aeabi_uldivmod(r0:r1 = num, r2:r3 = den) -> r0:r1 = quot, r2:r3 = rem
 *   __aeabi_ldivmod (r0:r1 = num, r2:r3 = den) -> r0:r1 = quot, r2:r3 = rem
 */
#include <stddef.h>
#include <stdint.h>

void *memcpy(void *dst, const void *src, size_t n) {
    volatile uint8_t *d = (volatile uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    while (n-- > 0U) {
        *d++ = *s++;
    }
    return dst;
}

void *memset(void *dst, int c, size_t n) {
    volatile uint8_t *d = (volatile uint8_t *)dst;
    uint8_t b = (uint8_t)c;
    while (n-- > 0U) {
        *d++ = b;
    }
    return dst;
}

void *memmove(void *dst, const void *src, size_t n) {
    volatile uint8_t *d = (volatile uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    if ((uintptr_t)d < (uintptr_t)s) {
        while (n-- > 0U) {
            *d++ = *s++;
        }
    } else if ((uintptr_t)d > (uintptr_t)s) {
        d += n;
        s += n;
        while (n-- > 0U) {
            *--d = *--s;
        }
    }
    return dst;
}

void __aeabi_memcpy(void *dst, const void *src, size_t n)  { (void)memcpy(dst, src, n); }
void __aeabi_memcpy4(void *dst, const void *src, size_t n) { (void)memcpy(dst, src, n); }
void __aeabi_memcpy8(void *dst, const void *src, size_t n) { (void)memcpy(dst, src, n); }
void __aeabi_memmove(void *dst, const void *src, size_t n) { (void)memmove(dst, src, n); }
void __aeabi_memset(void *dst, size_t n, int c)            { (void)memset(dst, c, n); }
void __aeabi_memset4(void *dst, size_t n, int c)           { (void)memset(dst, c, n); }
void __aeabi_memclr(void *dst, size_t n)                   { (void)memset(dst, 0, n); }
void __aeabi_memclr4(void *dst, size_t n)                  { (void)memset(dst, 0, n); }
void __aeabi_memclr8(void *dst, size_t n)                  { (void)memset(dst, 0, n); }

__attribute__((used))
uint64_t __udivmoddi4(uint64_t num, uint64_t den, uint64_t *rem_out) {
    if (den == 0ULL) {
        if (rem_out != 0) *rem_out = 0ULL;
        return 0ULL;
    }
    uint64_t q = 0ULL;
    uint64_t r = 0ULL;
    for (int i = 63; i >= 0; --i) {
        r = (r << 1) | ((num >> (uint32_t)i) & 1ULL);
        if (r >= den) {
            r -= den;
            q |= (1ULL << (uint32_t)i);
        }
    }
    if (rem_out != 0) *rem_out = r;
    return q;
}

__attribute__((used))
int64_t __divmoddi4(int64_t num, int64_t den, int64_t *rem_out) {
    int qneg = ((num < 0) ^ (den < 0)) ? 1 : 0;
    int rneg = (num < 0) ? 1 : 0;
    uint64_t un = (num < 0) ? (uint64_t)(-(num + 1LL)) + 1ULL : (uint64_t)num;
    uint64_t ud = (den < 0) ? (uint64_t)(-(den + 1LL)) + 1ULL : (uint64_t)den;
    uint64_t urem = 0ULL;
    uint64_t uq = __udivmoddi4(un, ud, &urem);
    if (rem_out != 0) {
        *rem_out = rneg ? -(int64_t)urem : (int64_t)urem;
    }
    return qneg ? -(int64_t)uq : (int64_t)uq;
}

__attribute__((used))
uint64_t __udivdi3(uint64_t n, uint64_t d) {
    return __udivmoddi4(n, d, 0);
}

__attribute__((used))
int64_t __divdi3(int64_t n, int64_t d) {
    return __divmoddi4(n, d, 0);
}

/* Exact AAPCS-compliant naked wrappers returning quot in r0:r1 and rem in r2:r3 */
__attribute__((naked, used))
void __aeabi_uldivmod(void) {
    __asm volatile (
        "push {r4, lr}\n"
        "sub  sp, sp, #16\n"
        "add  r4, sp, #8\n"
        "str  r4, [sp, #0]\n"
        "bl   __udivmoddi4\n"
        "ldrd r2, r3, [sp, #8]\n"
        "add  sp, sp, #16\n"
        "pop  {r4, pc}\n"
    );
}

__attribute__((naked, used))
void __aeabi_ldivmod(void) {
    __asm volatile (
        "push {r4, lr}\n"
        "sub  sp, sp, #16\n"
        "add  r4, sp, #8\n"
        "str  r4, [sp, #0]\n"
        "bl   __divmoddi4\n"
        "ldrd r2, r3, [sp, #8]\n"
        "add  sp, sp, #16\n"
        "pop  {r4, pc}\n"
    );
}
