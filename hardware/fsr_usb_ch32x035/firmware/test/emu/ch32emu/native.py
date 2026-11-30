# SPDX-License-Identifier: MIT
"""Exact instruction counting for Unicorn.

The emulator's notion of time is "instructions executed x HCLK period".  To make
every peripheral read (e.g. the SysTick counter) see the exact current time,
and to be able to stop the CPU right after the instruction that changed an
interrupt or timer, we need the number of instructions executed so far in the
current run.  Unicorn does not expose it, so a tiny C code hook does the
counting: it is called before every instruction, counts it, and stops the
emulation when the budget is used up or when Python asked for a stop.

The C file is compiled on first use with the host C compiler ($CC or cc) into
a cache directory ($CH32EMU_CACHE, default ~/.cache/ch32emu).  There is no
fallback: without exact counts an interrupt raised by a register write could
only be taken at the end of a run, and stopping Unicorn from inside an MMIO
callback re-executes the store, so the emulator refuses to run instead.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile

C_SOURCE = r"""
#include <stdint.h>
typedef int (*stop_fn)(void *uc);
struct ctr {
    uint64_t count;     /* instructions started in this run (= executed when the run ends) */
    uint64_t limit;     /* stop before executing instruction number limit+1 */
    stop_fn  stop;      /* uc_emu_stop */
    uint32_t stop_req;  /* set from Python: stop before the next instruction */
    uint32_t stopped;
};
void ch32emu_insn_cb(void *uc, uint64_t address, uint32_t size, void *user_data) {
    struct ctr *c = (struct ctr *)user_data;
    (void)address; (void)size;
    if (c->stopped) return;
    if (c->count >= c->limit || c->stop_req) { c->stopped = 1; c->stop(uc); return; }
    c->count++;
}
"""


class Counter(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint64), ("limit", ctypes.c_uint64), ("stop", ctypes.c_void_p),
                ("stop_req", ctypes.c_uint32), ("stopped", ctypes.c_uint32)]


def cache_dir() -> str:
    d = os.environ.get("CH32EMU_CACHE")
    if not d:
        d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "ch32emu")
    os.makedirs(d, exist_ok=True)
    return d


def load_counter_lib() -> ctypes.CDLL:
    """Compile (once) and load the counting hook."""
    tag = hashlib.sha256((C_SOURCE + sys.platform).encode()).hexdigest()[:12]
    so = os.path.join(cache_dir(), f"insncount-{tag}.so")
    if not os.path.exists(so):
        cc = os.environ.get("CC", "cc")
        with tempfile.TemporaryDirectory(dir=cache_dir()) as tmp:
            src = os.path.join(tmp, "insncount.c")
            out = os.path.join(tmp, "insncount.so")
            with open(src, "w") as f:
                f.write(C_SOURCE)
            try:
                subprocess.run([cc, "-O2", "-shared", "-fPIC", "-o", out, src], check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except (OSError, subprocess.CalledProcessError) as e:
                err = getattr(e, "stderr", b"") or b""
                raise RuntimeError(f"ch32emu needs a C compiler ({cc}, or set $CC) to build its "
                                   f"instruction counter: {e} {err.decode(errors='replace')}") from e
            os.replace(out, so)
    return ctypes.CDLL(so)
