#!/usr/bin/env python3
"""Read-only CAM1 checks after USB installation. Disconnect J2, servos and loads."""
import argparse
import re
import sys
import time

from cam_io import CamIO, devices


def select_board(uid):
    found = [board for board in devices() if board.uid.upper() == uid]
    if len(found) != 1:
        raise RuntimeError('Expected exactly one application with the requested UID')
    return found[0]


def observe(io):
    state = io.status()
    state.require_idle()
    if state.power:
        raise RuntimeError('Servo power detected. Disconnect J2 before this USB-only test.')
    return state.closed


def stable(io, allowed, expected, *, pause=time.sleep, clock=time.monotonic):
    deadline = clock() + 30
    count = 0
    while clock() < deadline:
        closed = observe(io)
        if closed & ~allowed:
            raise RuntimeError(f'Unexpected input on closed-contact mask 0x{closed:02X}')
        count = count + 1 if closed == expected else 0
        if count == 5:
            return
        pause(.05)
    raise RuntimeError(f'Timeout waiting for stable contact mask 0x{expected:02X}')


def check(io, switch, *, emit=print, pause=time.sleep):
    bit = 1 << (switch-1) if switch else 0
    stable(io, bit, bit, pause=pause)
    emit('PASS idle over USB, no servo power reported')
    if not switch:
        return
    emit(f'Press S{switch} on J{switch+6} and hold until prompted.')
    stable(io, bit, 0, pause=pause)
    emit(f'Release S{switch}.')
    stable(io, bit, bit, pause=pause)
    emit(f'PASS S{switch} closed → open → closed. No other input reported closed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--uid', required=True, help='24-digit hexadecimal application UID')
    parser.add_argument('--switch', type=int, choices=range(1,9),
                        help='One NC switch connected, released. Leave remaining ports empty.')
    args = parser.parse_args()
    uid = args.uid.upper()
    if not re.fullmatch('[0-9A-F]{24}',uid):
        parser.error('Use the application UID printed after installation')
    target = select_board(uid)
    with CamIO(str(target.port)) as io:
        if select_board(uid) != target:
            raise RuntimeError('Device changed while opening the port')
        check(io,args.switch)


if __name__ == '__main__':
    try:
        main()
    except (OSError,ValueError,RuntimeError) as exc:
        sys.exit(str(exc))
