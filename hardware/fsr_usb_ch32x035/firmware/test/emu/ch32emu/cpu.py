# SPDX-License-Identifier: MIT
"""QingKe V4C core on top of Unicorn's RV32 (SiFive E31 model = RV32IMAC + U-mode).

What Unicorn/QEMU does natively: the RV32IMAC instruction set, standard CSRs
(mstatus, mepc, mcause, mscratch, ...), U/M privilege and `mret`.

What this module adds (the QingKe-specific parts, RM chapter 7):
  * vendor CSRs 0x800 (GINTENR, user-mode view of mstatus.MIE/MPIE as used by
    the WCH SDK's __enable_irq/__disable_irq), 0x804 INTSYSCR, 0xBC0 CORECFGR
    and any other non-standard CSR: QEMU raises "illegal instruction" for them,
    we decode the instruction in the interrupt hook and emulate it;
  * mtvec with MODE1:MODE0 = 11 (vector table of absolute addresses) - QEMU
    ignores that write, so every csr instruction touching mtvec is hooked;
  * interrupt/exception entry is done here (QEMU's own trap path is not used):
    mepc/mcause/mstatus update, switch to M-mode, optional HPE hardware stack
    (INTSYSCR.HWSTKEN), vector fetch;
  * `mret` is hooked to pop the HPE stack and the PFIC active state, then
    executed natively;
  * every csr instruction that can set mstatus.MIE (csrw/csrs/csrwi/csrsi on
    mstatus) is hooked: if an interrupt is waiting, the run ends right after
    that instruction, so the interrupt is taken before the next one, as on the
    chip (QEMU executes the instruction itself);
  * `wfi` is hooked: the core sleeps until an enabled interrupt is pending.
"""
from __future__ import annotations

import ctypes
import struct

from unicorn import (UC_ARCH_RISCV, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_FETCH_UNMAPPED,
                     UC_HOOK_MEM_READ_UNMAPPED, UC_HOOK_MEM_WRITE_UNMAPPED, UC_HOOK_MEM_WRITE_PROT,
                     UC_HOOK_MEM_FETCH_PROT, UC_MODE_RISCV32, Uc, UcError)
from unicorn import riscv_const as R

try:  # low-level binding, used to register the C counting hook
    from unicorn.unicorn_py3 import unicorn as _ucmod
    from unicorn.unicorn_py3.arch.types import uc_hook_h as _uc_hook_h
except Exception:  # pragma: no cover - other unicorn layouts
    _ucmod = None
    _uc_hook_h = None

from .native import Counter, load_counter_lib

X = [getattr(R, f"UC_RISCV_REG_X{i}") for i in range(32)]
PC = R.UC_RISCV_REG_PC
PRIV = R.UC_RISCV_REG_PRIV
MSTATUS = R.UC_RISCV_REG_MSTATUS
MEPC = R.UC_RISCV_REG_MEPC
MCAUSE = R.UC_RISCV_REG_MCAUSE
MTVAL = R.UC_RISCV_REG_MTVAL

MSTATUS_MIE = 1 << 3
MSTATUS_MPIE = 1 << 7
MSTATUS_MPP = 3 << 11

# caller-saved registers stacked by the QingKe HPE (ra, t0-t2, a0-a7, t3-t6)
HPE_REGS = [1, 5, 6, 7, 10, 11, 12, 13, 14, 15, 16, 17, 28, 29, 30, 31]

INSN_MRET = 0x30200073
INSN_WFI = 0x10500073
CSR_MSTATUS = 0x300
CSR_MTVEC = 0x305
CSR_GINTENR = 0x800
CSR_INTSYSCR = 0x804
CSR_CORECFGR = 0xBC0

# QingKe vector numbers of the fixed exceptions (RM Table 7-1)
VEC_HARDFAULT = 3
VEC_ECALL_M = 5
VEC_ECALL_U = 8
VEC_BREAKPOINT = 9

STD_CSRS = {0x300, 0x301, 0x304, 0x305, 0x340, 0x341, 0x342, 0x343, 0x344, 0x310, 0x306,
            0xF11, 0xF12, 0xF13, 0xF14, 0xB00, 0xB02, 0xB80, 0xB82, 0xC00, 0xC01, 0xC02,
            0xC80, 0xC81, 0xC82, 0x3A0, 0x3A1, 0x3A2, 0x3A3, 0x3B0, 0x3B1, 0x3B2, 0x3B3}


