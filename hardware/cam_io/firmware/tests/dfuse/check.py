#!/usr/bin/env python3
"""Run the installer against dfu-util 0.11 with a file-backed USB test double."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import flash

URL = 'https://dfu-util.sourceforge.net/releases/dfu-util-0.11.tar.gz'
SHA256 = 'b4b53ba21a82ef7e3d4c47df2952adf5fa494f499b6b0b57c58c5d04ae8ff19e'
UID = '230037001252503548313720'
PAGE = 2048


def build(archive):
    if archive is None:
        archive = Path('source.tar.gz')
        subprocess.run(['curl', '-fsSL', '--retry', '3', URL, '-o', archive], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError('Wrong dfu-util 0.11 source digest')
    with tarfile.open(archive, 'r:gz') as source:
        for entry in source:
            name = Path(entry.name)
            if entry.isfile() and name.parent == Path('dfu-util-0.11/src') and name.suffix in ('.h', '.c'):
                Path(name.name).write_bytes(source.extractfile(entry).read())
    # Minimal Linux config. Use only the USB header search path, never -lusb.
    Path('config.h').write_text(
        '#define PACKAGE_STRING "dfu-util 0.11 (mock USB)"\n#define PACKAGE_BUGREPORT "test"\n'
        '#define HAVE_UNISTD_H 1\n#define HAVE_NANOSLEEP 1\n#define HAVE_ERR 1\n')
    flags = subprocess.check_output(['pkg-config', '--cflags-only-I', 'libusb-1.0'], text=True)
    subprocess.run(['cc', '-std=gnu11', '-I.', '-DHAVE_CONFIG_H', *shlex.split(flags),
                    'main.c', 'dfu_load.c', 'dfu_util.c', 'dfuse.c', 'dfuse_mem.c', 'dfu.c',
                    'dfu_file.c', 'quirks.c', HERE/'mock_usb.c', '-o', 'mock-dfu-util'], check=True)
    if 'libusb' in subprocess.check_output(['readelf', '-d', 'mock-dfu-util'], text=True):
        raise RuntimeError('Unexpected link to host USB library')


def exercise(data, corrupt):
    Path('memory.bin').write_bytes(bytes(65536))
    Path('trace.txt').write_text('')
    if corrupt:
        os.environ['MOCK_CORRUPT'] = '1'
    else:
        os.environ.pop('MOCK_CORRUPT', None)
    path, number = flash.target(flash.listing())
    assert (path, number) == ('2-1.3', '7')
    try:
        result = flash.program(path, number, UID, data)
    except ValueError as e:
        if not corrupt or 'Readback mismatch' not in str(e):
            raise
    else:
        assert result == UID and not corrupt, 'Failed to reject corrupt readback'

    pages = range(0, len(data), PAGE)
    written = len(pages) * PAGE
    assert Path('memory.bin').read_bytes() == data.ljust(written, b'\xff').ljust(65536, b'\0')
    expected = ['read 1ffff6a4 300']
    for op in ('erase', 'write', 'read'):
        for offset in pages:
            length = min(PAGE, len(data)-offset) if op == 'write' else PAGE
            expected.append(f'{op} {0x08000000+offset:08x} {length}')
    if not corrupt:
        expected.append('leave 08000000 0')
    actual = Path('trace.txt').read_text().splitlines()
    assert actual == expected, (actual, expected)
    print('PASS', 'corruption blocked LEAVE' if corrupt else 'verified image and one LEAVE', flush=True)


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) > 2:
        sys.exit('Usage: python3 tests/dfuse/check.py [dfu-util-0.11.tar.gz]')
    archive = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else None
    original = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            build(archive)
            os.environ['PATH'] = tmp  # No system dfu-util fallback.
            flash.DFU[0] = str(Path('mock-dfu-util').resolve())
            image = flash.image()
            exercise(image, corrupt=False)
            exercise(image, corrupt=True)
        finally:
            os.chdir(original)
