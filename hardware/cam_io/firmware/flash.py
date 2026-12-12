#!/usr/bin/env python3
"""Inspect ST DFU, install on an isolated board or update running Cam IO over USB."""
import argparse
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT/'tests'), str(ROOT.parent/'host')]
from cam_io import CamIO, Rejected, devices
from check_image import inspect

TTY = Path('/sys/class/tty')
DEV = Path('/dev')
WAIT = 10.0
POLL = 0.1
DFU = ['dfu-util', '-d', ',0483:df11']  # DFU mode only, never detach a runtime device.
FOUND = 'Found DFU: [0483:df11]'
DENIED = 'Cannot open DFU device 0483:df11'


def listing():
    return subprocess.check_output([*DFU, '-l'], stderr=subprocess.STDOUT,
                                   text=True, timeout=5)


def target(listing):
    """Check the complete listing before selecting a device. A map alone is insufficient."""
    rows = [line for line in listing.splitlines() if line.startswith(FOUND)]
    flash = [line for line in rows if 'alt=0,' in line]
    if DENIED in listing or len(flash) != 1:
        raise ValueError('Expected exactly one accessible STM32 in DFU. Check permissions and other boards.')
    path = re.search(r'path="(\d+-\d+(?:\.\d+)*)"', flash[0])
    devnum = re.search(r'devnum=(\d+),', flash[0])
    if not path or not devnum or any(f'path="{path[1]}"' not in line or
                                     f'devnum={devnum[1]},' not in line for line in rows):
        raise ValueError('Missing or ambiguous DFU device identity')
    # The ROM may advertise the maximum family density. Always read the actual
    # size from the chip before erasing even a single page.
    if not re.search(r'@Internal Flash\s*/0x08000000/0*(32|64)\*0*2Kg"', flash[0], re.I):
        raise ValueError('Expected STM32F072 internal flash map with 2 KiB pages')
    return path[1], devnum[1]


def image():
    path = ROOT/'release'/'cam_io.bin'
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if (path.parent/'SHA256SUMS').read_text().strip() != f'{digest}  cam_io.bin':
        raise ValueError('Binary hash mismatch')
    inspect(data)
    return data


def request_dfu(port):
    before = listing()
    if FOUND in before or DENIED in before:
        raise ValueError('An STM32 is already in DFU. Refusing to start an update.')
    matches = [d for d in devices(TTY, DEV) if port is None or d.port.samefile(port)]
    if len(matches) != 1:
        raise RuntimeError('Expected one Picker Cam IO application. Select it with --port.')
    app = matches[0]
    if not re.fullmatch(r'[0-9A-F]{24}', app.uid) or app.uid in ('0'*24, 'F'*24):
        raise ValueError('Missing or invalid Cam IO UID')
    print(f'Requesting DFU on {app.port} (USB {app.path}, UID {app.uid})', flush=True)
    with CamIO(app.port) as io:
        io.enter_dfu()
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        time.sleep(POLL)
        current = listing()
        if FOUND in current:
            path, number = target(current)
            if path != app.path:
                raise ValueError(f'DFU appeared at USB {path}, expected {app.path}')
            return path, number, app.uid
    raise TimeoutError(f'DFU did not appear at USB {app.path}. Check dfu-util access.')


def silicon_id(block):
    # AN2606 tables 3, 239 and STM32F072xB CMSIS UID_BASE, FLASHSIZE_BASE.
    # Read UID words in the same order as the application's USB descriptor.
    if len(block) != 300 or block[2] != 0xa1 or struct.unpack_from('<H', block, 0x128)[0] != 64:
        raise ValueError('Expected F072 ROM ID 0xA1 and 64 KiB flash signature')
    uid = ''.join(f'{word:08X}' for word in struct.unpack_from('<III', block, 0x108))
    if uid in ('0'*24, 'F'*24):
        raise ValueError('Invalid silicon UID')
    return uid


def dfu_file(image):
    # Standard DFU 1.0 suffix for the temporary transfer file. The utility
    # strips these 16 bytes, including the uncomplemented CRC, before writing.
    payload = image + struct.pack('<4H3sB', 0xffff, 0xdf11, 0x0483, 0x0100, b'UFD', 16)
    return payload + struct.pack('<I', zlib.crc32(payload) ^ 0xffffffff)


def program(path, number, expected_uid, data):
    device = [*DFU, '-p', path, '-n', number, '-a', '0', '-s']
    with tempfile.TemporaryDirectory() as td:
        signature = Path(td)/'identity.bin'
        src = Path(td)/'firmware.bin'
        dst = Path(td)/'readback.bin'
        # AN3156 §4.1 permits system memory reads. dfu-util needs :force only
        # for this bounded upload outside the advertised flash descriptor.
        subprocess.run([*device, '0x1ffff6a4:force:300', '-U', signature], check=True, timeout=10)
        uid = silicon_id(signature.read_bytes())
        if expected_uid is not None and uid != expected_uid:
            raise ValueError('DFU silicon UID does not match Cam IO. Refusing to erase.')
        print(f'USB {path} UID {uid} verified. Writing {len(data)} bytes.', flush=True)
        src.write_bytes(dfu_file(data))
        subprocess.run([*device, '0x08000000', '-D', src], check=True, timeout=60)
        # Read whole pages to keep the upload block stride constant.
        length = (len(data) + 2047) // 2048 * 2048
        subprocess.run([*device, f'0x08000000:{length}', '-U', dst], check=True, timeout=30)
        if dst.read_bytes() != data.ljust(length, b'\xff'):
            raise ValueError('Readback mismatch. Staying in DFU.')
    # dfu-util 0.11 DfuSe command mode. Leave without rewriting any bytes.
    print('Readback verified. Starting application.', flush=True)
    subprocess.run([*device, '0x08000000:leave'], check=True, timeout=10)
    return uid


def check_application(path, uid):
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        time.sleep(POLL)
        for app in devices(TTY, DEV):
            if app.path != path:
                continue
            if app.uid != uid:
                raise ValueError('Unexpected application UID after flashing')
            try:
                with CamIO(app.port) as io:
                    status = io.status()
            except (FileNotFoundError, PermissionError):
                continue  # udev may still be creating the tty and applying permissions.
            status.require_idle()
            print(f'Cam IO {uid} is idle on {app.port}. {status}')
            return
    raise TimeoutError(f'No accessible Cam IO application returned on USB {path} after flashing')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='First install or recovery in isolated ROM DFU')
    mode.add_argument('--update', action='store_true', help='Unattended update from the Cam IO application')
    mode.add_argument('--resume', metavar='UID', type=str.upper,
                      help='Reinstall only on the known camera UID still in ROM DFU after interruption')
    p.add_argument('--port', help='Select an application tty or by-id symlink for --update')
    args = p.parse_args(argv)
    if args.port is not None and not args.update:
        p.error('--port requires --update')
    if args.resume is not None and not re.fullmatch(r'[0-9A-F]{24}', args.resume):
        p.error('Expected the 24-digit hexadecimal application UID saved before the interruption')
    data = image()
    if args.update:
        path, number, expected_uid = request_dfu(args.port)
    else:
        current = listing()
        print(current)
        path, number = target(current)
        if not args.write and not args.resume:
            print('DFU detected. No write requested.')
            return
        expected_uid = args.resume  # Only --write relies on physical identification.
    uid = program(path, number, expected_uid, data)
    check_application(path, uid)


if __name__ == '__main__':
    try:
        main()
    except Rejected as e:
        if e.state.result == 1:
            sys.exit('The application rejected the command. Older firmware needs a one-time BOOT install.')
        sys.exit(str(e))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        sys.exit(str(e))
