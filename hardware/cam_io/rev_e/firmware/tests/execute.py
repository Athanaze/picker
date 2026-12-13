"""Execute the actual RV32 image. Drive MMIO with synthetic USB and clock events."""
import struct
import subprocess
from pathlib import Path
from unicorn import Uc, UC_ARCH_RISCV, UC_MODE_RISCV32, UC_HOOK_CODE
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE
from unicorn.riscv_const import UC_RISCV_REG_PC

image = Path("build/cam_io_d.bin").read_bytes()
symbols = subprocess.check_output(["llvm-nm", "build/cam_io_d.elf"], text=True)
entry = next(int(l.split()[0], 16) for l in symbols.splitlines() if l.endswith(" T app_poll"))
cpu = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
for base, length in [(0, 65536), (0x20000000, 20480), (0x40000000, 0x24000),
                     (0xe0000000, 65536), (0x1ffff000, 4096)]:
    cpu.mem_map(base, length)
cpu.mem_write(0, image)
cpu.mem_write(0x20000000, b"\xa5" * 20480)  # test .data/.bss initialization
USB = 0x40023400
SYSTICK = 0xe000f008

def read(addr, size=4):
    return int.from_bytes(cpu.mem_read(addr, size), "little")

def write(addr, val, size=4):
    cpu.mem_write(addr, val.to_bytes(size, "little"))

def stop(uc,*args):
    if not stepping:
        uc.emu_stop()
stepping = False
cpu.hook_add(UC_HOOK_CODE,stop, begin=entry,end=entry)
def run(start):
    cpu.emu_start(start, entry, count=200_000)
    assert cpu.reg_read(UC_RISCV_REG_PC) == entry, hex(cpu.reg_read(UC_RISCV_REG_PC))

def poll(flags=0, tick=False):
    write(USB+6, flags, 1)
    if tick:
        write(SYSTICK, read(SYSTICK) + 48000)
    global stepping
    stepping = True
    cpu.emu_start(entry, 0xffffffff, count=1)
    stepping = False
    run(cpu.reg_read(UC_RISCV_REG_PC))

def dma(ep):
    addr = read(USB+16+4*ep)
    assert not (addr & 3) and addr+64 <= 20480
    return 0x20000000 + addr

def packet(status, data=b""):
    if data:
        cpu.mem_write(dma(status & 15), data)
    write(USB+8, len(data), 2)
    write(USB+7, status, 1)
    poll(2)

def request(kind, req, value, length=0):
    packet(0x30, struct.pack("<BBHHH", kind, req, value, 0, length))
    assert read(USB+34, 2) & 0x43 == 0x40
    response = cpu.mem_read(dma(0), read(USB+32, 2))
    packet(0x20)
    if length:
        packet(0x40)
    return response

def command(text, acknowledge=True):
    packet(0x42, text.encode()+b"\n")
    for _ in text:
        poll()
    assert read(USB+46, 2) & 3 == 0
    response = bytes(cpu.mem_read(dma(3), read(USB+44, 2)))
    assert response.startswith(b"CAM1 0 "), response
    if acknowledge:
        packet(0x23)
    return response

def enumerate_usb():
    poll(1)
    assert request(0x80, 6, 0x100, 18)[8:14] == bytes.fromhex("feca01400002")
    request(0, 5, 9)
    assert read(USB+3, 1) == 9
    request(0, 9, 1)
    request(0x21, 0x22, 3)

def drop_with_pending_reply():
    request(0x21, 0x22, 0)
    assert read(USB, 1) == 6 and not read(0x40000034, 8)
    assert not read(USB+44, 2) and read(USB+46, 2) & 3 == 2
    packet(0x23)  # late ACK on the old session
    for _ in range(100):
        poll(tick=True)
    assert read(USB, 1) == 0x29 and not read(USB+3, 1)
    assert not read(0xe000ed10) and not read(0x40022028)
    enumerate_usb()

write(0x40010808, 0xffff)
write(0x40010c08, 0xefff)
write(0x40021004, 0x50)
run(0)
assert read(USB, 1) == 0x29 and read(0x40021004) == 0
assert read(0x40003000, 2) == 0xcccc
enumerate_usb()
for _ in range(100):
    poll(tick=True)
command("CFG 255 0 255 950 1900 800 1750")
command("ARM")
command("SET 1200 900 3", acknowledge=False)
drop_with_pending_reply()
assert command("GET") == b"CAM1 0 8 1 0 0 0 0 0 0 0\n"
command("CFG 255 0 255 950 1900 800 1750")
command("ARM")
command("SET 1400 1600 2")
assert read(0x40000034) == 1400 and read(0x40000038) == 1600
assert read(0x40010c10) == 0x00800100
write(0x40010808, 0xffbf)
poll(tick=True)
assert not read(0x40000034, 8)
assert command("GET").startswith(b"CAM1 0 5 1 0 0 0 1 ")
command("STOP")
command("DFU", acknowledge=False)
drop_with_pending_reply()
assert command("GET").startswith(b"CAM1 0 0 1 0 ")
command("STOP")
command("DFU")
assert read(USB, 1) == 6
for _ in range(99):
    poll(tick=True)
assert not read(0xe000ed10)
# Replay the same handover with the two readbacks individually denied.
context = cpu.context_save()
snapshot = {base: bytes(cpu.mem_read(base, n))
            for base, n in [(0x20000000, 20480), (0x40000000, 0x24000), (0xe0000000, 65536)]}
keys = [0x45670123, 0xcdef89ab]
expected = [(offset, key) for offset in (4, 0x28) for key in keys]
expected += [(0x0c, 0x1000), (0x0c, 0x5000), (0x10, 0x80)]


def check_flash(uc, access, address, size, value, user):
    offset = address - 0x40022000
    assert size == 4
    if access == UC_MEM_WRITE:
        trace.append((offset, value))
    elif len(trace) == len(expected) and offset == denied:
        write(address, 0)  # simulate failed LOCK or BOOT_MODE readback


cpu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, check_flash,
             begin=0x40022000, end=0x4002202f)
for denied in (0x0c, 0x10, None):
    cpu.context_restore(context)
    for base, memory in snapshot.items():
        cpu.mem_write(base, memory)
    write(0x4002200c, 0x1000)  # BOOT_AVA remains set
    trace = []
    if denied is not None:
        for _ in range(500):
            poll(tick=True)
        assert not read(0xe000ed10) and read(USB, 1) == 6
        assert read(0x40003000, 2) == 0xaaaa and not read(0x40000034, 8)
    else:
        write(SYSTICK, read(SYSTICK)+48000)
        stepping = True
        cpu.emu_start(entry, 0xffffffff, count=2000)
        assert read(0x4002200c) == 0x5000 and read(0xe000ed10) == 0x80000000
    assert trace == expected, trace  # no OBKEYR, no erase or program writes, no retries
print("PASS RV32 startup, USB, PWM, interlock, abandoned IN recovery, ISP keys, reset and failed readbacks")
