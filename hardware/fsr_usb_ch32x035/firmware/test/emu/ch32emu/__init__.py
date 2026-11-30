# SPDX-License-Identifier: MIT
"""ch32emu - a register-level virtual CH32X035 (QingKe V4C RISC-V + PFIC, SysTick, RCC,
GPIO/AFIO, ADC, DMA, timers, FLASH/ESIG and the USBFS device controller) with a
scripted USB host, for running unmodified firmware ELF files.

It validates firmware logic, USB descriptors and the serial protocol.  It does not
model silicon timing (one instruction = one HCLK cycle), analog behaviour or
electrical USB details.  See README.md.
"""
from .machine import EmuFault, Machine
from .usbhost import UsbDisconnected, UsbError, UsbStall, UsbTimeout

__all__ = ["Machine", "EmuFault", "UsbError", "UsbStall", "UsbTimeout", "UsbDisconnected"]
__version__ = "0.1.0"