class CpuFault(Exception):
    """Raised (inside hooks) when the firmware does something the real chip would fault on."""


class Cpu:
    def __init__(self, machine):
        self.m = machine
        uc = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
        uc.ctl_set_cpu_model(R.UC_CPU_RISCV32_SIFIVE_E31)
        self.uc = uc
        self.ctr = Counter(0, 0, None, 0, 0)
        if _ucmod is None:
            raise RuntimeError("unsupported unicorn Python binding layout (needs unicorn 2.1.x)")
        self._lib = load_counter_lib()
        self._hooks = []
        self.ctr.stop = ctypes.cast(_ucmod.uclib.uc_emu_stop, ctypes.c_void_p).value
        self._ctr_hook = _uc_hook_h()
        err = _ucmod.uclib.uc_hook_add(
            uc._uch, ctypes.byref(self._ctr_hook), UC_HOOK_CODE,
            ctypes.cast(self._lib.ch32emu_insn_cb, ctypes.c_void_p),
            ctypes.cast(ctypes.byref(self.ctr), ctypes.c_void_p),
            ctypes.c_uint64(1), ctypes.c_uint64(0))
        if err:
            raise RuntimeError(f"cannot install the instruction counter hook (unicorn error {err})")
        uc.hook_add(UC_HOOK_INTR, self._on_intr)
        uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED | UC_HOOK_MEM_FETCH_UNMAPPED
                    | UC_HOOK_MEM_WRITE_PROT | UC_HOOK_MEM_FETCH_PROT, self._on_bad_mem)
        # QingKe state not held by QEMU
        self.mtvec = 0
        self.intsyscr = 0
        self.corecfgr = 0
        self.custom_csrs: dict[int, int] = {}
        self.hpe_stack: list[tuple[int, list[int] | None]] = []  # (vector, saved regs)
        self.sleeping = False
        self.pending_fault: str | None = None
        self._bad_mem = None
        self.running = False
        self._warned_csr: set[int] = set()
        # set by every hooked instruction that may set mstatus.MIE (mret, csr on mstatus, GINTENR);
        # the run loop uses it to detect MIE set by an instruction the hook scan missed
        self.mie_written = False

    # ------------------------------------------------------------------ setup
    def install_insn_hooks(self, ranges: list[tuple[int, int]], read_mem) -> int:
        """Hook every mret / wfi / csr-on-mtvec / MIE-setting csr-on-mstatus in the given code ranges.

        Scanning every halfword is safe: a hook only fires if the CPU really
        executes an instruction at that address, and then the bytes there *are*
        that instruction."""
        n = 0
        for start, end in ranges:
            data = read_mem(start, end - start)
            for off in range(0, len(data) - 3, 2):
                w = struct.unpack_from("<I", data, off)[0]
                if w & 3 != 3:
                    continue
                addr = start + off
                if w == INSN_MRET:
                    self._hooks.append(self.uc.hook_add(UC_HOOK_CODE, self._on_mret, begin=addr, end=addr))
                    n += 1
                elif w == INSN_WFI:
                    self._hooks.append(self.uc.hook_add(UC_HOOK_CODE, self._on_wfi, begin=addr, end=addr))
                    n += 1
                elif (w & 0x7F) == 0x73 and (w >> 12) & 7 not in (0, 4) and (w >> 20) == CSR_MTVEC:
                    self._hooks.append(self.uc.hook_add(UC_HOOK_CODE, self._on_mtvec_insn, begin=addr, end=addr))
                    n += 1
                elif (w & 0x7F) == 0x73 and (w >> 20) == CSR_MSTATUS:
                    hook = self._mstatus_hook(w)
                    if hook is not None:
                        self._hooks.append(self.uc.hook_add(UC_HOOK_CODE, hook, begin=addr, end=addr))
                        n += 1
        return n

    def _mstatus_hook(self, insn: int):
        """Hook for a csr instruction on mstatus that may set MIE, or None if it cannot.

        csrrc/csrrci only clear bits, csrrs/csrrsi with x0/0 only read, and an immediate without
        bit 3 cannot set MIE: those need no hook.  For the others, the run ends right after the
        instruction if an interrupt is waiting, so it is taken before the next instruction."""
        f3 = (insn >> 12) & 7
        src = (insn >> 15) & 31  # rs1, or the 5-bit immediate for f3 >= 5
        op = f3 & 3
        if f3 in (0, 4) or op == 3:
            return None
        if op == 2 and src == 0:
            return None
        if f3 >= 5:
            if not src & MSTATUS_MIE:
                return None
            return self._on_mie_set
        reg = X[src]

        def on_csr_reg(uc, address, size, _):
            if uc.reg_read(reg) & MSTATUS_MIE:
                self._on_mie_set(uc, address, size, None)
        return on_csr_reg

    def _on_mie_set(self, uc, address, size, _):
        # called before the instruction runs; QEMU then executes it.  Stopping costs a trip through
        # the run loop, so only stop if an interrupt is waiting for MIE.
        self.mie_written = True
        if self.m.pfic.select() is not None:
            self.request_stop()

    def reset(self):
        for i in range(1, 32):
            self.uc.reg_write(X[i], 0)
        self.uc.reg_write(PRIV, 3)
        self.uc.reg_write(MSTATUS, 0)
        self.uc.reg_write(MEPC, 0)
        self.uc.reg_write(MCAUSE, 0)
        self.uc.reg_write(PC, 0)
        self.mtvec = 0
        self.intsyscr = 0
        self.corecfgr = 0
        self.custom_csrs.clear()
        self.hpe_stack.clear()
        self.sleeping = False
        self.pending_fault = None

    # ------------------------------------------------------------- registers
    @property
    def pc(self) -> int:
        return self.uc.reg_read(PC)

    @pc.setter
    def pc(self, v: int):
        self.uc.reg_write(PC, v & 0xFFFFFFFF)

    def reg(self, i: int) -> int:
        return self.uc.reg_read(X[i])

    def set_reg(self, i: int, v: int):
        if i:
            self.uc.reg_write(X[i], v & 0xFFFFFFFF)

    @property
    def priv(self) -> int:
        return self.uc.reg_read(PRIV) & 3

    def csr_read(self, reg_id: int) -> int:
        """Read a QEMU-held CSR from Python (QEMU checks privilege, so go via M-mode)."""
        p = self.uc.reg_read(PRIV)
        if p != 3:
            self.uc.reg_write(PRIV, 3)
        v = self.uc.reg_read(reg_id)
        if p != 3:
            self.uc.reg_write(PRIV, p)
        return v

    def csr_write(self, reg_id: int, val: int):
        p = self.uc.reg_read(PRIV)
        if p != 3:
            self.uc.reg_write(PRIV, 3)
        self.uc.reg_write(reg_id, val & 0xFFFFFFFF)
        if p != 3:
            self.uc.reg_write(PRIV, p)

    @property
    def mie(self) -> bool:
        return bool(self.csr_read(MSTATUS) & MSTATUS_MIE)

    # ------------------------------------------------------------------- run
    def run(self, limit: int) -> int:
        """Execute at most `limit` instructions; return how many were executed."""
        c = self.ctr
        c.count = 0
        c.limit = limit
        c.stop_req = 0
        c.stopped = 0
        self.running = True
        try:
            self.uc.emu_start(self.pc, 0xFFFFFFFE)
            executed = c.count
        except UcError as e:
            executed = c.count
            self.running = False
            self._after_uc_error(e)
        finally:
            self.running = False
        return executed

    def _after_uc_error(self, e: UcError):
        """Unicorn stopped with an error: report it and deliver the trap the chip would take."""
        pc = self.pc
        if self._bad_mem is not None:
            cause, addr = self._bad_mem
            self._bad_mem = None
            self.enter_trap(VEC_HARDFAULT, cause, addr, pc)
            return
        insn = self.m.read_u32_safe(pc)
        if insn & 0xFFFF == 0x9002 or insn == 0x00100073:  # c.ebreak / ebreak
            self.m.fault(f"ebreak at {self.m.sym(pc)} (a failed assertion such as TinyUSB's TU_ASSERT "
                         f"or a breakpoint; without a debugger the chip takes the BreakPoint exception)")
            self.enter_trap(VEC_BREAKPOINT, 3, 0, pc)
            return
        self.m.fault(f"Unicorn error '{e}' at pc={self.m.sym(pc)} (insn {insn:#010x})")
        self.enter_trap(VEC_HARDFAULT, 2, insn, pc)

    def request_stop(self):
        """Stop the current run before the next instruction (safe from MMIO callbacks, unlike
        uc.emu_stop(), which there makes Unicorn execute the load/store a second time)."""
        if self.running:
            self.ctr.stop_req = 1

    # -------------------------------------------------------- traps / IRQs
    def enter_trap(self, vector: int, cause: int, tval: int = 0, epc: int | None = None):
        """QingKe interrupt/exception entry (RM 7.3, 7.5.3)."""
        uc = self.uc
        if epc is None:
            epc = self.pc
        old_priv = uc.reg_read(PRIV) & 3
        uc.reg_write(PRIV, 3)
        ms = uc.reg_read(MSTATUS)
        mpie = MSTATUS_MPIE if ms & MSTATUS_MIE else 0
        ms = (ms & ~(MSTATUS_MIE | MSTATUS_MPIE | MSTATUS_MPP)) | mpie | (old_priv << 11)
        uc.reg_write(MSTATUS, ms)
        uc.reg_write(MEPC, epc)
        uc.reg_write(MCAUSE, cause & 0xFFFFFFFF)
        try:
            uc.reg_write(MTVAL, tval & 0xFFFFFFFF)
        except UcError:
            pass
        saved = None
        if self.intsyscr & 1:  # HWSTKEN: hardware prologue/epilogue
            saved = [uc.reg_read(X[i]) for i in HPE_REGS]
        self.hpe_stack.append((vector, saved))
        self.sleeping = False
        uc.reg_write(PC, self.vector_address(vector))

    def vector_address(self, vector: int) -> int:
        vtf = self.m.pfic.vtf_address(vector)
        if vtf is not None:
            return vtf
        base = self.mtvec & ~3
        if not (self.mtvec & 1):
            addr = base  # single entry
        elif self.mtvec & 2:  # table of absolute addresses
            addr = self.m.read_u32(base + 4 * vector) & ~1
        else:
            addr = base + 4 * vector  # table of jump instructions
        if addr == 0:
            # the chip would jump to address 0 (the reset entry): a silent restart without any reset
            # flag.  Always a firmware bug (an empty vector-table entry or mtvec never set): report it.
            what = "mtvec was never set" if self.mtvec == 0 else f"vector-table entry {vector} is 0"
            self.m.fault(f"interrupt/exception {vector} taken at pc={self.m.sym(self.pc)} but {what}: "
                         f"the chip would jump to address 0 and restart silently")
        return addr

    def _on_mret(self, uc, address, size, _):
        if self.hpe_stack:
            vector, saved = self.hpe_stack.pop()
            if saved is not None:
                for i, v in zip(HPE_REGS, saved):
                    uc.reg_write(X[i], v)
            self.m.pfic.on_return(vector)
        # the mret itself is executed by QEMU (mstatus.MIE <- MPIE, priv <- MPP, pc <- mepc).
        # Interrupts may be deliverable again afterwards: end the run after it.
        self.mie_written = True
        self.request_stop()

    def _on_wfi(self, uc, address, size, _):
        uc.reg_write(PC, address + 4)
        self.sleeping = True
        uc.emu_stop()

    def _on_mtvec_insn(self, uc, address, size, _):
        insn = self.m.read_u32(address)
        self._emulate_csr(uc, address, insn, CSR_MTVEC)
        uc.reg_write(PC, address + 4)

    # QEMU exception numbers
    def _on_intr(self, uc, intno, _):
        epc = (uc.reg_read(PC) - 4) & 0xFFFFFFFF  # unicorn advanced pc by 4 before calling us
        if self.m.state != "running":  # the CPU already left the application (ROM bootloader)
            uc.emu_stop()
            return
        if intno == 2:  # illegal instruction
            lo = self.m.read_u16(epc)
            if lo & 3 == 3:
                insn = self.m.read_u32(epc)
                if (insn & 0x7F) == 0x73 and (insn >> 12) & 7 not in (0, 4):
                    csr = insn >> 20
                    if csr not in STD_CSRS:
                        self._emulate_csr(uc, epc, insn, csr)
                        uc.reg_write(PC, epc + 4)
                        return
                ilen, word = 4, insn
            else:
                ilen, word = 2, lo
            self._fault(f"illegal instruction {word:#0{2 + 2 * ilen}x} at {self.m.sym(epc)} "
                        f"(priv={'MU'[self.priv == 0]})", VEC_HARDFAULT, 2, word, epc)
        elif intno == 8:
            self._fault(f"ecall from U-mode at {self.m.sym(epc)}", VEC_ECALL_U, 8, 0, epc)
        elif intno == 11:
            self._fault(f"ecall from M-mode at {self.m.sym(epc)}", VEC_ECALL_M, 11, 0, epc)
        elif intno in (0, 1, 4, 5, 6, 7):
            names = {0: "misaligned fetch", 1: "fetch access fault", 4: "misaligned load",
                     5: "load access fault", 6: "misaligned store", 7: "store access fault"}
            self._fault(f"{names[intno]} at {self.m.sym(epc)}", VEC_HARDFAULT, intno, 0, epc)
        else:
            self._fault(f"CPU exception {intno} at {self.m.sym(epc)}", VEC_HARDFAULT, intno, 0, epc)

    def _fault(self, msg, vector, cause, tval, epc):
        self.m.fault(msg)
        # deliver like the chip would (HardFault etc.), in case the run continues
        self.enter_trap(vector, cause, tval, epc)
        self.request_stop()

    def _on_bad_mem(self, uc, access, address, size, value, _):
        kind = {19: "read", 20: "write", 21: "fetch", 22: "write to read-only", 23: "read-protected",
                24: "fetch from non-executable"}
        what = kind.get(access, f"access type {access}")
        self.m.fault(f"bus error: {what} at {address:#010x} (size {size}) from pc={self.m.sym(self.pc)}")
        self._bad_mem = ({21: 1, 24: 1, 19: 5, 23: 5}.get(access, 7), address)
        return False

    # ---------------------------------------------------------- CSR emulation
    def _emulate_csr(self, uc, pc, insn, csr):
        rd = (insn >> 7) & 31
        f3 = (insn >> 12) & 7
        rs1 = (insn >> 15) & 31
        src = rs1 if f3 >= 5 else (uc.reg_read(X[rs1]) if rs1 else 0)
        old = self._csr_get(csr)
        op = f3 & 3
        write = op == 1 or rs1 != 0
        if op == 1:
            new = src
        elif op == 2:
            new = old | src
        else:
            new = old & ~src
        if write:
            self._csr_set(csr, new & 0xFFFFFFFF, pc)
        if rd:
            uc.reg_write(X[rd], old & 0xFFFFFFFF)

    def _csr_get(self, csr):
        if csr == CSR_GINTENR:
            return self.csr_read(MSTATUS) & (MSTATUS_MIE | MSTATUS_MPIE)
        if csr == CSR_INTSYSCR:
            return self.intsyscr
        if csr == CSR_CORECFGR:
            return self.corecfgr
        if csr == CSR_MTVEC:
            return self.mtvec
        return self.custom_csrs.get(csr, 0)

    def _csr_set(self, csr, val, pc):
        if csr == CSR_GINTENR:
            ms = self.csr_read(MSTATUS)
            ms = (ms & ~(MSTATUS_MIE | MSTATUS_MPIE)) | (val & (MSTATUS_MIE | MSTATUS_MPIE))
            self.csr_write(MSTATUS, ms)
            self.mie_written = True
            self.request_stop()  # interrupts may have become deliverable
        elif csr == CSR_INTSYSCR:
            if self.priv != 3:
                self.m.fault(f"write to INTSYSCR (0x804) from U-mode at {self.m.sym(pc)}")
            self.intsyscr = val & 0x23
        elif csr == CSR_CORECFGR:
            self.corecfgr = val
        elif csr == CSR_MTVEC:
            if self.priv != 3:
                self.m.fault(f"write to mtvec from U-mode at {self.m.sym(pc)}")
            self.mtvec = val
            # keep QEMU's copy sane too (it only accepts modes 0/1)
            try:
                self.csr_write(R.UC_RISCV_REG_MTVEC, val & ~3)
            except UcError:
                pass
        else:
            if csr not in self._warned_csr:
                self._warned_csr.add(csr)
                self.m.warn(f"write to unknown CSR {csr:#x} = {val:#x} at {self.m.sym(pc)} (stored, no effect)")
            self.custom_csrs[csr] = val
