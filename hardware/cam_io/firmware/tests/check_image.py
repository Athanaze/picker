"""Static checks on the exact binary, also used by the USB installer."""
from pathlib import Path
import struct
import sys

def inspect(data):
    if len(data) < 192 or len(data) > 65536:
        raise ValueError('image is outside the 64 KiB flash')
    vectors = struct.unpack_from('<48I',data)
    if vectors[0] != 0x20004000:
        raise ValueError('wrong initial stack pointer')
    if any(not (x & 1 and 0x080000c0 <= x < 0x08000000+len(data)) for x in vectors[1:]):
        raise ValueError('exception table outside Thumb code')
    if len(set(vectors[i] for i in (1,3,15,47))) != 4:
        raise ValueError('reset, fault, timebase and USB must have their own vectors')
    descriptor = data.find(bytes.fromhex('12010002ef020140feca0140'))
    if b'Picker Cam IO' not in data or descriptor < 0 or descriptor+18 > len(data):
        raise ValueError('missing camera identity')
    # The original bcdDevice 1.00 release cannot re-enter DFU on command.
    if struct.unpack_from('<H', data, descriptor+12)[0] < 0x0101:
        raise ValueError('Refusing a legacy image without remote update support')
    print(f'OK {len(data)} B, valid Cortex-M0 vector table and USB identity')

if __name__ == '__main__':
    inspect(Path(sys.argv[1]).read_bytes())
