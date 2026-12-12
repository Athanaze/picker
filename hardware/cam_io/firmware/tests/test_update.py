"""Exercise the Linux updater with a pseudo-tty, the C parser and simulated ST ROM."""
import contextlib
import ctypes
import io
import os
from pathlib import Path
import pty
import struct
import subprocess
import sys
import tempfile
import types
import unittest
import zlib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT.parent/'host'), str(ROOT)]
import cam_io
import flash

sim = ctypes.CDLL(str(ROOT/'build'/'sim.so'))
sim.feed.argtypes = [ctypes.c_uint, ctypes.c_char_p]
sim.feed.restype = ctypes.c_uint

UID = '230037001252503548313720'
ROM = ('Found DFU: [0483:df11] ver=2200, devnum=7, cfg=1, intf=0, '
       'path="2-1.3", alt=0, name="@Internal Flash  /0x08000000/032*0002Kg", '
       'serial="206639554241"\n')
OTHER = ROM.replace('2-1.3', '1-9').replace('032*', '064*')


class Update(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.master, slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, slave)
        self.pty = os.ttyname(slave)
        # Redirect both I/O boundaries. Never execute a utility or open a real device.
        serial_os = types.SimpleNamespace(**vars(os))
        serial_os.open = self.open_port
        serial_os.write = self.send
        for override in (
            patch.object(cam_io, 'os', serial_os),
            patch.object(subprocess, 'Popen', side_effect=AssertionError('external process')),
            patch.object(subprocess, 'run', self.dfu),
            patch.multiple(flash, TTY=self.root/'tty', DEV=self.root/'dev', WAIT=.1, POLL=.001),
        ):
            override.start()
            self.addCleanup(override.stop)
        flash.DEV.mkdir()
        self.events = []
        self.listing = ''
        self.rom = ROM
        self.return_uid = UID
        self.system = bytearray(300)
        self.system[2] = 0xa1
        # Construct little-endian fields from the data sheet's absolute addresses.
        struct.pack_into('<III', self.system, 0x1ffff7ac - 0x1ffff6a4,
                         0x23003700, 0x12525035, 0x48313720)
        struct.pack_into('<H', self.system, 0x1ffff7cc - 0x1ffff6a4, 64)
        self.corrupt = False
        self.fail_download = False
        self.bad_reply = None
        self.legacy = False
        self.attach('ttyACM0', UID)

    def attach(self, name, serial):
        sim.reset_sim()
        sim.advance(100, 0, 1)  # Scope includes an idle board with 12 V present.
        node = self.root/'2-1.3'
        interface = node/'2-1.3:1.0'
        interface.mkdir(parents=True, exist_ok=True)
        for key, value in [('idVendor', 'cafe'), ('idProduct', '4001'),
                           ('product', 'Picker Cam IO'), ('serial', serial)]:
            (node/key).write_text(value+'\n')
        self.tty = flash.TTY/name
        self.tty.mkdir(parents=True)
        (self.tty/'device').symlink_to(interface)
        self.dev = flash.DEV/name
        self.dev.symlink_to(self.pty)

    def enter_rom(self):
        (self.tty/'device').unlink()
        self.tty.rmdir()
        self.dev.unlink()
        self.listing = self.rom

    def open_port(self, path, flags):
        self.assertEqual(Path(path).resolve(), Path(self.pty))
        return os.open(self.pty, flags)

    def send(self, fd, data):
        # Deliver the frames synchronously, so timing does not depend on a worker thread.
        size = os.write(fd, data)
        request = os.read(self.master, size)
        self.assertEqual(request, data)
        command = request.decode().rstrip('\n')
        self.events.append(command)
        buf = ctypes.create_string_buffer(64)
        for byte in request:
            n = sim.feed(byte, buf)
        self.assertGreater(n, 0)
        reply = buf.raw[:n]
        if self.legacy and command == 'DFU':
            reply = b'CAM1 1 1 1 0 0 0 0 0 0 0\n'  # Older firmware rejects DFU.
        if self.bad_reply == command and (command == 'STOP' or 'leave' in self.events):
            reply = b'CAM1 0 0 1 0 0 0 0 0 0 1\n'  # K1 still commanded on.
        if command == 'DFU' and reply.startswith(b'CAM1 0 '):
            self.enter_rom()
        os.write(self.master, reply)
        return size

    def dfu(self, args, **kwargs):
        args = list(map(str, args))
        def option(name):
            return args[args.index(name)+1]

        self.assertTrue(kwargs['check'])
        self.assertGreater(kwargs['timeout'], 0)
        self.assertEqual(args[0], 'dfu-util')
        self.assertEqual(option('-d'), ',0483:df11')
        if '-l' in args:
            return subprocess.CompletedProcess(args, 0, stdout=self.listing)
        self.assertEqual((option('-p'), option('-n'), option('-a')), ('2-1.3', '7', '0'))
        self.assertIn(self.listing, (ROM, ROM.replace('032*', '064*')))
        if '-D' in args:
            self.assertEqual(option('-s'), '0x08000000')
            self.events.append('write')
            if self.fail_download:
                raise subprocess.TimeoutExpired(args, kwargs['timeout'])
            payload = Path(option('-D')).read_bytes()
            self.assertEqual(payload[-16:-4], bytes.fromhex('ffff11df8304000155464410'))
            self.assertEqual(zlib.crc32(payload), 0xffffffff)
            self.data = payload[:-16]
            self.assertEqual(self.data, (ROOT/'release'/'cam_io.bin').read_bytes())
        elif '-U' in args and option('-s').lower() == '0x1ffff6a4:force:300':
            self.events.append('identify')
            Path(option('-U')).write_bytes(self.system)
        elif '-U' in args:
            size = ((len(self.data)+2047)//2048)*2048
            self.assertEqual(option('-s'), f'0x08000000:{size}')
            self.events.append('read')
            copy = bytearray(self.data.ljust(size, b'\xff'))
            if self.corrupt:
                copy[17] ^= 1
            Path(option('-U')).write_bytes(copy)
        else:
            self.assertEqual(option('-s'), '0x08000000:leave')
            self.events.append('leave')
            self.listing = ''
            self.attach('ttyACM3', self.return_uid)
        return subprocess.CompletedProcess(args, 0, stdout='')

    def invoke(self, *args):
        with contextlib.redirect_stdout(io.StringIO()):
            flash.main(list(args))

    def test_update(self):
        alias = flash.DEV/'by-id'
        alias.symlink_to(self.dev)
        self.invoke('--update', '--port', str(alias))
        self.assertEqual(self.events, ['GET', 'STOP', 'DFU', 'identify', 'write', 'read',
                                       'leave', 'GET', 'GET'])

    def test_factory(self):
        self.rom = ROM.replace('032*', '064*')
        self.enter_rom()
        self.invoke()
        self.assertEqual(self.events, [])
        self.invoke('--write')
        self.assertEqual(self.events, ['identify', 'write', 'read', 'leave', 'GET', 'GET'])

    def test_resume_requires_matching_silicon(self):
        self.enter_rom()
        with self.assertRaises(ValueError):
            self.invoke('--resume', '12345678'*3)
        self.assertEqual(self.events, ['identify'])
        self.invoke('--resume', UID)
        self.assertEqual(self.events[1:], ['identify', 'write', 'read', 'leave', 'GET', 'GET'])

    def test_competing_dfu_before_reset(self):
        for self.listing in (OTHER, 'dfu-util: Cannot open DFU device 0483:df11 found on devnum 3'):
            with self.assertRaises(ValueError):
                self.invoke('--update')
            self.assertEqual(self.events, [])

    def test_download_timeout(self):
        self.fail_download = True
        with self.assertRaises(subprocess.TimeoutExpired):
            self.invoke('--update')
        self.assertEqual(self.events, ['GET', 'STOP', 'DFU', 'identify', 'write'])

    def test_wrong_target_after_reset(self):
        for rom in (ROM.replace('032*', '016*'), ROM.replace('2-1.3', '1-9'), ROM+OTHER, ''):
            with self.subTest(rom=rom):
                self.rom = rom
                with self.assertRaises((ValueError, RuntimeError, TimeoutError)):
                    self.invoke('--update')
                self.assertEqual(self.events, ['GET', 'STOP', 'DFU'])
                self.listing = ''
                self.events.clear()
                self.attach('ttyACM0', UID)

    def test_wrong_silicon_before_erase(self):
        for field, offset in [('boot ID', 2), ('UID', 0x108), ('capacity', 0x128)]:
            with self.subTest(field=field):
                self.system[offset] ^= 1
                with self.assertRaises((ValueError, RuntimeError)):
                    self.invoke('--update')
                self.assertEqual(self.events, ['GET', 'STOP', 'DFU', 'identify'])
                self.system[offset] ^= 1
                self.listing = ''
                self.events.clear()
                self.attach('ttyACM0', UID)

    def test_stop_must_be_idle(self):
        self.bad_reply = 'STOP'
        with self.assertRaises((ValueError, RuntimeError)):
            self.invoke('--update')
        self.assertEqual(self.events, ['GET', 'STOP'])

    def test_legacy_firmware(self):
        self.legacy = True
        with self.assertRaises(cam_io.Rejected):
            self.invoke('--update')
        self.assertEqual(self.events, ['GET', 'STOP', 'DFU'])

    def test_idle_after_reboot(self):
        self.bad_reply = 'GET'
        with self.assertRaises((ValueError, RuntimeError, TimeoutError)):
            self.invoke('--update')
        self.assertIn('leave', self.events)
        self.assertEqual(self.events[-1], 'GET')

    def test_readback_mismatch_stays_in_rom(self):
        self.corrupt = True
        with self.assertRaises(ValueError):
            self.invoke('--update')
        self.assertEqual(self.events, ['GET', 'STOP', 'DFU', 'identify', 'write', 'read'])

    def test_invalid_hash_before_reset(self):
        release = self.root/'release'
        release.mkdir()
        (release/'cam_io.bin').write_bytes((ROOT/'release'/'cam_io.bin').read_bytes())
        (release/'SHA256SUMS').write_text('0'*64+'  cam_io.bin\n')
        with patch.object(flash, 'ROOT', self.root), self.assertRaises(ValueError):
            self.invoke('--update')
        self.assertEqual(self.events, [])

    def test_refuse_legacy_release(self):
        image = (ROOT/'release'/'cam_io.bin').read_bytes()
        descriptor = image.index(bytes.fromhex('12010002ef020140feca0140'))
        with self.assertRaisesRegex(ValueError, 'legacy'):
            flash.inspect(image[:descriptor+12] + b'\x00\x01' + image[descriptor+14:])

    def test_swapped_board_after_reboot(self):
        self.return_uid = '9'*24
        with self.assertRaises((ValueError, RuntimeError, TimeoutError)):
            self.invoke('--update')
        self.assertEqual(self.events[-1], 'leave')


if __name__ == '__main__':
    unittest.main()
