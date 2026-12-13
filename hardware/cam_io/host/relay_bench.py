#!/usr/bin/env python3
"""Preview or run a bounded K1/K2 restart test with resistive dummy loads only."""
import argparse
import re
import sys
import time

from cam_io import CamIO, devices


def steps(prime):
    if not 1 <= prime <= 60:
        raise ValueError("Choose 1..60 seconds for the initial interval")
    return [(3, prime), (1, 1), (3, 1), (2, 1), (3, 1)]


def select_camera(uid):
    matches = [d for d in devices() if d.uid.upper() == uid.upper()]
    if len(matches) != 1:
        raise RuntimeError("Expected exactly one application with the specified camera UID")
    return matches[0]


def exercise(io, prime, emit, clock=time.monotonic, pause=time.sleep):
    """Run within a CamIO context. Failed transactions close the session."""
    plan = steps(prime)
    initial = io.status()
    initial.require_idle()
    if not initial.power:
        raise RuntimeError("The servo rail monitor must report stable power before the relay test")
    # Empty servo and switch connectors. No PWM command is ever generated.
    io.configure(enabled=0)
    io.arm()
    start = clock()
    for mask, seconds in plan:
        deadline = clock() + seconds
        first = True
        while clock() < deadline:
            state = io.set(pan_us=0, tilt_us=0, relays=mask)
            if (state.armed, state.power, state.relays, state.pan_us, state.tilt_us,
                    state.fault) != (1, 1, mask, 0, 0, 0):
                raise RuntimeError(f"Unexpected controller state {state}")
            if first:
                emit(clock()-start, mask)
                first = False
            pause(max(0, min(.05, deadline-clock())))
        if first:
            raise RuntimeError("Missed a test interval")
    io.stop().require_idle()
    emit(clock()-start, 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prime-seconds", type=int, default=2, help="Both on for 1..60 s before restart")
    parser.add_argument("--uid", help="24 hexadecimal digits from the camera's serial number")
    parser.add_argument("--run-with-dummy-loads", action="store_true",
                        help="Energize both 12 V outputs. Disconnect servos, switches and accessories.")
    args = parser.parse_args(argv)
    plan = steps(args.prime_seconds)
    if not args.run_with_dummy_loads:
        print("Preview only. No USB access. Both PWM signals remain disabled.")
        for mask, seconds in plan:
            print(f"{seconds:2} s  K1={mask & 1}  K2={mask >> 1}")
        print("STOP")
        return
    if not re.fullmatch(r"[0-9A-Fa-f]{24}", args.uid or ""):
        parser.error("A live test requires the exact camera --uid")
    target = select_camera(args.uid)
    with CamIO(target.port) as io:
        if select_camera(args.uid) != target:
            raise RuntimeError("Camera changed during connection")
        print("seconds,K1_command,K2_command", flush=True)
        exercise(io, args.prime_seconds,
                 lambda t, mask: print(f"{t:.3f},{mask & 1},{mask >> 1}",flush=True))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
