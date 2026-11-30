"""``fsr-hand flash``: the whole flow against simulated boards on virtual time (fsr_hand.fake_isp)."""
import errno
import hashlib
import os

import pytest

from fsr_hand import ch32isp as I
from fsr_hand import flash as F
from fsr_hand.boards import RP2040
from fsr_hand.device import DeviceInfo
from fsr_hand.fake_isp import (FACTORY_TEST_FW, PROTECTED_CONFIG, WRITE_PROTECTED_CONFIG, FakeCh32Board,
                               virtual_env)

IMAGE = b"\x6f\x00\x00\x0e" + bytes((i * 7) & 0xFF for i in range(20000)) + b"FSR Hand Sensor\x00fw 2.0.0"


def _fw(data=IMAGE, path="fsr_usb_ch32x035.bin"):
    return F.Firmware(path, "bin", data, hashlib.sha256(data).hexdigest())


def _flashed(board, image=IMAGE):
    return bytes(board.flash[:len(image)]) == image


def test_update_from_running_firmware_with_boot_command():
    env, vt = virtual_env({})
    b = env.boards[0]
    t0 = vt()
    rep = F.flash_ch32(_fw(), env)
    assert _flashed(b) and b.boot_commands == 1 and b.touches == 0
    assert b.config_writes == []  # option bytes untouched
    assert rep.chip == "CH32X035F7P6" and rep.bootloader == "02.60" and not rep.unprotected
    assert rep.info["fw_version"] == "2.0.0"
    assert "The board is back" in env.text and "Verified" in env.text
    assert vt() - t0 < 3.0


def test_polls_every_50_ms_and_times_out_with_advice():
    env, vt = virtual_env({"state": "off"})
    t0 = vt()
    with pytest.raises(F.FlashError, match="no WCH bootloader .* within 60 s"):
        F.flash_ch32(_fw(), env, wait_s=60.0)
    assert 59.9 < vt() - t0 < 60.2
    assert 1150 < env.isp.finds < 1250  # 60 s / 50 ms
    assert F.PROMPT_HOLD_BOOT in env.text


def test_first_flash_user_holds_boot_and_plugs_in():
    env, vt = virtual_env({"state": "off", "flash": b"\xff" * 16})
    b = env.boards[0]
    b.at(vt() + 7.0, lambda: b.plug(boot_held=True))
    F.flash_ch32(_fw(), env)
    assert _flashed(b) and b.boot_commands == 0
    assert env.out_lines[0] == F.PROMPT_HOLD_BOOT


def test_bootloader_that_is_already_there_is_used_directly():
    env, vt = virtual_env({"state": "isp"})
    F.flash_ch32(_fw(), env)
    assert _flashed(env.boards[0]) and env.boards[0].boot_commands == 0


def test_protected_factory_chip_is_unprotected_then_replugged_and_flashed():
    env, vt = virtual_env({"state": "off", "config": PROTECTED_CONFIG, "flash": FACTORY_TEST_FW})
    b = env.boards[0]
    b.at(vt() + 2.0, lambda: b.plug(boot_held=True, release_after_s=0.31))  # BOOT let go before the unprotect

    def replug():
        b.unplug()
        b.plug(boot_held=True, release_after_s=0.31)

    def user(text):  # the user reads the prompt and re-plugs with BOOT held 3 s later
        if text == F.PROMPT_POWER_CYCLE:
            b.after(3.0, replug)

    env.on_output = user
    rep = F.flash_ch32(_fw(), env)
    assert rep.unprotected and _flashed(b)
    assert b.config_writes == [bytes.fromhex("a55a07f800ff00ffffffffff")]  # only RDPR/nRDPR changed; USER, DATA kept
    assert "removing the protection" in env.text and F.PROMPT_POWER_CYCLE in env.text
    assert b.isp_entries == 2 and b.power_cycles == 2


