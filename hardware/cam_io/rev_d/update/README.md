# USB updates for Cam IO Rev D

The intended routine command is `./update-remote.sh pi@picker-pi`. It stops the outputs, switches a running CH32X035G8R6 into its factory USB ISP loader, programs and verifies the image, and checks that the application returns idle. No button or external programmer is involved in this path.

**Prototype pending physical qualification.** Keep **SW1 (BOOT)** accessible for initial installation and recovery. A dead application cannot accept the update request. There is no automatic rollback. Test the exact board, cable, hub and Linux host on the bench before relying on unattended updates. The older [STM32 instructions](../../firmware/README.md) apply only to earlier boards.

## One-time setup

Run commands from `hardware/cam_io/rev_d/update/`. Build from a trusted checkout on the development computer. The updater reads the local build and checksum. No release binary is bundled.

```sh
make -C ../firmware check
python3 -BI flash.py --check-image
python3 -B -m unittest -v
./test_remote.sh
```

The last two commands test simulated USB and SSH sessions offline. The image and checksum must come from a trusted source. A SHA-256 comparison detects corruption but supplies no signature or authentication.

On the **Linux computer connected to the board** install Python 3.10+, PyUSB, libusb and tar. Debian or Raspberry Pi OS commands follow. Copy the two linked rules files to the host first if the repository is only on your laptop.

```sh
sudo apt-get install python3-usb libusb-1.0-0 tar
getent group plugdev >/dev/null || sudo groupadd --system plugdev
sudo install -m 0644 ../../host/98-picker-cam-io.rules 98-picker-cam-isp.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo usermod -aG dialout,plugdev "$USER"
```

Log in again, check `id -nG`, and reconnect USB. [The application rule](../../host/98-picker-cam-io.rules) gives serial access. [The ISP rule](98-picker-cam-isp.rules) grants programming access to devices sharing WCH ROM USB IDs, so limit group membership to trusted operators. For SSH verify the host fingerprint and key-based login first. Substitute your destination for `pi@picker-pi`.

## First installation on an isolated board

1. Disconnect 12 V, both servos, accessories and other WCH loaders. Physically identify the board. A blank chip cannot tell the host which PCB surrounds it.
2. Hold **SW1** while plugging in the USB-C data cable, then release SW1. This pulls PC17 (D+) high at power-on. Leave the button released for programming.
3. Run `./update-remote.sh pi@picker-pi --inspect` and record the **16-hex-digit ISP UID**. Expect one CH32X035G8R6. Inspection sends only identify and read-configuration requests.
4. Run `./update-remote.sh pi@picker-pi --install ISP_UID`, replacing `ISP_UID` with that exact value. **This erases application flash.** A successful installation prints an idle application, its **24-hex-digit application UID**, and the ISP UID. Record both.
5. Repeat the routine update twice with USB alone. Confirm the same application UID returns, the idle status has no faults, and a scope shows no servo pulses or relay drive during the whole sequence. Confirm unplugging and reconnecting USB starts the application without holding BOOT. Test recovery with SW1 before enclosing the board.

Use the same account on the USB host for installation and later updates. The installer stores one private file per application UID under `$XDG_STATE_HOME/picker-cam-io/`, normally `~/.local/state/picker-cam-io/`. Back up this directory. The ROM identifier and the 96-bit application serial use different formats, so the updater explicitly pairs them after the first successful boot. A new host needs the original trusted pairing files or another isolated installation.

## Routine update and recovery

Park and support the mechanism before releasing holding torque. Stop the controller process and keep USB power stable. A software stop disables PWM and relay commands while the servo power rails can stay live. Isolate actuator power if movement could cause harm.

| Operation | From the laptop | On the USB host with a build |
|---|---|---|
| Inspect only | `./update-remote.sh pi@picker-pi --inspect` | `python3 -BI flash.py` |
| First install | `./update-remote.sh pi@picker-pi --install ISP_UID` | `python3 -BI flash.py --install ISP_UID` |
| Routine update | `./update-remote.sh pi@picker-pi` | `python3 -BI flash.py --update` |
| Retry while still in ROM | `./update-remote.sh pi@picker-pi --resume APP_UID` | `python3 -BI flash.py --resume APP_UID` |

If there are several cameras, append `--port /dev/picker-cam-io-APP_UID` to the routine command. Replace `APP_UID` with the recorded 24 digits. The [SSH wrapper](update-remote.sh) stages the image, manifest and Python files on the host before accessing USB. The log returns at completion. Exit status zero means the application reported idle. No motion commands are replayed. The robot software must configure and arm explicitly.

If SSH drops, the update outcome is unknown. Wait for the previous installer to exit and inspect again. If the application is healthy, use the routine command as needed. If the same paired device is still in ISP, use `--resume` to rewrite and verify the whole image. If initial installation failed before pairing, repeat the isolated procedure. If neither mode responds, check USB power, cable, permissions and physical BOOT entry. A failed verification prevents the updater from requesting reboot.

## What is checked

- [flash.py](flash.py) checks the SHA-256, size, RISC-V jump, Rev D header and USB device descriptor before asking the [CAM1 client](../../host/cam_io.py) to send STOP, confirm idle, then request DFU. The client takes an advisory serial lock. Rev D uses product `Picker Cam IO`, USB `cafe:4001` revision `0200`. Rev C shares the development VID/PID and is excluded by revision.
- The bootloader must appear on the same Linux USB port as the application. The updater rejects ambiguous loaders, claims a single bulk interface, checks chip ID `0x235b`, ROM version, protection, UID checksum, pairing and key response before erasing. There is no option-byte write or unlock command.
- ISP commands program application flash in blocks of up to 56 bytes, followed by an independent ROM verify pass over the full padded image. The ROM returns comparison results. There is no separate raw flash readback. The same port and application UID must return with zero faults, armed state, PWM widths and relays.
- The [WCH reference manual](https://www.wch-ic.com/downloads/CH32X035RM_PDF.html) covers the application UID and flash controller. Protocol references include [wchisp's chip table](https://github.com/ch32-rs/wchisp/blob/f51b1ce729d1b3e85e3756ce41c1fb29f1a39dd8/devices/0x23-CH32X03x.yaml), [packet definitions](https://github.com/ch32-rs/wchisp/blob/f51b1ce729d1b3e85e3756ce41c1fb29f1a39dd8/src/protocol.rs), [flash logic](https://github.com/ch32-rs/wchisp/blob/f51b1ce729d1b3e85e3756ce41c1fb29f1a39dd8/src/flashing.rs) and [Stefan Wagner's chprog](https://github.com/wagiminator/MCU-Flash-Tools/blob/9cfb79800a91610165e7ea5b6c64f8ab384e6b94/chprog.py). This updater uses PyUSB directly so the same claimed device is used for identification, erase, programming and verification.
