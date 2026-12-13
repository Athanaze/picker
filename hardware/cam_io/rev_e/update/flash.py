#!/usr/bin/env python3
"""Linux USB updater for Picker Cam IO Rev E2, CH32X035G8R6 only."""
import argparse
import errno
import hashlib
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / 'host'))
from cam_io import CamIO, devices

BUILD = ROOT / 'firmware' / 'build'
STATE = Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state') / 'picker-cam-io'
HEADER = bytes.fromhex('6f000001') + b'CAMD-X035G8R'
DESCRIPTOR = bytes.fromhex('12010002ef020140feca0140000201020301')
MAX_SIZE = 62 * 1024
ISP_IDS = {(0x4348, 0x55e0), (0x1a86, 0x55e0)}
WAIT = 12


def check(condition, error):
    if not condition:
        raise RuntimeError(error)


def checked_uid(uid, size):
    check(re.fullmatch('[0-9A-F]{%d}' % size, uid) and uid not in ('F'*size, '0'*size),
          f'Invalid {size}-digit UID {uid!r}')
    return uid


def image():
    # Keep these same bytes in RAM through both passes. No mutable file reread.
    data = (BUILD/'cam_io_d.bin').read_bytes()
    expected = hashlib.sha256(data).hexdigest() + '  cam_io_d.bin'
    check(expected in (BUILD/'SHA256SUMS').read_text().splitlines(), 'Image SHA256 mismatch')
    check(1024 <= len(data) <= MAX_SIZE and len(data) % 4 == 0
          and data.startswith(HEADER) and DESCRIPTOR in data, 'Wrong Rev E2 image or size')
    print(f'Checked {len(data)} bytes, {expected}')
    return data


def apps():
    for board in devices():
        try:
            # Rev C shares the same product name and VID:PID.
            version = (Path('/sys/bus/usb/devices')/board.path/'bcdDevice').read_text().strip()
        except FileNotFoundError:
            continue
        if version == '0200':
            yield board


def roms():
    import usb.core
    return list(usb.core.find(find_all=True, custom_match=lambda d:
                              (d.idVendor, d.idProduct) in ISP_IDS))


def topology(dev):
    check(dev.bus and dev.port_numbers, 'USB port topology unavailable')
    return str(dev.bus) + '-' + '.'.join(map(str, dev.port_numbers))


def wait_rom(path=None):
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        found = roms()
        check(len(found) <= 1, 'Multiple WCH ROM devices connected')
        if found:
            actual = topology(found[0])
            check(path is None or actual == path, f'Wrong ROM port {actual}, expected {path}')
            return found[0]
        time.sleep(0.1)
    raise RuntimeError('Timed out waiting for WCH ROM')