@pytest.mark.parametrize("unplug_after_s", [1.0, 8.0])
def test_read_protection_removal_waits_for_a_power_cycle(unplug_after_s):
    # Review finding: RM V2.0 20.5.4 says the new RDPR is loaded at power-on only. A chip that came back into
    # the bootloader by itself was still protected: program did nothing and verify failed. Now the tool keeps
    # the bootloader busy (it would idle out after 4 s here) until the user really pulls the cable.
    env, vt = virtual_env({"state": "isp", "config": PROTECTED_CONFIG, "flash": FACTORY_TEST_FW,
                           "reenter_isp_after_unprotect": True})
    b = env.boards[0]
    seen = {}

    def user(text):
        if text == F.PROMPT_POWER_CYCLE:
            def unplug():
                seen["isp_before_unplug"], seen["resets_before_unplug"] = b.isp_present(), b.resets
                b.unplug()
            b.after(unplug_after_s, unplug)
            b.after(unplug_after_s + 2.0, lambda: b.plug(boot_held=True, release_after_s=0.31))

    env.on_output = user
    rep = F.flash_ch32(_fw(), env)
    assert rep.unprotected and _flashed(b) and b.power_cycles == 1
    assert seen == {"isp_before_unplug": True, "resets_before_unplug": 0}  # no reset before the power cycle


def test_write_protected_chip_is_reset_and_comes_back_by_itself():
    # write protection (WRPR) is reloaded by a plain reset (RM V2.0 20.5.5): no re-plug needed
    env, vt = virtual_env({"state": "isp", "config": WRITE_PROTECTED_CONFIG, "flash": FACTORY_TEST_FW,
                           "reenter_isp_after_unprotect": True})
    b = env.boards[0]
    rep = F.flash_ch32(_fw(), env)
    assert rep.unprotected and _flashed(b) and b.power_cycles == 0
    assert b.config_writes == [bytes.fromhex("a55a07f800ff00ffffffffff")]
    assert F.PROMPT_POWER_CYCLE not in env.text and "re-plug the board now" not in env.text


def test_chip_still_protected_after_a_reset_without_power_cycle_gets_a_clear_message():
    # a bootloader that resets itself right after the config write (no power cycle): it comes back, looks
    # unprotected (read config shows the new option bytes), but still ignores writes until power-on
    env, vt = virtual_env({"state": "isp", "config": PROTECTED_CONFIG, "flash": FACTORY_TEST_FW,
                           "reset_after_config_write": True})
    with pytest.raises(F.FlashError, match=r"verify failed .*still ignores writes: it needs a power cycle\. Unplug"):
        F.flash_ch32(_fw(), env)
    b = env.boards[0]
    b.replug_with_boot()  # what the message asks for
    rep = F.flash_ch32(_fw(), env)
    assert _flashed(b) and not rep.unprotected


def test_protection_that_does_not_go_away_is_reported_not_looped():
    env, vt = virtual_env({"state": "isp", "config": PROTECTED_CONFIG, "flash": FACTORY_TEST_FW,
                           "reenter_isp_after_unprotect": True, "config_write_works": False})
    b = env.boards[0]

    def user(text):
        if text == F.PROMPT_POWER_CYCLE:
            b.after(1.0, b.replug_with_boot)

    env.on_output = user
    with pytest.raises(F.FlashError, match="still protected.*wchisp config reset"):
        F.flash_ch32(_fw(), env)
    assert len(b.config_writes) == 1


def test_verify_failure_is_reported_with_the_address():
    env, vt = virtual_env({"corrupt_at": 100})
    with pytest.raises(F.FlashError, match=r"verify failed at 0x00000038 .*run `fsr-hand flash` again"):
        F.flash_ch32(_fw(), env)


@pytest.mark.parametrize("chip_id,allow,match", [
    (0x56, False, "CH32X035G8U6.*--allow-variant"),
    (0x5A, True, "CH32X033 has a different pinout"),
])
def test_wrong_chip_is_refused_before_anything_is_written(chip_id, allow, match):
    env, vt = virtual_env({"state": "isp", "chip_id": chip_id})
    before = bytes(env.boards[0].flash)
    with pytest.raises(F.FlashError, match=match):
        F.flash_ch32(_fw(), env, allow_variant=allow)
    assert bytes(env.boards[0].flash) == before
    assert all(p[0] in (I.CMD_IDENTIFY,) for p, _ in env.boards[0].log)


def test_dev_board_variant_with_allow_variant():
    env, vt = virtual_env({"state": "isp", "chip_id": 0x5E})
    assert F.flash_ch32(_fw(), env, allow_variant=True).chip == "CH32X035F8U6"


