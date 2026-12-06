#!/usr/bin/env python3
"""
Interactive, collision-proof Feetech STS3215 ID setup utility for the SO-101 6-DOF arm.

Zero external dependencies (Python 3 stdlib only, raw termios at 1,000,000 baud).
Defaults to /dev/picker-so101 (pinned to Waveshare CH343 serial 5B14032748).

Two interactive workflows:
  1. Default (one-by-one direct plug, LeRobot order 6 -> 5 -> 4 -> 3 -> 2 -> 1):
       python3 /home/pi/setup_so101_ids.py
  2. Assembled daisy-chain incremental plug-in (base -> tip, no jumper cable needed):
       python3 /home/pi/setup_so101_ids.py --daisy-chain
  3. Read-only bus scan & collision check:
       python3 /home/pi/setup_so101_ids.py --scan

Safety guarantees:
  - NEVER enables torque or sends any goal position / motion command.
  - Before EVERY EEPROM write, requires 20/20 clean PINGs, 20/20 clean Model=0x0309
    (STS3215) reads, and 20/20 clean stationary Present_Position reads (spread <= 15 ticks).
  - Refuses to write if ANY bus collision is detected (e.g. >1 servo still on ID 1).
"""

import argparse
import fcntl
import os
import select
import sys
import termios
import time

DEFAULT_PORTS = ("/dev/picker-so101", "/dev/ttyACM0")
BAUD_CONST = termios.B1000000

# Feetech STS/SMS protocol instructions
INST_PING = 0x01
INST_READ = 0x02
INST_WRITE = 0x03

# STS3215 registers
REG_FW_MAJOR = 0
REG_FW_MINOR = 1
REG_MODEL_L = 3
REG_ID = 5
REG_BAUD = 6
REG_MIN_ANGLE_L = 9
REG_MAX_ANGLE_L = 11
REG_HOMING_OFFSET_L = 31
REG_TORQUE_ENABLE = 40
REG_LOCK = 55
REG_PRESENT_POS_L = 56
REG_PRESENT_VOLT = 62
REG_PRESENT_TEMP = 63

STS3215_MODEL = 0x0309  # 777 (0x09 0x03 LE)
TEMP_BASE_ID = 10       # Temporary ID used for joint 1 during --daisy-chain mode

# Canonical SO-101 joint map (matches LeRobot & picker-servos SO101_DEFAULT_LIMITS)
SO101_JOINTS = {
    1: ("shoulder_pan",  "Base rotation (bottom-most joint, connected to adapter)"),
    2: ("shoulder_lift", "Shoulder pitch (lifts upper arm)"),
    3: ("elbow_flex",    "Elbow pitch (bends forearm)"),
    4: ("wrist_flex",    "Wrist pitch (tilts wrist up/down)"),
    5: ("wrist_roll",    "Wrist rotation (twists gripper)"),
    6: ("gripper",       "Gripper jaw (tip-most joint)"),
}


def encode_packet(sid: int, inst: int, params=()) -> bytes:
    body = bytes([sid, len(params) + 2, inst]) + bytes(params)
    cs = (~sum(body)) & 0xFF
    return b"\xff\xff" + body + bytes([cs])


def decode_status_packet(data: bytes):
    """Returns (ok, (sid, err, payload) | reason_str)."""
    if len(data) < 6:
        return False, f"short({len(data)})"
    if data[0] != 0xFF or data[1] != 0xFF:
        return False, "bad_hdr"
    sid, length, err = data[2], data[3], data[4]
    exp_len = length + 4
    if len(data) != exp_len:
        return False, f"len({len(data)}!={exp_len})"
    cs = (~sum(data[2:-1])) & 0xFF
    if cs != data[-1]:
        return False, f"bad_cs(got={data[-1]:02x},exp={cs:02x})"
    return True, (sid, err, data[5:-1])