class ISP:
    """One claimed USB interface from read-only identification to reset.

    WCH ISP v2, limited to commands A1..A7. See README for protocol references.
    """
    def __init__(self, dev):
        self.dev = dev

    def __enter__(self):
        import usb.util
        try:
            # Linux can enumerate the ROM before udev applies plugdev permissions.
            # Only retry opening, never replay an erase or a program command.
            deadline = time.monotonic() + 3
            while True:
                try:
                    cfg = self.dev.get_active_configuration()
                    break
                except OSError as error:
                    if error.errno != errno.EACCES or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)
            bulk = {ep.bEndpointAddress for ep in cfg[(0, 0)]
                    if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK}
            check({2, 0x82} <= bulk, 'Unexpected ISP bulk endpoints')
            usb.util.claim_interface(self.dev, 0)
        except BaseException:
            usb.util.dispose_resources(self.dev)
            raise
        return self

    def __exit__(self, *args):
        import usb.util
        usb.util.dispose_resources(self.dev)

    def request(self, op, payload, timeout=5000):
        packet = struct.pack('<BH', op, len(payload)) + payload
        check(self.dev.write(2, packet, timeout) == len(packet), 'Short ISP write')
        raw = bytes(self.dev.read(0x82, 64, timeout))
        valid_status = (0, 0x82) if op in (0xa1, 0xa7) else (0,)
        check(len(raw) >= 5 and raw[0] == op and raw[1] in valid_status
              and int.from_bytes(raw[2:4], 'little') == len(raw)-4,
              f'Bad ISP reply to {op:#04x}: {raw.hex()}')
        return raw[4:]

    def identify(self):
        model = self.request(0xa1, b'\0\0MCU ISP & WCH.CN')
        check(model == b'\x5b\x23', f'Expected CH32X035G8R6 (5b23), got {model.hex()}')
        cfg = self.request(0xa7, b'\x1f\0')
        check(len(cfg) == 26 and cfg[15] == 2, 'Unknown WCH ROM version or config layout')
        check(cfg[2] == 0xa5 and cfg[10:14] == b'\xff'*4,
              'Read or write protection detected. Refusing to change option bytes')
        words = struct.unpack('<4H', cfg[18:])
        check(sum(words[:3]) & 65535 == words[3], 'ISP UID checksum mismatch')
        uid = checked_uid(cfg[18:].hex().upper(), 16)
        print('CH32X035G8R6 ISP', uid, 'ROM', '.'.join(map(str, cfg[15:18])))
        return uid

    def ack(self, op, payload, expected=0, timeout=5000):
        result = self.request(op, payload, timeout)[0]
        check(result == expected, f'ISP {op:#04x} failed with {result:#04x}')

    def flash(self, data, expected):
        check(0 < len(data) <= MAX_SIZE, 'Invalid program length')
        uid = self.identify()
        check(uid == expected, f'Unexpected ISP UID, expected {expected}')
        total = sum(bytes.fromhex(uid))
        key = bytes([total & 255]*7 + [(total + 0x5b) & 255])
        padded = data + b'\xff'*(-len(data) % 8)
        encoded = bytes(b ^ key[i % 8] for i, b in enumerate(padded))
        for op in (0xa5, 0xa6):
            self.ack(0xa3, bytes(30), sum(key) & 255)
            if op == 0xa5:
                sectors = max(8, (len(encoded)+1023)//1024)
                self.ack(0xa4, struct.pack('<I', sectors), timeout=10000)
            for i in range(0, len(encoded), 56):
                prefix = struct.pack('<IB', i, (len(encoded)-i) & 255)
                self.ack(op, prefix + encoded[i:i+56])
            if op == 0xa5:
                self.ack(op, struct.pack('<IB', len(encoded), 0))
        print('ROM verified every block. Waiting for the idle application.')
        try:
            self.ack(0xa2, b'\x01', timeout=500)
        except OSError:
            # Some ROMs detach during reboot. Success still requires live CAM1 below.
            pass


def wait_idle(path, uid):
    deadline = time.monotonic() + WAIT
    last = None
    while time.monotonic() < deadline:
        for dev in apps():
            if dev.path == path:
                checked_uid(dev.uid, 24)
                check(not uid or uid == dev.uid, 'Unexpected application UID after reboot')
                try:
                    with CamIO(str(dev.port)) as io:
                        check(dev in apps(), 'Application changed while opening serial port')
                        state = io.status()
                        if state.armed or state.pan_us or state.tilt_us or state.relays:
                            try:
                                io.stop()  # still fail against the original status
                            except OSError as error:
                                raise RuntimeError(f'Active outputs after reboot, STOP failed: {state}') from error
                        state.require_idle()
                except OSError as error:
                    last = error
                    continue
                check(dev in apps(), 'USB device changed during health check')
                return dev.uid
        time.sleep(0.1)
    raise RuntimeError(f'No healthy Rev E2 application on {path}, last error {last}')


def pair(uid, isp_uid=None):
    # The application ESIG UID is 96 bits. The ROM returns a different 64-bit record.
    path = STATE / checked_uid(uid, 24)
    if path.exists():
        known = checked_uid(path.read_text().strip(), 16)
        check(isp_uid is None or known == isp_uid, 'Conflicting UID pairing')
        return known
    check(isp_uid, f'No pairing at {path}. Restore the original pairing or install in isolation')
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=STATE) as f:
        f.write((isp_uid + '\n').encode())
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, path)


def run(args):
    if args.check_image:
        image()
        return
    if not (args.install or args.update or args.resume):
        print('Inspection only. No reset or writes.')
        for board in apps():
            print('Rev E2 application', board.uid, board.path, board.port)
        for dev in roms():
            print('WCH ROM on', topology(dev))
            with ISP(dev) as isp:
                isp.identify()
        return

    data = image()
    path = uid = None
    if args.update:
        check(not roms(), 'Disconnect other WCH ROM devices before updating')
        candidates = [d for d in apps() if not args.port or d.port == args.port.resolve()]
        check(len(candidates) == 1, 'Expected one Rev E2 application. Check --port')
        board, = candidates
        uid, path = board.uid, board.path
        expected = pair(uid)
        with CamIO(str(board.port)) as io:
            check(board in apps(), 'Application changed while opening serial port')
            io.enter_dfu()
    elif args.resume:
        uid = args.resume.upper()
        expected = pair(uid)
    else:
        expected = checked_uid(args.install.upper(), 16)
        check(not list(apps()), 'Isolate one Rev E2 board for initial installation')

    dev = wait_rom(path)
    path = topology(dev)
    with ISP(dev) as isp:
        isp.flash(data, expected)
    uid = wait_idle(path, uid)
    pair(uid, expected)
    print(f'Idle application {uid} on {path}, paired with ISP {expected}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check-image', action='store_true', help='validate without USB access')
    mode.add_argument('--install', metavar='ISP_UID', help='erase and pair an isolated board in ISP')
    mode.add_argument('--update', action='store_true', help='stop, enter ROM, erase and update')
    mode.add_argument('--resume', metavar='APP_UID', help='retry an update already in ROM')
    parser.add_argument('--port', type=Path, help='select the application for --update')
    args = parser.parse_args()
    if args.port and not args.update:
        parser.error('--port requires --update')
    try:
        run(args)
    except (RuntimeError, OSError, ImportError, ValueError) as error:
        sys.exit(f'Update stopped: {error}')


if __name__ == '__main__':
    main()
