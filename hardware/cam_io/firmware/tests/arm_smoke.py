# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["unicorn==2.1.4"]
# ///
"""Run the built Thumb image on a Cortex-M0 CPU model with mocked device registers."""
from pathlib import Path
import struct
import subprocess

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M0,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
)

root = Path(__file__).resolve().parents[1]
binary = (root/'build/cam_io.bin').read_bytes()
assert binary == (root/'release/cam_io.bin').read_bytes(), 'Test requires matching ELF and release'
symbols = subprocess.check_output(['llvm-nm', root/'build/cam_io.elf'],text=True)
sym = {name:int(addr,16) for addr,_,name in (line.split() for line in symbols.splitlines())}
cpu = Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M0)
FLASH,SENTINEL = 0x08000000,0x0800f000
RCC,PA,PB,TIMER = 0x40021000,0x48000000,0x48000400,0x40000400
for base,length in [(FLASH,65536),(0x20000000,16384),(0x40000000,0x24000),
                    (PA,0x1000),(0xe000e000,0x1000)]:
    cpu.mem_map(base,length)
cpu.mem_write(FLASH,binary)
sp,reset = struct.unpack_from('<2I',binary)
cpu.reg_write(UC_ARM_REG_SP,sp)
rx,tx = bytearray(),bytearray()
gpio_b = 0


def read(address):
    return int.from_bytes(cpu.mem_read(address,4),'little')


def write(address,value):
    cpu.mem_write(address,struct.pack('<I',value))


def clock(cpu,access,address,size,value,user):
    # Model instant HSI48 readiness and clock switching only.
    val = read(address)
    if address == RCC+0x34 and val & 1<<16:
        write(address,val | 1<<17)
    if address == RCC+4:
        write(address,(val & ~12) | ((val & 3)<<2))


def bsrr(cpu,access,address,size,value,user):
    global gpio_b
    gpio_b = (gpio_b & ~(value>>16)) | (value & 65535)


def cdc(cpu,addr,size,name):
    # Execute the real initialization. Substitute the CDC transport in main.
    result = 1
    if name=='tud_task_ext' and not rx:
        cpu.emu_stop()
        return
    if name=='tud_cdc_n_available':
        result = len(rx)
    elif name=='tud_cdc_n_read':
        assert cpu.reg_read(UC_ARM_REG_R2)==1
        cpu.mem_write(cpu.reg_read(UC_ARM_REG_R1),bytes([rx.pop(0)]))
    elif name=='tud_cdc_n_write_available':
        result = 128
    elif name=='tud_cdc_n_write':
        result = cpu.reg_read(UC_ARM_REG_R2)
        tx.extend(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R1),result))
    cpu.reg_write(UC_ARM_REG_R0,result)
    cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))


def resume(addr):
    cpu.emu_start(addr|1,SENTINEL,count=300000)
    assert cpu.reg_read(UC_ARM_REG_PC)==sym['tud_task_ext'], hex(cpu.reg_read(UC_ARM_REG_PC))


def invoke(name,*args):
    # Simulate a completed interrupt or callback without modelling NVIC timing.
    ctx = cpu.context_save()
    for reg,arg in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2),args):
        cpu.reg_write(reg,arg)
    cpu.reg_write(UC_ARM_REG_LR,SENTINEL|1)
    cpu.emu_start(sym[name]|1,SENTINEL,count=5000)
    assert cpu.reg_read(UC_ARM_REG_PC)==SENTINEL
    cpu.context_restore(ctx)


def ticks(n):
    for _ in range(n):
        invoke('SysTick_Handler')


def command(text,result=0):
    rx.extend(text.encode()+b'\n')
    tx.clear()
    resume(sym['tud_task_ext'])
    assert tx.startswith(b'CAM1 ') and tx.endswith(b'\n'),bytes(tx)
    fields = list(map(int,tx.split()[1:]))
    assert len(fields)==10 and fields[0]==result,(text,bytes(tx))
    return fields


def outputs(pan,tilt,relays):
    assert read(TIMER+0x34)==pan and read(TIMER+0x38)==tilt
    assert gpio_b & 3 == relays


def run():
    command('CFG 255 0 255 1000 2000 1000 2000')
    command('ARM')
    command('SET 1220 1370 3')
    outputs(1220,1370,3)


cpu.hook_add(UC_HOOK_MEM_READ, clock,begin=RCC,end=RCC+0x34)
cpu.hook_add(UC_HOOK_MEM_WRITE,bsrr,begin=PB+0x18,end=PB+0x18)
for name in ('tud_task_ext','tud_cdc_n_connected','tud_mounted','tud_task_event_ready',
             'tud_cdc_n_read','tud_cdc_n_available','tud_cdc_n_write',
             'tud_cdc_n_write_available','tud_cdc_n_write_flush'):
    cpu.hook_add(UC_HOOK_CODE,cdc,user_data=name,begin=sym[name],end=sym[name])
write(PA+0x10,65535)
write(PB+0x10,65535)
resume(reset)
outputs(0,0,0)
assert read(0x40005c58) & 0x8000  # USB D+ pull-up requested by the FSDEV driver
assert read(0xe000e014)==47999 and read(0xe000e010)==7
assert read(TIMER+0x28)==47 and read(TIMER+0x2c)==19999
assert read(TIMER+0x18)==0x6868 and read(TIMER+0x20)==0x11
assert read(PA+0x20)==0x11000000 and read(PA)&0xffff==0xa000
assert read(PB)&0x300000f==0x1000005
assert read(0x40003004)==3 and read(0x40003008)==499
assert command('GET')[2:4]==[0,0]
power = 65535 ^ (1<<13)
write(PB+0x10,power)
ticks(100)
for bit in range(8):
    run()
    pin = PA+0x10 if bit<6 else PB+0x10
    normal = read(pin)
    write(pin,normal ^ (1<<(bit if bit<6 else bit+4)))
    ticks(1)
    outputs(0,0,0)
    assert command('GET')[6]==1<<bit
    write(pin,normal)
    ticks(5)
run()
ticks(349)
outputs(1220,1370,3)
ticks(1)
outputs(0,0,0)
assert command('GET')[1]==7
run()
write(PB+0x10,65535)
ticks(1)
outputs(0,0,0)
assert command('GET')[1]==4
write(PB+0x10,power)
ticks(100)
run()
invoke('tud_cdc_line_state_cb',0,0,0)
ticks(1)
outputs(0,0,0)
print('OK Cortex-M0 release image, startup, USB pull-up, timer and GPIO writes, '
      'eight physical input mappings, timeout, power loss and DTR loss')
