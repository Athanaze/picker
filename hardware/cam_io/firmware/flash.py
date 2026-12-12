#!/usr/bin/env python3
"""Inspect a single ST ROM DFU part. Explicit --write downloads and reads back."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'tests'))
from check_image import inspect


def target(listing):
    alts = [line for line in listing.splitlines()
            if 'Found DFU: [0483:df11]' in line and 'alt=0,' in line]
    if len(alts) != 1:
        raise ValueError('Connect exactly one ST board in DFU mode and disconnect all others')
    path = re.search(r'path="([0-9.-]+)"', alts[0])
    flash = re.search(r'@Internal Flash\s*/0x08000000/0*(\d+)\*0*(\d+)Kg"',alts[0], re.I)
    if not path or not flash or int(flash[1])*int(flash[2]) != 64:
        raise ValueError('Expected 64 KiB ST internal flash. Check the part and ROM map.')
    return path[1]


def image():
    path = ROOT/'release'/'cam_io.bin'
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != (path.parent/'SHA256SUMS').read_text().split()[0]:
        raise ValueError('Binary hash mismatch')
    inspect(data)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write', action='store_true', help='Only after isolating the Cam IO board')
    a = p.parse_args()
    data = image()
    base = ['dfu-util','-d',',0483:df11']
    listing = subprocess.check_output([*base,'-l'], stderr=subprocess.STDOUT,text=True)
    print(listing)
    device = [*base,'-p',target(listing),'-a','0']
    if not a.write:
        print('DFU detected. No write requested.')
        return
    with tempfile.TemporaryDirectory() as td:
        src = Path(td)/'firmware.bin'
        dst = Path(td)/'readback.bin'
        src.write_bytes(data)
        subprocess.run([*device,'-s','0x08000000','-D',src],check=True)
        subprocess.run([*device,'-s',f'0x08000000:{len(data)}','-U',dst],check=True)
        if dst.read_bytes() != data:
            raise ValueError('Readback mismatch. Stay in DFU.')
    print('Flash readback matches. Release BOOT and press RESET.')

if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
