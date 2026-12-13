"""Offline integration of Linux client, updater and actual RISC-V firmware.

From rev_e/firmware after make, run under Python with unicorn==2.1.4.
No access to physical USB, serial devices, network or real pairing records.
The ISP peripheral, device discovery, packet events and GPIO levels are synthetic.
"""
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from unicorn import Uc, UC_ARCH_RISCV, UC_MODE_RISCV32, UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.riscv_const import UC_RISCV_REG_PC

if not __debug__:
    raise RuntimeError('Assertions are required')
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'update'))
import flash
import cam_io
import usb_bench
from test_flash import ROM, UID

USB = 0x40023400
SYSTICK = 0xe000f008
GPIOB_SET = 0x40010c10
RESET = 0xe000ed10
SERIAL = '0123456789ABCDEF01234567'
SYMS = subprocess.check_output(['llvm-nm', 'build/cam_io_d.elf'], text=True)
POLL = next(int(l.split()[0],16) for l in SYMS.splitlines() if l.endswith(' T app_poll'))


class Board:
    def __init__(self, binary):
        self.cpu = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
        for addr, size in ((0,65536), (0x20000000,20480), (0x40000000,0x24000),
                           (0xe0000000,65536), (0x1ffff000,4096)):
            self.cpu.mem_map(addr,size)
        self.cpu.mem_write(0,binary)
        self.cpu.mem_write(0x20000000,b'\xa5'*20480)
        self.cpu.mem_write(0x1ffff7e8,struct.pack('<III',0x01234567,0x89abcdef,0x01234567))
        self.gpiob = 0
        self.cpu.hook_add(UC_HOOK_MEM_WRITE,self.output,begin=GPIOB_SET,end=GPIOB_SET+3)
        self.inputs(0,False)
        self.write(0x40021004,0x50)
        self.write(0x4002200c,0x1000)
        self.stepping=False
        self.cpu.hook_add(UC_HOOK_CODE,self.at_poll,begin=POLL,end=POLL)
        self.run(0)
        self.idle()
        self.poll(1)
        assert self.read(USB+12,2) == 0x4840  # EP1 IN, EP2 OUT, EP3 IN
        # Read initial device bytes, address, full descriptor and 2-packet configuration.
        assert self.control(0x80,6,0x100,8)[7] == 64
        self.control(0,5,27)
        assert self.read(USB+3,1) == 27
        assert self.control(0x80,6,0x100,18) == flash.DESCRIPTOR
        header = self.control(0x80,6,0x200,9)
        size = int.from_bytes(header[2:4],'little')
        cfg = self.control(0x80,6,0x200,size)
        assert len(cfg) == size == 75 and cfg[:9] == header
        endpoints = []
        while cfg:
            assert 2 <= cfg[0] <= len(cfg)
            if cfg[1] == 5:
                endpoints.append(tuple(cfg[2:5]))
            cfg = cfg[cfg[0]:]
        assert endpoints == [(0x81,3,8),(2,2,64),(0x83,2,64)]
        for n,expected in ((2,'Picker Cam IO'),(3,SERIAL)):
            data = self.control(0x80,6,0x300+n,255,index=0x409)
            assert data[0] == len(data) and data[2:].decode('utf-16le') == expected
        self.control(0,9,1)
        baud = struct.pack('<IBBB',115200,0,0,8)
        self.control(0x21,0x20,0,7,baud)
        assert self.control(0xa1,0x21,0,7) == baud
        self.control(0x21,0x22,3)
        self.idle()

    def output(self,cpu,access,addr,size,value,user):
        assert size == 4
        self.gpiob = ((self.gpiob | value) & 65535) & ~(value>>16)

    def pins(self,pan,tilt,relays):
        assert self.read(0x40000034,4) == pan and self.read(0x40000038,4) == tilt
        assert (self.gpiob>>7)&3 == relays

    def idle(self):
        self.pins(0,0,0)

    def inputs(self,closed,power=True):
        # U1 package positions, independent of the firmware's bitmap.
        a,b = 0xffff,0xffff ^ (int(power)<<12)
        for i,bit in ((0,6),(2,4),(3,5),(4,7)):
            a ^= ((closed>>i)&1)<<bit
        for i,bit in ((1,0),(5,3),(6,4),(7,6)):
            b ^= ((closed>>i)&1)<<bit
        self.write(0x40010808,a)
        self.write(0x40010c08,b)

    def read(self,addr,size=4):
        return int.from_bytes(self.cpu.mem_read(addr,size),'little')

    def write(self,addr,val,size=4):
        self.cpu.mem_write(addr,(val&((1<<(8*size))-1)).to_bytes(size,'little'))

    def at_poll(self,cpu,*args):
        if not self.stepping:
            cpu.emu_stop()

    def run(self,start):
        self.cpu.emu_start(start,POLL,count=200000)
        assert self.cpu.reg_read(UC_RISCV_REG_PC) == POLL

    def poll(self,flags=0):
        self.write(USB+6,flags,1)
        self.stepping=True
        self.cpu.emu_start(POLL,0xffffffff,count=1)
        self.stepping=False
        self.run(self.cpu.reg_read(UC_RISCV_REG_PC))

    def advance(self,ms):
        for _ in range(ms):
            self.write(SYSTICK,self.read(SYSTICK)+48000)
            self.poll()

    def dma(self,ep):
        offset = self.read(USB+16+4*ep)
        assert offset%4 == 0 and offset+64<=20480
        return 0x20000000+offset

    def token(self,status,data=b''):
        assert len(data)<=64
        if data:
            self.cpu.mem_write(self.dma(status&15),data)
        self.write(USB+8,len(data),2)
        self.write(USB+7,status,1)
        self.poll(2)

    def receive(self,ep):
        assert self.read(USB+34+4*ep,2)&3 == 0, 'IN endpoint did not ACK'
        size = self.read(USB+32+4*ep,2)
        assert size<=64
        data = bytes(self.cpu.mem_read(self.dma(ep),size))
        self.token(0x20|ep)
        return data

    def control(self,typ,req,value,size=0,body=b'',index=0):
        self.token(0x30,struct.pack('<BBHHH',typ,req,value,index,size))
        if typ&128:
            data = b''
            while len(data)<size:
                assert self.read(USB+34,2)&64 == (64 if len(data)==0 else 0)
                block = self.receive(0)
                data += block
                if len(block)<64: break
            assert self.read(USB+34,2)&140 == 128
            self.token(0x40)
            return data
        if body:
            assert self.read(USB+34,2)&140 == 128
            self.token(0x40,body)
        assert self.read(USB+34,2)&64 and not self.receive(0)

    def exchange(self,data):
        # Deliberately split the CDC command and repeat one stale OUT toggle.
        for fragment in (data[:2],data[2:]):
            if fragment:
                assert self.read(USB+42,2)&12 == 0
                self.token(0x02,fragment)
                self.token(0x42,fragment)
        for _ in range(90):
            if self.read(USB+46,2)&3==0:
                return self.receive(3)
            self.poll()
        raise AssertionError('No bulk IN response')

    def enter_rom(self):
        self.idle()
        assert self.read(USB,1)==6
        self.advance(99)
        assert not self.read(RESET)
        self.write(SYSTICK,self.read(SYSTICK)+48000)
        self.stepping=True
        self.cpu.emu_start(POLL,0xffffffff,count=3000)
        self.idle()
        assert self.read(RESET) == 0x80000000 and self.read(0x4002200c)&0x4000

