/*
 * See fsr_fmt.h.
 *
 * SPDX-License-Identifier: MIT
 */
#include "fsr_fmt.h"

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    char *buf;
    size_t cap; // usable bytes (n - 1)
    size_t len; // bytes the full output needs
} out_t;

static void put(out_t *o, char c) {
    if (o->len < o->cap) o->buf[o->len] = c;
    o->len++;
}

static void put_padded(out_t *o, const char *s, size_t slen, unsigned width, bool left, char pad) {
    size_t fill = width > slen ? width - slen : 0;
    if (!left) {
        while (fill--) put(o, pad);
    }
    for (size_t i = 0; i < slen; i++) put(o, s[i]);
    if (left) {
        while (fill--) put(o, ' ');
    }
}

static void put_number(out_t *o, unsigned long v, bool neg, unsigned base, bool upper, unsigned width, bool left,
                       bool zero) {
    char tmp[24];
    size_t n = 0;
    const char *digits = upper ? "0123456789ABCDEF" : "0123456789abcdef";
    do {
        tmp[n++] = digits[v % base];
        v /= base;
    } while (v);
    if (zero && !left) {
        // sign first, then zero padding
        if (neg) {
            put(o, '-');
            if (width) width--;
        }
        while (width > n) {
            put(o, '0');
            width--;
        }
        while (n) put(o, tmp[--n]);
        return;
    }
    if (neg) tmp[n++] = '-';
    char rev[24];
    for (size_t i = 0; i < n; i++) rev[i] = tmp[n - 1 - i];
    put_padded(o, rev, n, width, left, ' ');
}

int fsr_vsnprintf(char *buf, size_t n, const char *fmt, va_list ap) {
    out_t o = {buf, n ? n - 1 : 0, 0};
    for (const char *p = fmt; *p; p++) {
        if (*p != '%') {
            put(&o, *p);
            continue;
        }
        const char *start = p++;
        bool left = false, zero = false, is_long = false;
        unsigned width = 0;
        int prec = -1;
        for (;; p++) {
            if (*p == '-') left = true;
            else if (*p == '0') zero = true;
            else break;
        }
        while (*p >= '0' && *p <= '9') width = width * 10u + (unsigned) (*p++ - '0');
        if (*p == '.') {
            p++;
            prec = 0;
            while (*p >= '0' && *p <= '9') prec = prec * 10 + (*p++ - '0');
        }
        if (*p == 'l') {
            is_long = true;
            p++;
        }
        switch (*p) {
        case '%':
            put(&o, '%');
            break;
        case 'c': {
            char c = (char) va_arg(ap, int);
            put_padded(&o, &c, 1, width, left, ' ');
            break;
        }
        case 's': {
            const char *s = va_arg(ap, const char *);
            if (!s) s = "(null)";
            size_t sl = 0;
            while (s[sl] && (prec < 0 || sl < (size_t) prec)) sl++;
            put_padded(&o, s, sl, width, left, ' ');
            break;
        }
        case 'd':
        case 'i': {
            long v = is_long ? va_arg(ap, long) : (long) va_arg(ap, int);
            unsigned long u = v < 0 ? (unsigned long) 0 - (unsigned long) v : (unsigned long) v;
            put_number(&o, u, v < 0, 10, false, width, left, zero);
            break;
        }
        case 'u':
        case 'x':
        case 'X': {
            unsigned long v = is_long ? va_arg(ap, unsigned long) : (unsigned long) va_arg(ap, unsigned int);
            put_number(&o, v, false, *p == 'u' ? 10u : 16u, *p == 'X', width, left, zero);
            break;
        }
        default: // unknown conversion (or a lone '%' at the end): copy it literally
            for (const char *q = start; q <= p && *q; q++) put(&o, *q);
            if (!*p) p--; // keep the outer loop from running past the terminator
            break;
        }
    }
    if (n) buf[o.len < o.cap ? o.len : o.cap] = '\0';
    return (int) o.len;
}

int fsr_snprintf(char *buf, size_t n, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int r = fsr_vsnprintf(buf, n, fmt, ap);
    va_end(ap);
    return r;
}
