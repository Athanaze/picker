# SPDX-License-Identifier: MIT
"""Minimal ELF32 little-endian RISC-V reader (no third-party dependency).

Only what the emulator needs: loadable segments (to build the flash image),
executable address ranges (to place instruction hooks) and the symbol table
(to print readable addresses in fault reports and traces).
"""
from __future__ import annotations

import bisect
import struct
from dataclasses import dataclass

PT_LOAD = 1
PF_X = 1
SHT_SYMTAB = 2
SHF_ALLOC = 2
SHF_EXECINSTR = 4
EM_RISCV = 243


@dataclass
class Segment:
    vaddr: int
    paddr: int
    data: bytes  # file contents (p_filesz bytes)
    memsz: int
    flags: int


@dataclass
class Section:
    name: str
    addr: int
    size: int
    flags: int
    type: int


class ElfFile:
    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            raw = f.read()
        if raw[:4] != b"\x7fELF" or raw[4] != 1 or raw[5] != 1:
            raise ValueError(f"{path}: not a 32-bit little-endian ELF file")
        (_, e_type, e_machine, _, e_entry, e_phoff, e_shoff, _, _, e_phentsize, e_phnum,
         e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from("<16sHHIIIIIHHHHHH", raw, 0)
        if e_machine != EM_RISCV:
            raise ValueError(f"{path}: not a RISC-V ELF (e_machine={e_machine})")
        self.entry = e_entry
        self.segments: list[Segment] = []
        for i in range(e_phnum):
            p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, _ = struct.unpack_from(
                "<IIIIIIII", raw, e_phoff + i * e_phentsize)
            if p_type == PT_LOAD:
                self.segments.append(Segment(p_vaddr, p_paddr, raw[p_offset:p_offset + p_filesz],
                                             p_memsz, p_flags))
        self.sections: list[Section] = []
        shdrs = [struct.unpack_from("<IIIIIIIIII", raw, e_shoff + i * e_shentsize) for i in range(e_shnum)]
        if shdrs and e_shstrndx < len(shdrs):
            stroff = shdrs[e_shstrndx][4]
        else:
            stroff = 0

        def cstr(off: int) -> str:
            end = raw.index(b"\0", off)
            return raw[off:end].decode("utf-8", "replace")

        syms: list[tuple[int, int, str]] = []
        for sh in shdrs:
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, _, _, sh_entsize = sh
            self.sections.append(Section(cstr(stroff + sh_name) if stroff else "", sh_addr, sh_size,
                                         sh_flags, sh_type))
            if sh_type == SHT_SYMTAB and sh_entsize:
                symstr = shdrs[sh_link][4]
                for j in range(sh_size // sh_entsize):
                    st_name, st_value, st_size, st_info, _, st_shndx = struct.unpack_from(
                        "<IIIBBH", raw, sh_offset + j * sh_entsize)
                    st_type = st_info & 0xF
                    if st_name and st_type in (0, 1, 2) and st_shndx != 0:  # NOTYPE, OBJECT, FUNC
                        name = cstr(symstr + st_name)
                        if name.startswith("$") or name.startswith(".L"):
                            continue
                        syms.append((st_value, st_size, name))
        syms.sort()
        self._sym_addrs = [s[0] for s in syms]
        self._syms = syms
        self._by_name = {s[2]: s[0] for s in syms}

    def exec_ranges(self) -> list[tuple[int, int]]:
        """(start, end) of allocated executable sections (by virtual address)."""
        out = [(s.addr, s.addr + s.size) for s in self.sections
               if (s.flags & SHF_EXECINSTR) and (s.flags & SHF_ALLOC) and s.size]
        if not out:
            out = [(g.vaddr, g.vaddr + g.memsz) for g in self.segments if g.flags & PF_X]
        return out

    def symbol(self, name: str) -> int | None:
        return self._by_name.get(name)

    def symbolize(self, addr: int) -> str:
        i = bisect.bisect_right(self._sym_addrs, addr) - 1
        while i >= 0:
            a, size, name = self._syms[i]
            if addr == a or (size and a <= addr < a + size) or (not size and addr - a < 0x400):
                return f"{name}+0x{addr - a:x}" if addr != a else name
            if size and addr >= a + size:
                break
            i -= 1
        return f"0x{addr:08x}"