def test_image_too_large_for_the_f7p6():
    env, vt = virtual_env({"state": "isp"})
    before = bytes(env.boards[0].flash)
    with pytest.raises(F.FlashError, match="holds 49152"):
        F.flash_ch32(_fw(IMAGE + bytes(30000)), env)
    assert bytes(env.boards[0].flash) == before


def test_two_boards_in_the_bootloader_are_refused():
    env, vt = virtual_env({"state": "isp"}, {"state": "isp"})
    with pytest.raises(F.FlashError, match="2 WCH bootloaders .* no serial number"):
        F.flash_ch32(_fw(), env)


def test_second_board_entering_the_bootloader_while_waiting_is_refused():
    env, vt = virtual_env({"state": "off"}, {"state": "off"})
    for b in env.boards:
        b.at(vt() + 1.0, lambda b=b: b.plug(boot_held=True))
    with pytest.raises(F.FlashError, match="2 WCH bootloaders"):
        F.flash_ch32(_fw(), env)


def test_two_running_boards_need_serial():
    env, vt = virtual_env({}, {})
    with pytest.raises(F.FlashError, match="2 CH32X035 boards are running: pick one with --serial"):
        F.flash_ch32(_fw(), env)
    second = env.boards[1]
    F.flash_ch32(_fw(), env, serial=second.serial.lower())
    assert _flashed(second) and not _flashed(env.boards[0]) and env.boards[0].boot_commands == 0


def test_two_running_boards_report_the_flashed_one():
    # Review finding: with --serial of the second board, the tool showed the INFO of the first, untouched one
    env, vt = virtual_env({}, {})
    a, b = env.boards
    rep = F.flash_ch32(_fw(), env, serial=b.serial)
    assert _flashed(b) and not _flashed(a) and a.boot_commands == 0
    assert rep.info["usb_serial"] == b.serial and rep.info["fw_version"] == "2.0.0"
    assert "The board is back: /dev/fake-board1, ch32x035f7p6 fw 2.0.0, serial %s." % b.serial in env.text
    assert "WARNING" not in env.text


def test_board_from_the_bootloader_is_not_confused_with_a_running_one():
    # nothing was sent BOOT: the board that comes back is the one that was not running before
    env, vt = virtual_env({"state": "isp"}, {})
    a, b = env.boards
    rep = F.flash_ch32(_fw(), env)
    assert _flashed(a) and not _flashed(b) and b.boot_commands == 0
    assert rep.info["usb_serial"] == a.serial


@pytest.mark.parametrize("sel", ["serial", "port"])
def test_named_board_while_another_bootloader_waits_is_refused(sel):
    # Review finding: a bootloader already on USB was flashed although --serial named another, running board
    env, vt = virtual_env({"state": "isp"}, {})
    a, b = env.boards
    kw = {"serial": b.serial} if sel == "serial" else {"port": b.device_info().port}
    with pytest.raises(F.FlashError, match="already waiting.*cannot tell whether it is the board you named"):
        F.flash_ch32(_fw(), env, **kw)
    assert not _flashed(a) and not _flashed(b) and b.boot_commands == 0 and a.log == []


def test_version_mismatch_after_flashing_is_reported():
    env, vt = virtual_env({"flashed_version": "1.9.9"})  # the board reports another version than the image holds
    rep = F.flash_ch32(_fw(), env)
    assert rep.info["fw_version"] == "1.9.9"
    assert "WARNING: the board reports firmware 1.9.9, but the file you flashed contains version 2.0.0" in env.text


def test_firmware_versions_are_read_from_the_image(tmp_path):
    assert _fw().versions == ["2.0.0"]
    assert _fw(b"\x6f\x00\x00\x0e no version, 1.2.3.4 is an address, v10.20.30x neither").versions == []
    p = tmp_path / "fsr_usb.uf2"
    p.write_bytes(_uf2(payload=b"fw 1.1.0\x00 sdk 2.3.1\x00"))
    assert F.load_firmware(str(p)).versions == ["1.1.0", "2.3.1"]


def test_boot_command_that_misses_the_bootloader_falls_back_to_1200_baud_touch():
    env, vt = virtual_env({"boot_jump_works": False})
    b = env.boards[0]
    F.flash_ch32(_fw(), env)
    assert b.boot_commands == 1 and b.touches == 1 and _flashed(b)
    assert "trying the 1200-baud touch" in env.text