class FeetechBus:
    def __init__(self, port: str):
        self.port = port
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.fd)
            raise RuntimeError(
                f"Port {port} is locked by another process! "
                "Stop picker-server first (`sudo systemctl stop picker-server`)."
            )
        attrs = termios.tcgetattr(self.fd)
        attrs[0] = 0  # iflag
        attrs[1] = 0  # oflag
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0  # lflag
        attrs[4] = BAUD_CONST
        attrs[5] = BAUD_CONST
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def close(self):
        if self.fd >= 0:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(self.fd)
            self.fd = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def xfer(self, tx: bytes, wait_s: float = 0.012) -> bytes:
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, tx)
        buf = bytearray()
        deadline = time.monotonic() + wait_s
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                break
            r, _, _ = select.select([self.fd], [], [], rem)
            if not r:
                break
            try:
                chunk = os.read(self.fd, 512)
            except BlockingIOError:
                continue
            if chunk:
                buf.extend(chunk)
                deadline = min(deadline, time.monotonic() + 0.0025)
        return bytes(buf)

    def ping(self, sid: int, wait_s: float = 0.008):
        rx = self.xfer(encode_packet(sid, INST_PING), wait_s=wait_s)
        ok, info = decode_status_packet(rx)
        return rx, ok, info

    def read_reg(self, sid: int, addr: int, length: int, wait_s: float = 0.010):
        rx = self.xfer(encode_packet(sid, INST_READ, (addr, length)), wait_s=wait_s)
        ok, info = decode_status_packet(rx)
        if ok and info[0] == sid and len(info[2]) == length:
            return rx, True, info[2]
        return rx, False, info

    def write_reg(self, sid: int, addr: int, data: bytes, wait_s: float = 0.012):
        rx = self.xfer(encode_packet(sid, INST_WRITE, bytes([addr]) + bytes(data)), wait_s=wait_s)
        ok, info = decode_status_packet(rx)
        return rx, ok, info


