# SPDX-License-Identifier: MIT
"""Peripheral base class: byte-addressed register access on top of 32-bit registers."""
from __future__ import annotations


def bits(v: int, lo: int, n: int = 1) -> int:
    return (v >> lo) & ((1 << n) - 1)


class Peripheral:
    """A memory-mapped block.

    The bus dispatcher calls read(off, size) / write(off, size, value) with the
    byte offset inside the block and an access size of 1, 2 or 4.  By default
    they are mapped onto 32-bit registers handled by read32(off) and
    write32(off, value, mask), where `mask` marks the bytes really written (so a
    16-bit write to a W1C register does not clear flags in the other half).
    """

    name = "periph"
    size = 0x400
    clock = None  # (rcc register offset, bit) of the clock enable, for warnings

    def __init__(self, machine, base: int):
        self.m = machine
        self.base = base
        self.regs: dict[int, int] = {}
        self.reset()

    # -- lifecycle
    def reset(self):
        self.regs = {}

    # -- bus access
    def read(self, off: int, size: int) -> int:
        a = off & ~3
        sh = (off & 3) * 8
        return (self.read32(a) >> sh) & ((1 << (8 * size)) - 1)

    def write(self, off: int, size: int, value: int):
        a = off & ~3
        sh = (off & 3) * 8
        mask = (((1 << (8 * size)) - 1) << sh) & 0xFFFFFFFF
        self.write32(a, (value << sh) & mask, mask)

    def read32(self, off: int) -> int:
        return self.regs.get(off, 0)

    def write32(self, off: int, value: int, mask: int):
        old = self.regs.get(off, 0)
        self.regs[off] = (old & ~mask) | (value & mask)

    # -- helpers
    @staticmethod
    def merge(old: int, value: int, mask: int) -> int:
        return (old & ~mask) | (value & mask)

    def irq(self, n: int, level: bool):
        self.m.pfic.set_line(n, level)


class StubPeripheral(Peripheral):
    """Plain register storage; warns once per register so unmodelled use is visible."""

    def __init__(self, machine, base, name, size=0x400, resets=None):
        self.name = name
        self.size = size
        self._resets = resets or {}
        self._seen: set[int] = set()
        super().__init__(machine, base)

    def reset(self):
        self.regs = dict(self._resets)

    def _note(self, off, what):
        if off not in self._seen:
            self._seen.add(off)
            self.m.warn(f"{self.name}: {what} at +{off:#05x} ({self.base + off:#010x}) - not modelled, plain storage")

    def read32(self, off):
        self._note(off, "read")
        return self.regs.get(off, 0)

    def write32(self, off, value, mask):
        self._note(off, "write")
        super().write32(off, value, mask)