def test_both_software_paths_failing_asks_for_the_button():
    env, vt = virtual_env({"boot_jump_works": False, "touch_works": False})
    b = env.boards[0]

    def user(text):
        if text == F.PROMPT_REPLUG_BOOT:
            b.after(4.0, b.replug_with_boot)

    env.on_output = user
    F.flash_ch32(_fw(), env)
    # the board is plugged in at that point: the prompt says to unplug it first (review finding)
    assert _flashed(b) and F.PROMPT_REPLUG_BOOT in env.out_lines and F.PROMPT_HOLD_BOOT not in env.out_lines


def test_bootloader_lost_mid_write():
    env, vt = virtual_env({"state": "isp", "vanish_after_packets": 30})
    with pytest.raises(F.FlashError, match="lost the bootloader during write"):
        F.flash_ch32(_fw(), env)


def test_silent_bootloader_times_out():
    env, vt = virtual_env({"state": "isp", "silent": True})
    with pytest.raises(F.FlashError, match="identify: no reply"):
        F.flash_ch32(_fw(), env)


def test_bootloader_idles_out_if_nobody_talks_to_it():
    env, vt = virtual_env({"state": "isp"})
    b = env.boards[0]
    vt.sleep(3.0)
    assert b.isp_present()
    vt.sleep(2.0)
    assert not b.isp_present()
    vt.sleep(0.5)
    assert b.cdc_present()  # it started the (old) firmware again


def test_port_of_an_rp2040_board_is_refused():
    env, vt = virtual_env({})
    env.cdc.others.append(DeviceInfo("/dev/ttyACM9", "E661", "FSR Hand Sensor", "fsr_usb_rp2040", "1-2",
                                     0x2E8A, 0x000A))
    with pytest.raises(F.FlashError, match="is the FSR-USB-RP2040"):
        F.flash_ch32(_fw(), env, port="/dev/ttyACM9")


def test_not_our_firmware_is_flashed_without_waiting_for_the_board():
    env, vt = virtual_env({"state": "isp"})
    blink = b"\x6f\x00\x00\x0e" + bytes(1020)
    fw = F.Firmware("blink.bin", "bin", blink, "x", notes=["note: not this project's firmware"])
    rep = F.flash_ch32(fw, env)
    assert _flashed(env.boards[0], blink) and rep.info is None and "not this project's" in env.text


# ---- pyusb transport: error mapping, permissions --------------------------------------------------------

class _USBError(Exception):
    def __init__(self, msg, errno_=None):
        super().__init__(msg)
        self.errno = errno_


class _USBTimeoutError(_USBError):
    pass


class _FakeUsb:
    class core:
        USBError = _USBError
        USBTimeoutError = _USBTimeoutError

    class util:
        @staticmethod
        def claim_interface(dev, i):
            if dev.claim_errno:
                raise _USBError("claim", dev.claim_errno)

        @staticmethod
        def release_interface(dev, i):
            pass

        @staticmethod
        def dispose_resources(dev):
            dev.disposed = True


class _Dev:
    def __init__(self, claim_errno=None, read_exc=None):
        self.claim_errno = claim_errno
        self.read_exc = read_exc
        self.disposed = False
        self.written = []

    def is_kernel_driver_active(self, i):
        return False

    def set_configuration(self):
        pass

    def write(self, ep, data, timeout):
        self.written.append((ep, bytes(data)))

    def read(self, ep, n, timeout):
        if timeout == 5:  # the stale-reply drain at open
            raise _USBTimeoutError("timeout")
        if self.read_exc:
            raise self.read_exc
        return bytearray(bytes.fromhex("a10002005723"))


def test_pyusb_transport_maps_errors():
    t = F.PyUsbTransport(_FakeUsb, _Dev())
    assert t.transfer(I.pkt_identify(), 1.0) == bytes.fromhex("a10002005723")
    assert t.dev.written[-1] == (0x02, I.pkt_identify())
    for exc, cls in ((_USBTimeoutError("timeout", errno.ETIMEDOUT), I.IspTimeout),
                     (_USBError("No such device (it may have been disconnected)", errno.ENODEV), I.IspGone),
                     (_USBError("Pipe error", errno.EPIPE), I.IspGone),
                     (_USBError("weird", 999), I.IspError)):
        t = F.PyUsbTransport(_FakeUsb, _Dev(read_exc=exc))
        with pytest.raises(cls):
            t.transfer(I.pkt_identify(), 1.0)
    with pytest.raises(F.IspAccessError):
        F.PyUsbTransport(_FakeUsb, _Dev(claim_errno=errno.EACCES))


