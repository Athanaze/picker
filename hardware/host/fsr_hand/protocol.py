"""Wire protocol of the FSR Hand Sensor firmware (see firmware/PROTOCOL.md).

The device sends either CSV text lines or binary frames; replies to commands
are text lines starting with "# " (in binary mode wrapped in text frames).
:class:`StreamParser` decodes any mix of the two, so the host never needs to
know which mode the device is in.

CSV sample line:   ``seq,t_us,f1,f2,f3,f4\\n``   (all unsigned decimal)

Binary frame (little endian)::

    0  A5 5A      sync
    2  u8 type    0x01 sample, 0x02 text
    3  u8 len     payload length
    4  payload    sample: u32 seq, u32 t_us, 4 x u16 value, u16 flags (18 bytes)
                  text:   ASCII, one line without newline
    4+len u16 crc CRC-16/CCITT-FALSE over bytes 2 .. 3+len (type, len, payload)
"""
from __future__ import annotations

import binascii
import struct
from dataclasses import dataclass
from typing import List, Tuple, Union

SYNC = b"\xA5\x5A"
FRAME_SAMPLE = 0x01
FRAME_TEXT = 0x02
SAMPLE_PAYLOAD = struct.Struct("<II4HH")  # seq, t_us, f1..f4, flags
FULL_SCALE = 65520  # value of a pin sitting at ADC_AVDD (= the FSR supply)
NUM_CH = 4
CSV_COLUMNS = ("seq", "t_us", "f1", "f2", "f3", "f4")

FLAG_ERROR_LATCHED = 0x0001
FLAG_ADC_ERR = 0x0002
FLAG_RESTART = 0x0004

MAX_LINE = 512  # longest text line we accept before declaring it garbage


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no xor-out)."""
    return binascii.crc_hqx(data, 0xFFFF)


@dataclass(frozen=True)
class RawSample:
    """One frame as sent by the device (32-bit counters, not unwrapped)."""

    seq: int
    t_us: int
    values: Tuple[int, int, int, int]
    flags: int = 0
    binary: bool = False


@dataclass(frozen=True)
class TextLine:
    """A non-sample line, e.g. ``# OK RATE ...`` or the banner."""

    text: str
    binary: bool = False

    @property
    def is_reply(self) -> bool:
        return self.text.startswith("# OK") or self.text.startswith("# ERR")


Item = Union[RawSample, TextLine]


def encode_csv(seq: int, t_us: int, values) -> bytes:
    """Encode one sample exactly like the firmware does in CSV mode."""
    return ("%d,%d,%d,%d,%d,%d\n" % (seq & 0xFFFFFFFF, t_us & 0xFFFFFFFF, *values)).encode()


def encode_frame(ftype: int, payload: bytes) -> bytes:
    if len(payload) > 255:
        raise ValueError("payload too long")
    body = bytes((ftype, len(payload))) + payload
    return SYNC + body + struct.pack("<H", crc16(body))


def encode_sample_frame(seq: int, t_us: int, values, flags: int = 0) -> bytes:
    return encode_frame(FRAME_SAMPLE, SAMPLE_PAYLOAD.pack(seq & 0xFFFFFFFF, t_us & 0xFFFFFFFF, *values, flags))


def encode_text_frame(text: str) -> bytes:
    return encode_frame(FRAME_TEXT, text.encode("ascii", "replace")[:255])


def parse_csv_line(line: str):
    """Return a RawSample for a valid ``seq,t_us,f1,f2,f3,f4`` line, else None."""
    parts = line.split(",")
    if len(parts) != 6:
        return None
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums) or nums[0] > 0xFFFFFFFF or nums[1] > 0xFFFFFFFF:
        return None
    if any(n > FULL_SCALE for n in nums[2:]):
        return None
    return RawSample(nums[0], nums[1], tuple(nums[2:]), 0, False)


class StreamParser:
    """Incremental decoder for the device byte stream (CSV, binary or mixed).

    ``feed(bytes)`` returns the complete items found so far; partial lines or
    frames are kept until more data arrives. Corrupt data is skipped and
    counted (``bad_crc``, ``bad_lines``, ``garbage_bytes``); the parser always
    re-synchronises on the next newline or ``A5 5A``.
    """

    def __init__(self) -> None:
        self._buf = bytearray()
        self.bad_crc = 0
        self.bad_lines = 0
        self.garbage_bytes = 0
        self.unknown_frames = 0

    def reset(self) -> None:
        self._buf.clear()

    def feed(self, data: bytes) -> List[Item]:
        buf = self._buf
        buf += data
        out: List[Item] = []
        i = 0
        n = len(buf)
        while i < n:
            b = buf[i]
            if b == 0xA5:
                if n - i < 4:
                    break  # need the header
                if buf[i + 1] != 0x5A:
                    self.garbage_bytes += 1
                    i += 1
                    continue
                ln = buf[i + 3]
                end = i + 6 + ln
                if end > n:
                    break  # wait for the rest (at most 261 bytes)
                body = bytes(buf[i + 2 : i + 4 + ln])
                crc = buf[i + 4 + ln] | (buf[i + 5 + ln] << 8)
                if crc16(body) != crc:
                    self.bad_crc += 1
                    i += 1  # resync: maybe the real frame starts later
                    continue
                ftype = body[0]
                payload = body[2:]
                if ftype == FRAME_SAMPLE and ln >= SAMPLE_PAYLOAD.size:
                    seq, t_us, f1, f2, f3, f4, flags = SAMPLE_PAYLOAD.unpack_from(payload)
                    out.append(RawSample(seq, t_us, (f1, f2, f3, f4), flags, True))
                elif ftype == FRAME_TEXT:
                    out.append(TextLine(payload.decode("ascii", "replace"), True))
                else:
                    self.unknown_frames += 1  # newer firmware: skip politely
                i = end
            else:
                # text: up to '\n'; a 0xA5 before the newline means the text was cut
                j = i
                while j < n and buf[j] != 0x0A and buf[j] != 0xA5:
                    j += 1
                if j >= n:
                    if n - i > MAX_LINE:
                        self.garbage_bytes += n - i
                        i = n
                    break
                raw = bytes(buf[i:j])
                if buf[j] == 0xA5:
                    if raw.strip():
                        self.bad_lines += 1
                    i = j
                    continue
                i = j + 1
                line = raw.decode("ascii", "replace").strip("\r ")
                if not line:
                    continue
                k = line.find("#")
                if k > 0:
                    # A text line glued to the tail of a cut sample line, e.g. the last USB packet from
                    # before the port was opened ended mid-line and the banner follows directly
                    # ("40212,20106# FSR Hand Sensor fw ..."). Samples never contain '#', and every
                    # reply starts with it: drop the fragment, keep the text line.
                    self.bad_lines += 1
                    line = line[k:]
                if line.startswith("#"):
                    out.append(TextLine(line, False))
                    continue
                s = parse_csv_line(line)
                if s is None:
                    self.bad_lines += 1
                else:
                    out.append(s)
        del buf[:i]
        return out