class Rig:
    """Simulate physical discovery. Real host I/O goes only through our pseudo-terminal."""
    def __init__(self,master,slave):
        self.master = master
        self.port = Path(os.ttyname(slave))
        self.board = None
        self.rom = ROM()
        self.installs = 0

    def apps(self):
        if self.rom.ops and self.rom.ops[-1] == 0xa2:
            assert self.rom.verified == len(self.rom.data)
            assert self.rom.ops.count(0xa4) == 1
            # Boot precisely the bytes decoded by the mock ROM, never the input file.
            image = flash.image()
            assert self.rom.data == image + b'\xff'*(-len(image)%8)
            self.board = Board(bytes(self.rom.data))
            self.installs += 1
            self.rom = ROM()
        return [cam_io.Device(self.port,'1-4.2',SERIAL)] if self.board else []

    def roms(self):
        if self.board and self.board.read(USB,1) == 6:
            self.board.enter_rom()
            self.board = None
        return [] if self.board else [self.rom]

    def wait(self,read,write,exceptions,timeout):
        # Pump a complete CDC request when the real host starts waiting for input.
        if read and select.select([self.master],[],[],0)[0]:
            cmd = os.read(self.master,64)
            assert cmd.endswith(b'\n') and self.board is not None
            response = self.board.exchange(cmd)
            assert os.write(self.master,response) == len(response)
        return select.select(read,write,exceptions,timeout)

    def controller(self):
        board = self.board
        with cam_io.CamIO(self.port) as io:
            # Exercise the same read-only procedure used on receipt of a board.
            def change_contact(msg):
                if msg.startswith('Press'):
                    board.inputs(0,False)
                elif msg.startswith('Release'):
                    board.inputs(1<<i,False)

            def advance(seconds):
                board.advance(round(seconds*1000))

            assert not io.status().power
            usb_bench.check(io,None,emit=lambda msg: None,pause=advance)
            for i in range(8):
                board.inputs(1<<i,False)
                board.advance(6)
                usb_bench.check(io,i+1,emit=change_contact,pause=advance)
                board.idle()
            try:
                usb_bench.check(io,1,emit=lambda msg: None,pause=advance)
            except RuntimeError as error:
                assert 'Unexpected input' in str(error)
            else:
                raise AssertionError('Bench check accepted a swapped port')
            io.configure(255,255,255)
            try:
                io.arm()
            except cam_io.Rejected as error:
                assert error.state.fault == 4
            else:
                raise AssertionError('Armed without servo power')
            board.idle()
            board.inputs(255)
            board.advance(100)
            io.stop()
            try:
                usb_bench.observe(io)
            except RuntimeError as error:
                assert 'power detected' in str(error)
            else:
                raise AssertionError('Bench check accepted servo power')
            io.configure(255,255,255)
            io.arm()
            for bits in (0,1,2,3):
                state = io.set(1134,1876,bits)
                assert state.armed and state.relays == bits
                board.pins(1134,1876,bits)
            # Raw NC opening must stop both axes and both relays immediately.
            for i in range(8):
                if i:
                    io.configure(255,255,255)
                    io.arm()
                    io.set(1150,1810,3)
                board.inputs(255^(1<<i))
                board.advance(1)
                board.idle()
                state = io.status()
                assert state.fault == 5 and state.tripped == 1<<i and not state.armed
                board.advance(5)
                state = io.status()
                assert state.active == 1<<i and state.closed == 255^(1<<i)
                board.inputs(255)
                board.advance(6)
            for mask in range(256):
                board.inputs(mask)
                board.advance(5)
                state = io.status()
                assert state.closed == mask and state.active == mask^255
            for cause in ('timeout','power','dtr'):
                io.configure(255,255,255)
                io.arm()
                io.set(1200,1600,3)
                board.pins(1200,1600,3)
                if cause == 'timeout':
                    board.advance(349)
                    board.pins(1200,1600,3)
                    board.advance(1)
                    assert io.status().fault == 7
                elif cause == 'power':
                    board.inputs(255,False)
                    board.advance(1)
                    assert io.status().fault == 4
                    board.inputs(255)
                    board.advance(100)
                else:
                    board.control(0x21,0x22,0)
                    board.idle()
                    board.control(0x21,0x22,3)
                    assert io.status().fault == 8
                board.idle()
            io.stop().require_idle()