def test_permission_denied_retries_then_explains_the_udev_rule():
    env, vt = virtual_env({"state": "isp"})
    calls = []

    class Denied:
        def find(self):
            return [F.IspRef(0x1A86, 0x55E0, "bus 1", None)]

        def open(self, ref):
            calls.append(vt())
            raise F.IspAccessError("denied")

    env.isp = Denied()
    with pytest.raises(F.FlashError, match="70-fsr-hand.rules"):
        F.flash_ch32(_fw(), env)
    assert len(calls) > 20 and calls[-1] - calls[0] >= 1.5


def test_real_pyusb_backend_finds_no_bootloader_here():
    pytest.importorskip("usb.core")
    try:
        be = F.PyUsbIspBackend()
        devs = be.find()
    except F.FlashError as e:  # no libusb on this machine
        pytest.skip(str(e))
    assert isinstance(devs, list)  # normally empty: no board in its bootloader during the tests


# ---- firmware files ---------------------------------------------------------------------------------------

def _hexline(addr, rtype, data):
    rec = bytes((len(data), addr >> 8, addr & 0xFF, rtype)) + bytes(data)
    return ":" + (rec + bytes(((-sum(rec)) & 0xFF,))).hex().upper()


def test_intel_hex_at_0x08000000_with_gap(tmp_path):
    lines = [_hexline(0, 0x04, b"\x08\x00"), _hexline(0x0000, 0, b"\x6f\x00\x00\x0e"),
             _hexline(0x0008, 0, b"FSR Hand Sensor"), _hexline(0, 0x05, b"\x00\x00\x00\x00"), _hexline(0, 0x01, b"")]
    p = tmp_path / "fw.hex"
    p.write_text("\n".join(lines) + "\n")
    fw = F.load_firmware(str(p))
    assert fw.kind == "bin" and fw.data == b"\x6f\x00\x00\x0e" + b"\xff" * 4 + b"FSR Hand Sensor"
    assert fw.looks_like_ours


def test_intel_hex_errors(tmp_path):
    p = tmp_path / "bad.hex"
    p.write_text(_hexline(0, 0, b"\x6f\x00\x00\x0e")[:-2] + "00\n")
    with pytest.raises(F.FlashError, match="damaged"):
        F.load_firmware(str(p))
    p.write_text(_hexline(0x100, 0, b"\x6f\x00\x00\x0e") + "\n" + _hexline(0, 1, b"") + "\n")
    with pytest.raises(F.FlashError, match="starts at 0x00000100"):
        F.load_firmware(str(p))


def test_elf_empty_and_blank_images_are_refused(tmp_path):
    for name, data, match in (("fw.elf", b"\x7fELF" + bytes(60), "ELF"), ("e.bin", b"", "empty"),
                              ("blank.bin", b"\xff" * 64, "does not start with code")):
        p = tmp_path / name
        p.write_bytes(data)
        with pytest.raises(F.FlashError, match=match):
            F.load_firmware(str(p))


def test_sha256_sidecar(tmp_path):
    p = tmp_path / "fsr_usb_ch32x035.bin"
    p.write_bytes(IMAGE)
    digest = hashlib.sha256(IMAGE).hexdigest()
    (tmp_path / "fsr_usb_ch32x035.sha256").write_text("%s  fsr_usb_ch32x035.bin\n%s  other.elf\n" % (digest, "0" * 64))
    assert "sha256 matches" in " ".join(F.load_firmware(str(p)).notes)
    (tmp_path / "fsr_usb_ch32x035.sha256").write_text("%s  fsr_usb_ch32x035.bin\n" % ("1" * 64))
    assert "does NOT match" in " ".join(F.load_firmware(str(p)).notes)


