# CAM1 control protocol · Camera arm Rev E4

The [Linux client](../host/cam_io.py) sends commands to the [CH32X035G8R6 firmware](../rev_e/firmware/README.md) over USB-C. The [controller](src/controller.c) checks each request and samples the switch and power inputs. This directory contains shared protocol code. Build and install the application from the [Rev E4 project](../rev_e/README.md).

## Central computer

Use Python 3.10+ on Linux. From the repository root, check the board with USB alone. Keep 12 V disconnected.

```sh
python3 hardware/cam_io/host/cam_io.py status
python3 hardware/cam_io/host/cam_io.py watch
```

On an idle board with USB power only, expect `power`, `armed`, `pan_us`, `tilt_us` and `relays` all zero. Exit `watch` with Ctrl+C. To select one board among several, put `--port /dev/picker-cam-io-APP_UID` before the subcommand, replacing `APP_UID` with its 24-digit hexadecimal application ID. See [host setup](../rev_e/update/README.md#one-time-setup) for USB permissions.

Use one thread and one owner per port. Each `set` sends all outputs together. Supply frames at 20 Hz, even when holding position. Each accepted `SET` renews a nominal 350 ms command timeout. Reading status leaves that timer unchanged. The client has no automatic retry or background keepalive. Treat a `Rejected` exception, timeout or disconnect as a stop. Inspect `Rejected.state` for the board's reply. Resolve the cause before starting a fresh session.

The example assumes **two verified normally closed switches** at S1 and S2. Empty headers have their bits cleared. Use verified per-axis pulse limits and a supported, qualified mechanism before commanding any motion. Run with `hardware/cam_io/host` on `PYTHONPATH`.

```python
from cam_io import CamIO

def run(control_frames, pan_limits, tilt_limits):
    with CamIO() as io:
        io.configure(enabled=0x03, nc=0x03, trip=0x03,
                     pan_limits=pan_limits, tilt_limits=tilt_limits)
        io.arm()
        for pan_us, tilt_us, relays in control_frames:
            state = io.set(pan_us, tilt_us, relays)
            # Read state.closed and state.active for the latest switch bits.
        # A clean exit sends STOP.
```

## Bench checks

Disconnect servos and accessories. Follow the [unloaded Rev E4 checks](../rev_e/firmware/README.md#bench-checks) before connecting the mechanism. Support the arm independently. Loss of PWM may release a load or leave a servo holding its last command.

### USB only

Use `watch` to inspect `closed`. On the [measured S1 switch](../BRINGUP.md#measured-switch-cable), white goes to S, black to G and red stays insulated. With only S1 fitted, expect 1 released and 0 pressed or disconnected. Test each switch before configuring its interlock.

### Powered tests with servos disconnected

The [PWM, relay and interlock tests](../rev_e/firmware/README.md#powered-tests-with-servos-disconnected) require a current-limited source after the USB checks pass. `power=1` reports a stable monitor input. Check the actual voltage and pulse width at the connectors.

## Wire protocol CAM1

CDC ACM, DTR asserted, 115200 8N1 nominal. Send printable ASCII separated by single spaces, unsigned decimal integers and **LF only**. Maximum 63 bytes before LF. Send one command at a time and read the complete reply before sending the next. No EEPROM writes or persistent motion presets.

| Request | Effect |
| --- | --- |
| `GET` | Snapshot only. Does not extend the command timeout. |
| `CFG enabled nc trip pan_lo pan_hi tilt_lo tilt_hi` | While disarmed, install switch masks and two inclusive pulse ranges in RAM. Each range satisfies 500 ≤ low < high ≤ 2500 µs. Clears previous fault and trip history. |
| `ARM` | Requires accepted CFG, the combined rail monitor asserted for 100 consecutive nominal 1 ms samples and no active selected interlocks. Outputs remain off. |
| `SET pan_us tilt_us relays` | Refresh the 350 ms lease. Zero suppresses one pulse channel. Relay masks 0/1/2/3 command neither, K1, K2 or both. |
| `STOP` | Disarm and clear the fault code. Re-arming requires fresh CFG and ARM. Trip bits remain until CFG. |
| `DFU` | Idle only. Acknowledge the request, then attempt entry to the WCH USB ISP loader. An armed or configured request returns BUSY and disarms without rebooting. Use the [installer](../rev_e/update/README.md) for updates. |

Each reply is `CAM1 result fault power armed closed active tripped pan_us tilt_us relays` followed by LF. Values describe the command state, without independent relay or servo feedback. `result` applies to this request and `fault` records a stop cause. A successful GET can still show a fault.

| Code | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Meaning | OK | BAD_FRAME | BAD_RANGE | NO_CONFIG | NO_POWER | END_STOP | NOT_ARMED | TIMEOUT | LINK_LOST | BUSY |

- Switch masks are 0–255, S1 = bit 0 through S8 = bit 7. `nc` and `trip` must be subsets of `enabled`. `closed` reports low inputs after five stable samples regardless of configuration. `active = (closed XOR nc) AND enabled`. A selected NC input trips when the wire opens. Initially `enabled=0`. The CLI drive default reports all eight as normally open with no automatic trip. Configure explicit interlocks for installed switches.
- A selected raw or debounced trip disables **both** PWM channels and commands both relays off. An open NC wire blocks re-arming. `tripped` latches the triggering bits. Filtering and timing add latency, including the analog switch filter and mechanical relay release.
- Faults, a malformed or out-of-range command, link loss, USB suspend/reset, missed SET or absent rail indication while armed force disarm. After a trip the MCU requires new CFG and ARM.
- TIM2 runs at a nominal 1 MHz with 20,000 ticks per frame. Both pulse widths latch at rollover. Disarming forces an immediate timer update and can truncate a pulse. Servo power remains available with 12 V connected. The nominal 400 ms watchdog shares the internal high-speed clock. See [clock tolerance](../rev_e/firmware/README.md#allow-for-clock-error-when-setting-servo-limits).

## Build and verification

See the [Rev E4 build and test commands](../rev_e/firmware/README.md#build-and-test) for compiled firmware, pin checks and emulation.

## Unattended updates

Routine updates use the paired [Linux host over SSH](../rev_e/update/README.md#routine-update-and-recovery). Stop control software and secure the mechanism before updating.

### One-time host setup

Install the [serial and WCH ISP rules](../rev_e/update/README.md#one-time-setup) on the USB host.

## First installation and recovery

The [first installation](../rev_e/update/README.md#first-installation-on-an-isolated-board) uses BOOT with USB and pairs the application and loader identifiers.

### Interrupted updates

Follow the [recovery procedure](../rev_e/update/README.md#routine-update-and-recovery). A failed application may require physical access to BOOT.

### What the update checks

The [installer](../rev_e/update/README.md#what-is-checked) checks the image, device identity, flash contents and return to idle.
