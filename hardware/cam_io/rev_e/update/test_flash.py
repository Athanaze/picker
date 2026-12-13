"""Offline checks. No external USB modules, USB access, or tty operations."""
import contextlib
from dataclasses import replace
import hashlib
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

import flash
from cam_io import Device, State

APP = Device(Path('/dev/ttyACM47'), '1-4.2', '0123456789ABCDEF01234567')
UID = '0100020003000600'
IDLE = State(*([0]*10))


class ROM:
    """Fake bulk device, separately decodes each packet and tracks its flash."""
    bus = 1
    port_numbers = (4, 2)
    model = b'\x5b\x23'
    cfg = bytes.fromhex('1f00 a55affff ff00ff00 ffffffff 00020900 ' + UID)
    bad = None

    def __init__(self):
        self.ops = []
        self.data = bytearray()
        self.verified = 0

    def get_active_configuration(self):
        return {(0, 0): [SimpleNamespace(bEndpointAddress=i, bmAttributes=2) for i in (2, 130)]}

    def write(self, ep, msg, timeout):
        op, length = struct.unpack('<BH', msg[:3])
        assert ep == 2 and length+3 == len(msg) <= 64
        self.ops.append(op)
        arg = msg[3:]
        reply = b'\0'
        if op == 0xa1:
            assert arg == b'\x00\x00MCU ISP & WCH.CN'
            reply = self.model
        elif op == 0xa7:
            assert arg == b'\x1f\x00'
            reply = self.cfg
        elif op == 0xa3:
            assert arg == bytes(30)
            reply = b'\xbb'  # seven 0x0c bytes and 0x67
        elif op == 0xa4:
            self.sectors, = struct.unpack('<I', arg)
        elif op in (0xa5, 0xa6):
            offset, remaining = struct.unpack('<IB', arg[:5])
            chunk = bytes(x ^ (0x67 if i % 8 == 7 else 12) for i, x in enumerate(arg[5:]))
            assert len(chunk) % 8 == 0 and offset+len(chunk) <= self.sectors*1024
            if op == 0xa5:
                assert offset == len(self.data)
                self.data.extend(chunk)
                self.done = len(chunk) == 0
            else:
                assert self.done and offset == self.verified and chunk
                assert self.data[offset:offset+len(chunk)] == chunk
                assert remaining == (len(self.data)-offset) % 256
                self.verified += len(chunk)
        elif op == 0xa2:
            assert self.done and self.verified == len(self.data) and arg == b'\x01'
        else:
            raise AssertionError(f'Unexpected command {op:#x}')
        self.reply = struct.pack('<BBH', op, 0, len(reply)) + reply
        if self.bad == op:
            self.reply = self.reply[:4] + b'\x99'
        return len(msg)

    def read(self, ep, size, timeout):
        assert ep == 130 and size == 64
        return self.reply


class TestSelection(unittest.TestCase):
    def test_older_stm32_excluded(self):
        with patch.object(flash, 'devices', return_value=[APP]), patch.object(Path, 'read_text') as read:
            read.return_value = '0101'
            self.assertEqual(list(flash.apps()), [])
            read.return_value = '0200'
            self.assertEqual(list(flash.apps()), [APP])
            read.side_effect = FileNotFoundError()
            self.assertEqual(list(flash.apps()), [])

    def test_dfu_requires_idle_stop(self):
        io = flash.CamIO('/unused')
        with patch.object(io, '_exchange', return_value=replace(IDLE, pan_us=1500)) as command:
            with self.assertRaisesRegex(RuntimeError, 'Expected idle'):
                io.enter_dfu()
            command.assert_called_once_with('STOP')
        with patch.object(io, '_exchange', return_value=IDLE) as command:
            io.enter_dfu()
            self.assertEqual([c.args[0] for c in command.call_args_list], ['STOP', 'DFU'])