def _uf2(nblocks=2, family=F.RP2040_FAMILY, payload=b""):
    import struct
    out = b""
    for i in range(nblocks):
        blk = struct.pack("<8I", F.UF2_MAGIC0, F.UF2_MAGIC1, 0x2000, 0x10000000 + 256 * i, 256, i, nblocks, family)
        data = (payload if i == 0 else b"").ljust(256, b"\x00") + bytes(220)
        out += blk + data + struct.pack("<I", 0x0AB16F30)
    return out


def test_uf2_is_recognised_and_checked(tmp_path):
    p = tmp_path / "fsr_usb.uf2"
    p.write_bytes(_uf2())
    assert F.load_firmware(str(p)).kind == "uf2"
    p.write_bytes(_uf2(family=0x12345678))
    with pytest.raises(F.FlashError, match="another chip"):
        F.load_firmware(str(p))


# ---- RP2040: BOOT -> RPI-RP2 drive -> copy ----------------------------------------------------------------

def test_uf2_flow_boots_waits_for_the_drive_and_copies(tmp_path):
    from fsr_hand.fake_isp import VirtualTime
    vt = VirtualTime()
    drive = tmp_path / "media" / "user" / "RPI-RP2"
    state = {"app": True, "boot_at": None}
    dev = DeviceInfo("/dev/ttyACM0", "E6614103E7452D2F", "FSR Hand Sensor", "fsr_usb_rp2040", "1-1", 0x2E8A, 0x000A)

    class Cdc:
        def find(self):
            if state["boot_at"] is not None and vt() - state["boot_at"] > 1.5 and not drive.exists():
                drive.mkdir(parents=True)  # the desktop mounts the drive
                (drive / "INFO_UF2.TXT").write_text("UF2 Bootloader v3.0\nModel: Raspberry Pi RP2\nBoard-ID: RPI-RP2\n")
            return [dev] if state["app"] else []

        def boot(self, d):
            state["app"] = False
            state["boot_at"] = vt()

        def info(self, d):
            return {"board": "FSR-USB-RP2040", "fw_version": "1.1.0", "usb_serial": d.serial_number}

    copied = []

    def copy(data, d, name):
        copied.append((data, d, name))
        state["app"] = True
        return os.path.join(d, name)

    env = F.Env(cdc=Cdc(), clock=vt, sleep=vt.sleep, out=lambda s: None,
                uf2_drives=lambda: (Cdc().find(), F.find_uf2_drives([str(tmp_path / "media")]))[1],
                copy_uf2=copy, bootloaders=lambda: [])
    fw = F.Firmware("fsr_usb.uf2", "uf2", _uf2(), "x")
    rep = F.flash_uf2(fw, env)
    assert copied == [(fw.data, str(drive), "fsr_usb.uf2")] and rep.info["fw_version"] == "1.1.0"


def _two_rp2040(tmp_path, vt):
    """Two running RP2040 boards; BOOT makes the named one mount its drive; INFO tells them apart."""
    drive = tmp_path / "media" / "RPI-RP2"
    devs = [DeviceInfo("/dev/ttyACM%d" % i, "E66141040000000%d" % i, "FSR Hand Sensor", "fsr_usb_rp2040", "1-%d" % i,
                       0x2E8A, 0x000A) for i in range(2)]
    state = {"up": {0, 1}, "fw": {0: "1.0.0", 1: "1.0.0"}, "booted": None}

    class Cdc:
        def find(self):
            return [devs[i] for i in sorted(state["up"])]

        def boot(self, d):
            i = devs.index(d)
            state["up"].discard(i)
            state["booted"] = i
            drive.mkdir(parents=True)
            (drive / "INFO_UF2.TXT").write_text("Board-ID: RPI-RP2\n")

        def info(self, d):
            i = devs.index(d)
            return {"board": "FSR-USB-RP2040", "fw_version": state["fw"][i], "usb_serial": d.serial_number}

    def copy(data, d, name):
        state["fw"][state["booted"]] = "1.1.0"
        state["up"].add(state["booted"])
        return os.path.join(d, name)

    env = F.Env(cdc=Cdc(), clock=vt, sleep=vt.sleep, out=lambda s: lines.append(s),
                uf2_drives=lambda: F.find_uf2_drives([str(tmp_path / "media")]) if drive.exists() else [],
                copy_uf2=copy, bootloaders=lambda: [])
    lines = []
    return env, devs, state, lines, drive


