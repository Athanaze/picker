"""WCH ISP protocol client: packets, key, config parsing and a byte-for-byte replay of real sessions.

The sessions in tests/data/wchisp_logged_sessions.txt were logged by other people with wchisp on real
CH32X035 chips (wchisp issues #38, #43, #68); see the header of that file.
"""
import os

import pytest

from fsr_hand import ch32isp as I
from fsr_hand.fake_isp import FakeCh32Board, VirtualTime

DATA = os.path.join(os.path.dirname(__file__), "data", "wchisp_logged_sessions.txt")


def _sessions():
    out, cur = {}, None
    with open(DATA) as f:
        for ln in f:
            ln = ln.strip()
            if ln.startswith("[") and ln.endswith("]"):
                cur = out.setdefault(ln[1:-1], [])
            elif ln.startswith("=>") or ln.startswith("<="):
                cur.append((ln[:2], bytes.fromhex(ln[3:])))
    return out


SESSIONS = _sessions()


def _pairs(name):
    s = SESSIONS[name]
    assert [d for d, _ in s] == ["=>", "<="] * (len(s) // 2)
    return [(s[i][1], s[i + 1][1]) for i in range(0, len(s), 2)]


def test_logged_sessions_are_complete():
    assert set(SESSIONS) == {"issue38_g8u6_info", "issue43_g8u6_info", "issue43_f8u6_protected",
                             "issue43_f8u6_erased", "issue68_f8u6_flash_protected"}
    assert len(_pairs("issue68_f8u6_flash_protected")) == 28


def test_request_packets_match_the_logs_byte_for_byte():
    for name in SESSIONS:
        for req, _ in _pairs(name):
            if req[0] == I.CMD_IDENTIFY:
                assert req == I.pkt_identify()
            elif req[0] == I.CMD_READ_CONFIG:
                assert req == I.pkt_read_config()
            elif req[0] == I.CMD_ISP_KEY:
                assert req == I.pkt_isp_key()
            elif req[0] == I.CMD_ERASE:
                assert req == I.pkt_erase(8)
    assert I.pkt_erase(I.erase_sectors(1024)) == bytes.fromhex("a4040008000000")
    assert I.pkt_isp_end(1) == bytes.fromhex("a2010001")


@pytest.mark.parametrize("name,chip_id,rdpr,btver,protected,rst_pin", [
    ("issue38_g8u6_info", 0x56, 0xA5, "02.40", False, False),
    ("issue43_g8u6_info", 0x56, 0xA5, "02.60", False, False),
    ("issue43_f8u6_protected", 0x5E, 0xFF, "02.60", True, True),
    ("issue43_f8u6_erased", 0x5E, 0xA5, "02.60", False, False),
    ("issue68_f8u6_flash_protected", 0x5E, 0xFF, "02.60", True, False),
])
def test_replies_parse_into_chip_and_config(name, chip_id, rdpr, btver, protected, rst_pin):
    pairs = _pairs(name)
    ident = I.parse_reply(I.CMD_IDENTIFY, pairs[0][1])
    assert (ident[0], ident[1]) == (chip_id, I.FAMILY_CH32X03X)
    cfg = I.parse_config(I.parse_reply(I.CMD_READ_CONFIG, [r for q, r in pairs if q[0] == I.CMD_READ_CONFIG][0]))
    assert cfg.rdpr == rdpr and cfg.read_protected == protected and not cfg.write_protected
    assert cfg.bootloader_version == btver and cfg.rst_pin_enabled == rst_pin
    assert I.uid_checksum_ok(cfg.uid) and cfg.uid[:2] == b"\xcd\xab"


def test_unprotect_config_changes_only_rdpr_and_wrpr():
    pairs = _pairs("issue43_f8u6_protected")
    cfg = I.parse_config(I.parse_reply(I.CMD_READ_CONFIG, pairs[2][1]))
    assert cfg.raw.hex() == "ff0007f800ff00ffffffffff"
    new = cfg.unprotected()
    assert new.hex() == "a55a07f800ff00ffffffffff"  # USER 07/f8 (RST pin) and DATA kept as read
    assert I.pkt_write_config(new) == bytes.fromhex("a80e000700") + new


def test_xor_key_matches_issue68():
    pairs = _pairs("issue68_f8u6_flash_protected")
    cfg = I.parse_config(I.parse_reply(I.CMD_READ_CONFIG, pairs[2][1]))
    key = I.xor_key(cfg.uid, 0x5E)
    assert key == bytes([0x65] * 7 + [0xC3])
    key_reply = [r for q, r in pairs if q[0] == I.CMD_ISP_KEY][0]
    assert I.parse_reply(I.CMD_ISP_KEY, key_reply)[0] == sum(key) & 0xFF == 0x86


def _issue68_firmware():
    """The 1024-byte blink image that issue #68 tried to flash, decrypted from its program packets."""
    pairs = _pairs("issue68_f8u6_flash_protected")
    key = bytes([0x65] * 7 + [0xC3])
    img = bytearray()
    for req, _ in pairs:
        if req[0] == I.CMD_PROGRAM and len(req) > 8:
            addr = int.from_bytes(req[3:7], "little")
            assert addr == len(img)
            img += I.xor(req[8:], key)
    return bytes(img)


def test_issue68_image_is_a_riscv_program():
    img = _issue68_firmware()
    assert len(img) == 1024
    assert img[:4] == bytes.fromhex("6f00000e")  # jal x0, +0xe0: the reset vector jumps over the vector table


class ReplayTransport:
    """Answers with the logged replies; every request must equal the logged one (pad byte excepted)."""

    def __init__(self, pairs):
        self.pairs = list(pairs)
        self.i = 0

    def transfer(self, packet, timeout_s):
        assert self.i < len(self.pairs), "more requests than in the log"
        want, reply = self.pairs[self.i]
        self.i += 1
        got = bytes(packet)
        if got[0] in (I.CMD_PROGRAM, I.CMD_VERIFY):  # byte 7 is a free "padding" byte (wchisp: random)
            got, want = got[:7] + got[8:], want[:7] + want[8:]
        assert got.hex() == want.hex(), "request %d differs" % (self.i - 1)
        return reply

    def close(self):
        pass


def test_replay_issue68_session_byte_for_byte():
    # wchisp sent identify and read_config twice; this client sends them once
    pairs = _pairs("issue68_f8u6_flash_protected")
    pairs = [pairs[0], pairs[2]] + pairs[4:]
    t = ReplayTransport(pairs)
    s = I.IspSession(t)
    assert s.identify() == (0x5E, 0x23)
    cfg = s.read_config()
    assert cfg.read_protected  # fsr-hand flash would remove the protection here; wchisp did not
    assert s.erase(1024) == 8
    s.set_key()
    img = _issue68_firmware()
    s.program(img)
    assert s.write_statuses == []
    s.set_key()
    with pytest.raises(I.VerifyError) as ei:
        s.verify(img)
    assert ei.value.address == 0 and ei.value.status == 0xF5  # the protected chip programmed nothing
    assert t.i == len(pairs)


def test_padding_to_whole_key_periods():
    assert I.pad_image(b"\x01\x02\x03") == b"\x01\x02\x03" + b"\xff" * 5
    assert len(I.pad_image(bytes(56))) == 56


def test_reply_errors():
    with pytest.raises(I.IspError, match="short"):
        I.parse_reply(0xA1, b"\xa1")
    with pytest.raises(I.IspError, match="has command"):
        I.parse_reply(0xA1, bytes.fromhex("a70002005623"))
    with pytest.raises(I.IspError, match="length"):
        I.parse_reply(0xA1, bytes.fromhex("a100030056"))
    with pytest.raises(I.IspError, match="refused"):
        I.parse_reply(0xA1, bytes.fromhex("a1fe0000"))
    assert I.parse_reply(0xA1, bytes.fromhex("a18202005623")) == b"\x56\x23"  # 0x82 counts as accepted


def _session(**kw):
    vt = VirtualTime()
    b = FakeCh32Board(vt, state="isp", **kw)
    return I.IspSession(b), b


@pytest.mark.parametrize("chip_id,allow,ok", [
    (0x57, False, True), (0x56, False, False), (0x56, True, True), (0x5E, True, True),
    (0x5A, True, False),  # CH32X033: different pinout, never
])
def test_chip_check(chip_id, allow, ok):
    s, b = _session(chip_id=chip_id)
    s.identify()
    if ok:
        assert s.check_chip(allow).chip_id == chip_id
    else:
        with pytest.raises(I.WrongChipError):
            s.check_chip(allow)


def test_other_family_is_refused():
    s, b = _session()
    real = b._handle
    b._handle = lambda p: bytes.fromhex("a10002003119") if p[0] == I.CMD_IDENTIFY else real(p)  # a CH32V203
    s.identify()
    with pytest.raises(I.WrongChipError, match="not a CH32X035"):
        s.check_chip(True)


def test_bad_uid_checksum_and_key_mismatch_are_errors():
    s, b = _session(uid=bytes.fromhex("cdab703848bc85a1"))
    s.identify()
    with pytest.raises(I.IspError, match="checksum"):
        s.read_config()
    s, b = _session()
    s.identify()
    s.read_config()
    b.chip_id ^= 1  # the bootloader now derives a different key
    with pytest.raises(I.IspError, match="key checksum"):
        s.set_key()


def test_full_session_against_the_emulator():
    s, b = _session()
    s.identify()
    s.check_chip()
    s.read_config()
    img = bytes(range(256)) * 80 + b"FSR Hand Sensor" + b"\x01\x02\x03"  # 20498 bytes, not a multiple of 8
    assert s.erase(len(img)) == 21
    s.set_key()
    seen = []
    s.program(img, lambda ph, d, t: seen.append((ph, d, t)))
    s.set_key()
    s.verify(img)
    assert bytes(b.flash[:len(img)]) == img and b.flash[len(img):len(img) + 6] == b"\xff" * 6
    assert seen[-1] == ("write", 20504, 20504)
    cmds = [p for p, _ in b.log]
    flush = [i for i, p in enumerate(cmds) if p[0] == I.CMD_PROGRAM and len(p) == 8]
    assert len(flush) == 1 and cmds[flush[0]][3:7] == (20504).to_bytes(4, "little")  # empty write at the end
    assert cmds[flush[0] + 1][0] == I.CMD_ISP_KEY                                     # ... before verifying
