/*
 * Minimal, allocation-free snprintf subset used for every reply line, so the firmware and the
 * host build format text identically without depending on a libc printf.
 *
 * Supported: %% %c %s %.<n>s %d %i %u %x %X, flags '0' and '-', a field width, and the 'l'
 * length modifier (long / unsigned long). Anything else is copied literally.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_FMT_H
#define FSR_FMT_H

#include <stdarg.h>
#include <stddef.h>

// Like vsnprintf: always NUL-terminates (if n > 0), returns the length that the full output
// would have had.
int fsr_vsnprintf(char *buf, size_t n, const char *fmt, va_list ap) __attribute__((format(printf, 3, 0)));
int fsr_snprintf(char *buf, size_t n, const char *fmt, ...) __attribute__((format(printf, 3, 4)));

#endif