def probe_id_health(bus: FeetechBus, sid: int, trials: int = 20):
    """
    Runs `trials` PING + Model + Present_Position reads on `sid`.
    Returns a dict describing responsiveness, cleanliness, collision status, and telemetry.
    """
    ping_rx = ping_ok = 0
    model_ok = 0
    models = set()
    pos_ok = 0
    positions = []

    for _ in range(trials):
        rx, ok, info = bus.ping(sid)
        if rx:
            ping_rx += 1
        if ok and info[0] == sid:
            ping_ok += 1
        time.sleep(0.001)

    if ping_rx == 0:
        return {"id": sid, "present": False, "clean": False, "collision": False}

    for _ in range(trials):
        _, ok, p = bus.read_reg(sid, REG_MODEL_L, 2)
        if ok:
            model_ok += 1
            models.add(p[0] | (p[1] << 8))
        time.sleep(0.001)

    for _ in range(trials):
        _, ok, p = bus.read_reg(sid, REG_PRESENT_POS_L, 2)
        if ok:
            pos_ok += 1
            positions.append(p[0] | (p[1] << 8))
        time.sleep(0.001)

    pos_spread = (max(positions) - min(positions)) if positions else None
    clean = (
        ping_ok == trials
        and model_ok == trials
        and pos_ok == trials
        and models == {STS3215_MODEL}
        and pos_spread is not None
        and pos_spread <= 15
    )
    collision = ping_rx > 0 and not clean

    volt_v = None
    fw = None
    homing = None
    min_ang = max_ang = None
    torque_en = None
    if clean:
        _, ok, p = bus.read_reg(sid, REG_PRESENT_VOLT, 1)
        if ok:
            volt_v = p[0] / 10.0
        _, ok1, p1 = bus.read_reg(sid, REG_FW_MAJOR, 1)
        _, ok2, p2 = bus.read_reg(sid, REG_FW_MINOR, 1)
        if ok1 and ok2:
            fw = f"{p1[0]}.{p2[0]}"
        _, ok, p = bus.read_reg(sid, REG_HOMING_OFFSET_L, 2)
        if ok:
            raw = p[0] | (p[1] << 8)
            homing = -(raw & 0x7FF) if (raw & 0x800) else (raw & 0x7FF)
        _, ok, p = bus.read_reg(sid, REG_MIN_ANGLE_L, 2)
        if ok:
            min_ang = p[0] | (p[1] << 8)
        _, ok, p = bus.read_reg(sid, REG_MAX_ANGLE_L, 2)
        if ok:
            max_ang = p[0] | (p[1] << 8)
        _, ok, p = bus.read_reg(sid, REG_TORQUE_ENABLE, 1)
        if ok:
            torque_en = p[0]

    return {
        "id": sid,
        "present": True,
        "clean": clean,
        "collision": collision,
        "trials": trials,
        "ping_rx": ping_rx,
        "ping_ok": ping_ok,
        "model_ok": model_ok,
        "models": sorted(models),
        "pos_ok": pos_ok,
        "pos_median": sorted(positions)[len(positions) // 2] if positions else None,
        "pos_spread": pos_spread,
        "volt_v": volt_v,
        "fw": fw,
        "homing": homing,
        "min_ang": min_ang,
        "max_ang": max_ang,
        "torque_en": torque_en,
    }


def scan_bus(bus: FeetechBus, max_id: int = 20, trials: int = 20):
    found = []
    for sid in range(0 if max_id > 20 else 1, max_id + 1):
        seen = False
        for _ in range(2):
            rx, _, _ = bus.ping(sid, wait_s=0.005)
            if rx:
                seen = True
                break
        if seen:
            found.append(probe_id_health(bus, sid, trials=trials))
    return found


def print_scan_report(found):
    if not found:
        print("  (No servos responded on the bus! Check 12V power & 3-pin cable.)")
        return
    print(
        f"  {'ID':>3}  {'Joint':<14}  {'Status':<11}  {'PING':>6}  {'Model':>7}  "
        f"{'PosOK':>6}  {'Pos(tick)':>9}  {'Spread':>6}  {'Volt':>6}  {'FW':>5}  {'Offset':>6}  {'Limits'}"
    )
    print("  " + "-" * 108)
    for h in found:
        sid = h["id"]
        jname = SO101_JOINTS.get(sid, ("(temp_base)" if sid == TEMP_BASE_ID else "(other)", ""))[0]
        status = "CLEAN OK" if h["clean"] else "COLLISION!"
        t = h["trials"]
        model_str = ",".join(f"0x{m:04x}" for m in h["models"]) if h["models"] else "-"
        pos_str = f"{h['pos_median']:4d}" if h["pos_median"] is not None else "FAIL"
        spr_str = f"+/-{h['pos_spread']}" if h["pos_spread"] is not None else "-"
        v_str = f"{h['volt_v']:.1f}V" if h["volt_v"] is not None else "-"
        fw_str = h["fw"] or "-"
        off_str = str(h["homing"]) if h["homing"] is not None else "-"
        lim_str = (
            f"{h['min_ang']}..{h['max_ang']}"
            if h["min_ang"] is not None and h["max_ang"] is not None
            else "-"
        )
        print(
            f"  {sid:>3}  {jname:<14}  {status:<11}  {h['ping_ok']:>2}/{t:<3}  {model_str:>7}  "
            f"{h['pos_ok']:>2}/{t:<3}  {pos_str:>9}  {spr_str:>6}  {v_str:>6}  {fw_str:>5}  {off_str:>6}  {lim_str}"
        )


def change_servo_id_safely(bus: FeetechBus, old_id: int, new_id: int) -> bool:
    """
    Verifies a single collision-free STS3215 at `old_id`, ensures `new_id` is unused
    (if old_id != new_id), unlocks EEPROM, writes new ID, re-locks EEPROM, and
    verifies 20/20 clean reads at `new_id`.
    """
    if not (1 <= new_id <= 253):
        print(f"  [ERROR] Invalid target ID {new_id} (must be 1..253).")
        return False

    print(f"  -> Running 20x collision & health check on ID {old_id}...")
    h = probe_id_health(bus, old_id, trials=20)
    if not h["present"]:
        print(f"  [FAIL] No servo responded on ID {old_id}!")
        return False
    if not h["clean"]:
        print(
            f"  [REFUSED - COLLISION DETECTED!] ID {old_id} is NOT clean: "
            f"PING={h['ping_ok']}/20, Model={h['model_ok']}/20, Pos={h['pos_ok']}/20 "
            f"(spread={h['pos_spread']}).\n"
            f"  More than one servo currently shares ID {old_id}! "
            f"Unplug all other unassigned servos and retry."
        )
        return False

    print(
        f"  -> Single STS3215 verified on ID {old_id} "
        f"(20/20 clean, pos={h['pos_median']}, volt={h['volt_v']:.1f}V, fw={h['fw']})."
    )

    if old_id == new_id:
        print(f"  -> Servo is ALREADY cleanly set to ID {new_id}! No EEPROM write needed.")
        return True

    for _ in range(3):
        rx, _, _ = bus.ping(new_id, wait_s=0.008)
        if rx:
            print(
                f"  [REFUSED] Target ID {new_id} ALREADY responds on this bus! "
                f"Unplug the existing ID {new_id} servo first."
            )
            return False

    # 1. Ensure Torque_Enable = 0
    bus.write_reg(old_id, REG_TORQUE_ENABLE, b"\x00")
    time.sleep(0.01)

    # 2. Unlock EEPROM (reg 55 = 0)
    _, ok_unlock, info_u = bus.write_reg(old_id, REG_LOCK, b"\x00")
    if not ok_unlock:
        print(f"  [FAIL] Could not unlock EEPROM on ID {old_id}: {info_u}")
        return False
    time.sleep(0.02)

    # 3. Write new ID (reg 5 = new_id)
    bus.write_reg(old_id, REG_ID, bytes([new_id]))
    time.sleep(0.06)

    # 4. Lock EEPROM on new_id (reg 55 = 1)
    _, ok_lock, info_l = bus.write_reg(new_id, REG_LOCK, b"\x01")
    if not ok_lock:
        print(f"  [WARN] EEPROM re-lock reply on ID {new_id} was {info_l}; retrying...")
        time.sleep(0.03)
        bus.write_reg(new_id, REG_LOCK, b"\x01")
    time.sleep(0.03)

    # 5. Verify old_id is silent and new_id passes 20/20 clean check + reg 5 == new_id
    old_still_there = any(bus.ping(old_id, wait_s=0.006)[0] for _ in range(3))
    vh = probe_id_health(bus, new_id, trials=20)
    _, ok_idreg, id_bytes = bus.read_reg(new_id, REG_ID, 1)
    _, ok_lockreg, lock_bytes = bus.read_reg(new_id, REG_LOCK, 1)

    if vh["clean"] and ok_idreg and id_bytes == bytes([new_id]) and not old_still_there:
        lock_state = lock_bytes[0] if ok_lockreg else "?"
        print(
            f"  [SUCCESS] Assigned ID {old_id} -> ID {new_id} "
            f"(20/20 clean, pos={vh['pos_median']}, volt={vh['volt_v']:.1f}V, EEPROM lock={lock_state})."
        )
        return True

    print(
        f"  [ERROR] Post-write verification failed for ID {new_id}! "
        f"clean={vh['clean']} old_id_still_replies={old_still_there} id_reg={id_bytes}"
    )
    return False


def run_single_plug_wizard(bus: FeetechBus):
    order = [6, 5, 4, 3, 2, 1]
    print("\n======================================================================")
    print(" SO-101 6-DOF Servo ID Setup — Single-Servo Mode (ID 6 -> 5 -> 4 -> 3 -> 2 -> 1)")
    print("======================================================================")
    print("Instructions:")
    print("  1. Connect ONLY ONE servo at a time to the Waveshare adapter.")
    print("     (Unplug its downstream daisy-chain cable so ONLY that 1 servo is on the bus!)")
    print("  2. Follow the prompts from tip (ID 6 gripper) down to base (ID 1 shoulder_pan).")
    print("  3. After all 6 are done, plug the full daisy chain back in for final verification.")
    print("  Tip: Have an already-assembled arm? Ctrl-C and re-run with `--daisy-chain`!\n")

    for idx, target_id in enumerate(order, 1):
        jname, jdesc = SO101_JOINTS[target_id]
        while True:
            print(f"\n[{idx}/6] Target: ID {target_id} — {jname} ({jdesc})")
            ans = input(
                f"  Plug ONLY the '{jname}' servo into the adapter, then press [Enter] "
                "(or 's'=skip, 'q'=quit): "
            ).strip().lower()
            if ans == "q":
                print("Aborted safely (no remaining writes performed).")
                return
            if ans == "s":
                print(f"  Skipped ID {target_id}.")
                break

            found = scan_bus(bus, max_id=20, trials=10)
            if not found:
                print("  [RETRY] No servo detected! Check 12V power & 3-pin cable.")
                continue
            if len(found) > 1:
                print(f"  [REFUSED] Detected {len(found)} different IDs on bus ({[h['id'] for h in found]}).")
                print("  Please connect ONLY ONE servo at a time in this mode.")
                continue

            h = found[0]
            if not h["clean"]:
                print(
                    f"  [REFUSED - COLLISION!] Multiple servos are still sharing ID {h['id']} "
                    f"(PING={h['ping_ok']}/{h['trials']}, Pos={h['pos_ok']}/{h['trials']}).\n"
                    f"  Unplug the other servo(s) so ONLY '{jname}' is connected, then retry."
                )
                continue

            if change_servo_id_safely(bus, h["id"], target_id):
                break

    print("\n======================================================================")
    input("All steps done! Plug ALL 6 servos back into the daisy chain and press [Enter] to verify: ")
    print("Scanning IDs 1..20 (20x each)...")
    found = scan_bus(bus, max_id=20, trials=20)
    print_scan_report(found)
    clean_ids = [h["id"] for h in found if h["clean"]]
    if clean_ids == [1, 2, 3, 4, 5, 6]:
        print("\n[ALL 6 SO-101 SERVOS VERIFIED CLEAN: IDs 1, 2, 3, 4, 5, 6!]")
    else:
        print(f"\n[INCOMPLETE] Clean IDs detected: {clean_ids} (expected [1, 2, 3, 4, 5, 6]).")


def run_daisy_chain_wizard(bus: FeetechBus):
    print("\n======================================================================")
    print(" SO-101 6-DOF Servo ID Setup — Assembled Daisy-Chain Mode (Base -> Tip)")
    print("======================================================================")
    print("How this works (NO spare jumper cable needed!):")
    print("  - Start with ONLY joint 1 (shoulder_pan) connected (unplug cable between 1 -> 2).")
    print(f"  - We temporarily set shoulder_pan to ID {TEMP_BASE_ID} so factory ID 1 stays free.")
    print("  - Then plug in joints 2, 3, 4, 5, 6 one at a time along the daisy chain.")
    print(f"  - At the end, we automatically rename ID {TEMP_BASE_ID} -> ID 1 with all 6 plugged in!\n")

    while True:
        print("\n[1/6] Isolate Joint 1 — shoulder_pan (Base rotation)")
        ans = input(
            "  Unplug the cable leaving shoulder_pan (so ONLY joint 1 is connected), "
            "then press [Enter] (or 'q'=quit): "
        ).strip().lower()
        if ans == "q":
            return
        if change_servo_id_safely(bus, 1, TEMP_BASE_ID):
            break

    for target_id in [2, 3, 4, 5, 6]:
        jname, jdesc = SO101_JOINTS[target_id]
        prev_name = SO101_JOINTS[target_id - 1][0]
        while True:
            print(f"\n[{target_id}/6] Target: ID {target_id} — {jname} ({jdesc})")
            ans = input(
                f"  Plug ONLY '{jname}' into '{prev_name}' "
                f"(keep downstream of '{jname}' unplugged!), then press [Enter] (or 'q'=quit): "
            ).strip().lower()
            if ans == "q":
                print(f"Note: shoulder_pan is currently at temporary ID {TEMP_BASE_ID}.")
                return
            if change_servo_id_safely(bus, 1, target_id):
                break

    print(f"\n[Finalizing] Renaming temporary shoulder_pan ID {TEMP_BASE_ID} -> ID 1...")
    if not change_servo_id_safely(bus, TEMP_BASE_ID, 1):
        print(
            f"[ERROR] Could not rename ID {TEMP_BASE_ID} -> 1 automatically! "
            f"Run: python3 /home/pi/setup_so101_ids.py --set-id {TEMP_BASE_ID} 1"
        )
        return

    print("\nFinal full-chain verification (IDs 1..20, 20x each):")
    found = scan_bus(bus, max_id=20, trials=20)
    print_scan_report(found)
    clean_ids = [h["id"] for h in found if h["clean"]]
    if clean_ids == [1, 2, 3, 4, 5, 6]:
        print("\n[ALL 6 SO-101 SERVOS VERIFIED CLEAN: IDs 1, 2, 3, 4, 5, 6!]")
    else:
        print(f"\n[INCOMPLETE] Clean IDs detected: {clean_ids} (expected [1, 2, 3, 4, 5, 6]).")


def resolve_port(user_port):
    if user_port:
        return user_port
    for p in DEFAULT_PORTS:
        if os.path.exists(p):
            return p
    return DEFAULT_PORTS[0]


def main():
    ap = argparse.ArgumentParser(description="Collision-proof SO-101 STS3215 ID setup utility")
    ap.add_argument("--port", default=None, help="Serial port (default: /dev/picker-so101 or /dev/ttyACM0)")
    ap.add_argument("--scan", action="store_true", help="Read-only scan of IDs 1..20 (with collision detection)")
    ap.add_argument("--scan-all", action="store_true", help="Read-only scan of all IDs 0..253")
    ap.add_argument("--daisy-chain", action="store_true", help="Assembled-arm base-to-tip wizard (uses temp ID 10)")
    ap.add_argument("--set-id", nargs=2, type=int, metavar=("OLD", "NEW"), help="Safely rename one clean servo OLD -> NEW")
    args = ap.parse_args()

    port = resolve_port(args.port)
    real_port = os.path.realpath(port)
    print(f"Using SO-101 bus port: {port} -> {real_port} @ 1,000,000 baud (8N1 raw)")

    try:
        with FeetechBus(port) as bus:
            if args.scan or args.scan_all:
                max_id = 253 if args.scan_all else 20
                print(f"Scanning IDs {'0..253' if args.scan_all else '1..20'} (20x collision check)...")
                found = scan_bus(bus, max_id=max_id, trials=20)
                print_scan_report(found)
                if any(h["collision"] for h in found):
                    print(
                        "\n[!] BUS COLLISION DETECTED! Multiple factory-fresh servos share the same ID.\n"
                        "    Do NOT send move commands until IDs 1..6 are uniquely assigned.\n"
                        "    Run: python3 /home/pi/setup_so101_ids.py          (one-by-one 6->1)\n"
                        "     or: python3 /home/pi/setup_so101_ids.py --daisy-chain (assembled arm)"
                    )
                    sys.exit(2)
            elif args.set_id:
                ok = change_servo_id_safely(bus, args.set_id[0], args.set_id[1])
                sys.exit(0 if ok else 1)
            elif args.daisy_chain:
                run_daisy_chain_wizard(bus)
            else:
                run_single_plug_wizard(bus)
    except KeyboardInterrupt:
        print("\nInterrupted safely.")
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
