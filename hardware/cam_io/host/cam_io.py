#!/usr/bin/env python3
"""Linux USB CDC host for the Picker camera arm. No background heartbeat."""
import argparse
from dataclasses import asdict, dataclass
import fcntl
import json
import os
from pathlib import Path
import select
import sys
import termios
import time
import tty


CAUSE = ('OK', 'BAD_FRAME', 'BAD_RANGE', 'NO_CONFIG', 'NO_POWER', 'END_STOP',
         'NOT_ARMED', 'TIMEOUT', 'LINK_LOST', 'BUSY')


@dataclass(frozen=True)
class State:
    result: int
    fault: int
    power: int
    armed: int
    closed: int
    active: int
    tripped: int
    pan_us: int
    tilt_us: int
    relays: int

    def __str__(self):
        return json.dumps(dict(asdict(self), reason=CAUSE[self.fault]))

    def require_idle(self):
        if self.fault or self.armed or self.pan_us or self.tilt_us or self.relays:
            raise RuntimeError(f'Expected idle, fault-free outputs, got {self}')


class Rejected(RuntimeError):
    def __init__(self, state):
        self.state = state
        super().__init__(f'{CAUSE[state.result]} {state}')


@dataclass(frozen=True)
class Device:
    port: Path
    path: str  # Linux USB bus-port topology, unchanged across DFU re-enumeration.
    uid: str


def devices(tty_root=Path('/sys/class/tty'), dev_root=Path('/dev')):
    """Discover the application by USB descriptors, even if tty numbers change."""
    for tty_path in tty_root.glob('ttyACM*'):
        try:
            for node in (tty_path/'device').resolve().parents:
                if (node/'idVendor').is_file():
                    if all((node/key).read_text().strip() == val
                           for key, val in [('idVendor', 'cafe'), ('idProduct', '4001'),
                                            ('product', 'Picker Cam IO')]):
                        yield Device(dev_root/tty_path.name, node.name,
                                     (node/'serial').read_text().strip())
                    break
        except FileNotFoundError:
            continue  # A device disappeared or omits a descriptor.


def discover():
    ports = [str(d.port) for d in devices()]
    if len(ports) != 1:
        raise RuntimeError(f'Expected one Picker Cam IO, found {ports}. Specify --port.')
    return ports[0]


class CamIO:
    """Use one owner and one thread. A failed transaction terminates the session."""
    def __init__(self, port=None):
        self.port = port
        self.fd = None
        self.owns = False

    def __enter__(self):
        self.fd = os.open(self.port or discover(), os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            tty.setraw(self.fd)
            a = termios.tcgetattr(self.fd)
            a[2] |= termios.HUPCL | termios.CLOCAL | termios.CREAD
            a[4] = a[5] = termios.B115200
            termios.tcsetattr(self.fd, termios.TCSAFLUSH, a)
            self.status()  # demand a CAM1 response before any control command
        except BaseException:
            self._close()
            raise
        return self

    def _close(self):
        if self.fd is not None:
            os.close(self.fd)
        self.fd = None
        self.owns = False

    def __exit__(self, exc, value, tb):
        try:
            if self.owns:
                self.stop()
        finally:
            self._close()

    def _exchange(self, command, *values):
        if self.fd is None:
            raise RuntimeError('Disconnected')
        if any(type(n) != int or not 0 <= n <= 2500 for n in values):
            raise ValueError('Expected unsigned integers in 0..2500')
        data = (' '.join([command, *map(str,values)])+'\n').encode()
        deadline = time.monotonic() + 0.15
        reply = b''
        try:
            while data:
                if not select.select([], [self.fd], [], max(0, deadline-time.monotonic()))[1]:
                    raise TimeoutError('USB write timeout')
                data = data[os.write(self.fd,data):]
            while not reply.endswith(b'\n'):
                if not select.select([self.fd], [], [], max(0, deadline-time.monotonic()))[0]:
                    raise TimeoutError('USB reply timeout')
                buf = os.read(self.fd,64)
                if not buf or len(reply)+len(buf)>64:
                    raise RuntimeError('Missing or oversized reply')
                reply += buf
            parts = reply[:-1].split(b' ')
            if len(parts)!=11 or parts[0]!=b'CAM1' or not all(p.isdigit() for p in parts[1:]):
                raise RuntimeError(f'Unexpected USB reply {reply!r}')
            state = State(*map(int,parts[1:]))
            if any(x>m for x,m in zip(asdict(state).values(), (9,9,1,1,255,255,255,2500,2500,3))):
                raise RuntimeError('Invalid response range')
        except BaseException:
            self._close()  # discard framing after a timeout. DTR drops on last close.
            raise
        if state.result:
            self.owns = False  # the MCU disarms on rejection
            raise Rejected(state)
        return state

    def status(self):
        return self._exchange('GET')

    def configure(self, enabled=255, nc=0, trip=0, pan_limits=(1000,2000), tilt_limits=(1000,2000)):
        lo1, hi1 = pan_limits
        lo2, hi2 = tilt_limits
        state = self._exchange('CFG', enabled,nc,trip,lo1,hi1,lo2,hi2)
        self.owns = True
        return state

    def arm(self):
        return self._exchange('ARM')

    def set(self, pan_us=0, tilt_us=0, relays=0):
        return self._exchange('SET', pan_us,tilt_us,relays)

    def stop(self):
        state = self._exchange('STOP')
        self.owns = False
        return state

    def enter_dfu(self):
        """Disarm and request ROM mode. Only the installer should do this."""
        self.stop().require_idle()
        self._exchange('DFU').require_idle()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', help='Explicit port, e.g. /dev/serial/by-id/...')
    actions = p.add_subparsers(dest='action', required=True)
    actions.add_parser('status', help='Read once')
    actions.add_parser('watch', help='Poll at 10 Hz until interrupted')
    actions.add_parser('stop', help='Disarm an idle port')
    drive = actions.add_parser('drive', help='Bounded bench test, STOP on exit')
    drive.add_argument('--seconds', type=float, required=True)
    for name in ('pan','tilt'):
        drive.add_argument(f'--{name}-us', type=int, default=0, help='0 disables this PWM')
        drive.add_argument(f'--{name}-limits', type=int, nargs=2, default=[1000,2000])
    for name in ('enabled','nc','trip','relays'):
        drive.add_argument('--'+name, type=lambda s: int(s,0), default=255 if name=='enabled' else 0)
    a = p.parse_args(argv)
    if a.action == 'drive' and not 0 < a.seconds <= 60:
        p.error('Expected 0 < seconds <= 60')
    with CamIO(a.port) as io:
        if a.action == 'watch':
            while True:
                print(io.status(), flush=True)
                time.sleep(.1)
        elif a.action == 'status':
            print(io.status())
        elif a.action == 'stop':
            print(io.stop())
        else:
            io.configure(a.enabled, a.nc, a.trip, a.pan_limits, a.tilt_limits)
            io.arm()
            end = time.monotonic()+a.seconds
            first = True
            while time.monotonic()<end:
                state = io.set(a.pan_us,a.tilt_us,a.relays)
                if first:
                    print(state, flush=True)
                    first = False
                time.sleep(max(0,min(.05,end-time.monotonic())))
            print(io.stop())


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, RuntimeError) as e:
        sys.exit(str(e))