def test():
    master,slave = pty.openpty()
    try:
        rig = Rig(master,slave)
        usb = MagicMock()
        usb.util.endpoint_type.side_effect = int
        usb.util.ENDPOINT_TYPE_BULK = 2
        args = SimpleNamespace(install=UID,update=False,resume=None,port=None,check_image=False)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict('sys.modules',{'usb':usb,'usb.util':usb.util}), \
                patch.multiple(flash,STATE=Path(tmp)/'pairing',apps=rig.apps,roms=rig.roms), \
                patch.object(cam_io,'select',SimpleNamespace(select=rig.wait)):
            flash.run(args)
            assert flash.pair(SERIAL) == UID
            rig.controller()
            args.install = None
            args.update = True
            for _ in range(2):
                flash.run(args)
                rig.board.idle()
            # A failed verify must never issue a reset. Retry the paired ROM path.
            rig.rom.bad = 0xa6
            try:
                flash.run(args)
            except RuntimeError as exc:
                assert '0xa6' in str(exc), exc
            else:
                raise AssertionError('Bad verify accepted')
            assert rig.board is None and 0xa2 not in rig.rom.ops
            rig.rom = ROM()
            args.update = False
            args.resume = SERIAL
            flash.run(args)
            assert rig.installs == 4 and flash.pair(SERIAL) == UID
            rig.board.idle()
    finally:
        os.close(master)
        os.close(slave)
    print('PASS emulated install, two updates, rejected verify and paired recovery')
    print('PASS USB-only bench test, 8 individual switches, swapped port and powered-board rejection')
    print('PASS PTY host to RV32 CDC, 256 switch states, 8 NC trips, 4 relay masks, both PWM registers')
    print('PASS power inhibit, power loss, 350 ms timeout, DTR loss and idle on reboot')


if __name__ == '__main__':
    test()