class TestUpdater(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(patch.multiple(flash, STATE=self.root/'state', BUILD=self.root))
        usb = MagicMock()
        usb.util.endpoint_type.side_effect = int
        usb.util.ENDPOINT_TYPE_BULK = 2
        stack.enter_context(patch.dict('sys.modules', {'usb': usb, 'usb.util': usb.util}))
        self.apps = stack.enter_context(patch.object(flash, 'apps', return_value=[APP]))
        self.dev = ROM()
        self.roms = stack.enter_context(patch.object(flash, 'roms', return_value=[self.dev]))
        self.io = stack.enter_context(patch.object(flash, 'CamIO')).return_value.__enter__.return_value
        self.io.status.return_value = IDLE
        self.args = SimpleNamespace(update=False, install=None, resume=None, port=None, check_image=False)
        self.data = flash.HEADER + flash.DESCRIPTOR + bytes(range(251))*38
        self.build(self.data)

    def build(self, data):
        (self.root/'cam_io_d.bin').write_bytes(data)
        (self.root/'SHA256SUMS').write_text(hashlib.sha256(data).hexdigest()+'  cam_io_d.bin\n')

    def update(self):
        self.args.update = True
        flash.pair(APP.uid, UID)
        self.roms.side_effect = [[], [self.dev]]
        flash.run(self.args)

    def test_inspection(self):
        flash.run(self.args)
        self.assertEqual(self.dev.ops, [0xa1, 0xa7])
        self.io.enter_dfu.assert_not_called()

    def test_first_install_and_pair(self):
        self.args.install = UID
        self.apps.side_effect = [[], [APP], [APP], [APP]]
        flash.run(self.args)
        self.assertEqual(flash.pair(APP.uid), UID)
        self.assertEqual(self.dev.ops[-1], 0xa2)
        self.assertEqual(self.dev.data, self.data + b'\xff'*(-len(self.data) % 8))
        self.assertEqual(self.dev.sectors, 10)
        self.io.enter_dfu.assert_not_called()

    def test_normal_update(self):
        self.args.port = APP.port
        self.update()
        self.assertEqual(self.dev.verified, len(self.dev.data))
        self.io.enter_dfu.assert_called_once_with()
        self.io.status.assert_called_once_with()
        self.assertEqual(len(self.io.mock_calls), 2)

    def test_resume(self):
        flash.pair(APP.uid, UID)
        self.args.resume = APP.uid
        flash.run(self.args)
        self.io.enter_dfu.assert_not_called()
        self.assertEqual(self.dev.ops[-1], 0xa2)

    def test_unpaired(self):
        self.args.update = True
        self.roms.return_value = []
        with self.assertRaisesRegex(RuntimeError, 'No pairing'):
            flash.run(self.args)
        self.io.enter_dfu.assert_not_called()

    def test_wrong_app_ambiguous_or_already_in_isp(self):
        self.args.update = True
        with self.assertRaisesRegex(RuntimeError, 'Disconnect'):
            flash.run(self.args)
        self.roms.return_value = []
        for apps in ([], [APP, APP]):
            self.apps.return_value = apps
            with self.assertRaisesRegex(RuntimeError, 'Expected one'):
                flash.run(self.args)
        self.io.enter_dfu.assert_not_called()

    def test_wrong_port(self):
        self.dev.port_numbers = (1, 3)
        with self.assertRaisesRegex(RuntimeError, 'Wrong ROM port'):
            self.update()
        self.assertFalse(self.dev.ops)

    def test_multiple_roms(self):
        self.roms.return_value = [self.dev, self.dev]
        with self.assertRaisesRegex(RuntimeError, 'Multiple'):
            flash.wait_rom()

    def test_bad_image_before_dfu(self):
        (self.root/'cam_io_d.bin').write_bytes(self.data[:-1])
        with self.assertRaisesRegex(RuntimeError, 'SHA256'):
            self.update()
        for bad in (flash.HEADER, flash.HEADER+bytes(1024), bytes(1024), self.data + bytes(63488)):
            self.build(bad)
            with self.assertRaisesRegex(RuntimeError, 'image or size'):
                flash.run(self.args)
        self.io.enter_dfu.assert_not_called()

    def test_pre_erase_checks(self):
        for key, value in (('model', b'\x51\x23'), ('bad', 0xa3), ('bad', 0xa7),
                           ('cfg', ROM.cfg[:2]+b'\xff'+ROM.cfg[3:]),
                           ('cfg', ROM.cfg[:10]+b'\xfe'+ROM.cfg[11:]),
                           ('cfg', ROM.cfg[:-1]+b'\xff')):
            with self.subTest(key=key, value=value):
                self.dev = ROM()
                setattr(self.dev, key, value)
                with self.assertRaises(RuntimeError):
                    self.update()
                self.assertNotIn(0xa4, self.dev.ops)

    def test_wrong_isp_uid(self):
        with self.assertRaisesRegex(RuntimeError, 'Unexpected ISP UID'):
            flash.ISP(self.dev).flash(self.data, '1234567890ABCDEF')
        self.assertNotIn(0xa4, self.dev.ops)

    def test_protocol_errors(self):
        for response in (b'', b'\xa1\x03\x01\x00\x00', b'\xa1\x00\x02\x00\x00', b'\xa6\x00\x01\x00\x00'):
            with patch.object(self.dev, 'read', return_value=response):
                with self.assertRaisesRegex(RuntimeError, 'Bad ISP reply'):
                    flash.ISP(self.dev).identify()

    def test_erase_write_or_verify_failure_no_reboot(self):
        for op in (0xa4, 0xa5, 0xa6):
            self.dev = ROM()
            self.dev.bad = op
            with self.assertRaises(RuntimeError):
                self.update()
            self.assertEqual(self.dev.ops[-1], op)
            self.assertNotIn(0xa2, self.dev.ops)

    def test_wrong_uid_after_reboot(self):
        self.apps.side_effect = [[APP], [APP], [replace(APP, uid='1'*24)]]
        with self.assertRaisesRegex(RuntimeError, 'Unexpected application UID'):
            self.update()

    def test_relay_or_motion_after_reboot_fails(self):
        for active in (replace(IDLE, armed=1), replace(IDLE, relays=2), replace(IDLE, pan_us=1500)):
            self.dev = ROM()
            self.io.status.return_value = active
            self.io.stop.reset_mock()
            with self.assertRaisesRegex(RuntimeError, 'Expected idle'):
                self.update()
            self.io.stop.assert_called_once_with()

    def test_boundary_sizes(self):
        for size, sectors in ((256, 8), (8192, 8), (8193, 9), (63488, 62)):
            dev = ROM()
            flash.ISP(dev).flash(flash.HEADER + bytes(size-16), UID)
            self.assertEqual(dev.sectors, sectors)
            self.assertEqual(dev.verified, (size+7)//8 * 8)


if __name__ == '__main__':
    unittest.main()