def test_uf2_two_running_boards_report_the_flashed_one(tmp_path):
    from fsr_hand.fake_isp import VirtualTime
    env, devs, state, lines, drive = _two_rp2040(tmp_path, VirtualTime())
    fw = F.Firmware("fsr_usb.uf2", "uf2", _uf2(payload=b"1.1.0\x00"), "x")
    rep = F.flash_uf2(fw, env, serial=devs[1].serial_number)
    assert state["booted"] == 1 and rep.info["usb_serial"] == devs[1].serial_number
    assert rep.info["fw_version"] == "1.1.0" and not any("WARNING" in x for x in lines)


def test_uf2_named_board_while_a_drive_is_mounted_is_refused(tmp_path):
    from fsr_hand.fake_isp import VirtualTime
    env, devs, state, lines, drive = _two_rp2040(tmp_path, VirtualTime())
    drive.mkdir(parents=True)
    (drive / "INFO_UF2.TXT").write_text("Board-ID: RPI-RP2\n")
    fw = F.Firmware("fsr_usb.uf2", "uf2", _uf2(), "x")
    with pytest.raises(F.FlashError, match="already mounted.*cannot tell whether it is the board you named"):
        F.flash_uf2(fw, env, serial=devs[1].serial_number)
    assert state["booted"] is None


def test_find_uf2_drives(tmp_path):
    good = tmp_path / "run" / "s" / "RPI-RP2"
    good.mkdir(parents=True)
    (good / "INFO_UF2.TXT").write_text("Board-ID: RPI-RP2\n")
    (tmp_path / "run" / "s" / "RPI-RP2-fake").mkdir()
    assert F.find_uf2_drives([str(tmp_path / "run")]) == [str(good)]


def test_real_copy_uf2(tmp_path):
    dst = F.copy_uf2(b"abc", str(tmp_path), "x/fsr_usb.uf2")
    assert dst == str(tmp_path / "fsr_usb.uf2") and (tmp_path / "fsr_usb.uf2").read_bytes() == b"abc"


def test_default_firmware_choice():
    env, vt = virtual_env({})
    from fsr_hand.boards import CH32X035
    env.bootloaders = lambda: []
    assert F.default_firmware(env) is CH32X035
    env.boards[0].unplug()
    assert F.default_firmware(env) is CH32X035  # nothing connected: a new board's first flash
    env.bootloaders = lambda: [(RP2040, (0x2E8A, 0x0003))]
    assert F.default_firmware(env) is RP2040
    env.boards[0].state = "app"
    assert F.default_firmware(env) is None  # both kinds: the user must say which file


def test_unused_fake_board_defaults_are_valid():
    b = FakeCh32Board(lambda: 0.0)
    assert I.uid_checksum_ok(b.uid) and b.our_firmware


def test_chip_that_does_not_reset_after_unprotect_is_not_grabbed_unreset():
    env, vt = virtual_env({"state": "isp", "config": WRITE_PROTECTED_CONFIG, "flash": FACTORY_TEST_FW,
                           "reset_on_isp_end": False})
    b = env.boards[0]

    def user(text):
        if "unplug the board, then hold BOOT" in text:
            b.after(2.0, b.unplug)
            b.after(4.0, lambda: b.plug(boot_held=True, release_after_s=0.31))

    env.on_output = user
    rep = F.flash_ch32(_fw(), env)
    assert rep.unprotected and _flashed(b) and b.isp_entries == 1  # it started in the bootloader, + the re-plug
    assert "did not restart by itself" in env.text


@pytest.mark.parametrize("config", [PROTECTED_CONFIG, WRITE_PROTECTED_CONFIG])
def test_chip_that_does_not_reset_and_is_never_unplugged(config):
    env, vt = virtual_env({"state": "isp", "config": config, "flash": FACTORY_TEST_FW,
                           "reset_on_isp_end": False, "isp_idle_s": 1e9})
    with pytest.raises(F.FlashError, match="was not unplugged"):
        F.flash_ch32(_fw(), env)


def test_info_is_retried_while_the_new_port_is_not_accessible_yet():
    env, vt = virtual_env({"info_failures": 3})
    rep = F.flash_ch32(_fw(), env)
    assert rep.info["fw_version"] == "2.0.0" and "INFO failed" not in env.text
